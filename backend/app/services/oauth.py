from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.security import pkce_challenge
from app.core.timeutil import iso_after, is_past, utcnow
from app.db.database import Database
from app.repositories import oauth as oauth_repo
from app.repositories import users as users_repo
from app.services.audit import record_audit_event
from app.services.auth import AuthResult, issue_session

logger = logging.getLogger("joiara.oauth")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
APPLE_AUTH_URL = "https://appleid.apple.com/auth/authorize"
APPLE_TOKEN_URL = "https://appleid.apple.com/auth/token"
APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"


@dataclass
class OAuthIdentity:
    provider: str
    provider_user_id: str
    email: str
    name: str = ""
    avatar: str = ""
    email_verified: bool = True


def _conflict(last_login_method: str, email: str) -> AppError:
    return AppError(
        409,
        "login_method_conflict",
        f"This email is linked to {last_login_method} sign-in.",
        data={"email": email, "lastLoginMethod": last_login_method},
    )


def _redirect_uri(settings: Settings, provider: str) -> str:
    if provider == "google":
        return settings.google_redirect_uri_effective
    return settings.apple_redirect_uri_effective


def _client_id(settings: Settings, provider: str) -> str:
    if provider == "google":
        return settings.google_client_id
    return settings.apple_client_id


async def start_oauth(session: AsyncSession, settings: Settings, provider: str) -> str:
    if provider not in {"google", "apple"} or not settings.oauth_configured(provider):
        raise AppError(503, "oauth_not_configured", f"{provider.title()} sign-in is not configured")

    state = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(48)
    nonce = secrets.token_urlsafe(24)
    redirect_uri = _redirect_uri(settings, provider)
    await oauth_repo.create_oauth_state(
        session,
        state=state,
        provider=provider,
        code_verifier=code_verifier,
        nonce=nonce,
        redirect_uri=redirect_uri,
        expires_at=iso_after(minutes=10),
    )
    await session.commit()

    challenge = pkce_challenge(code_verifier)
    client_id = _client_id(settings, provider)
    if provider == "google":
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "name email",
        "state": state,
        "nonce": nonce,
        "response_mode": "form_post",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{APPLE_AUTH_URL}?{urlencode(params)}"


async def consume_oauth_state(
    session: AsyncSession, provider: str, state: str
) -> dict[str, Any]:
    row = await oauth_repo.get_oauth_state(session, state)
    if (
        not row
        or row["provider"] != provider
        or row["consumed_at"]
        or is_past(row["expires_at"])
    ):
        raise AppError(400, "invalid_oauth_state", "Invalid or expired sign-in session")
    await oauth_repo.consume_oauth_state(session, state)
    await session.commit()
    return dict(row)


def _apple_client_secret(settings: Settings) -> str:
    key_text = settings.apple_private_key
    if not key_text and settings.apple_private_key_path:
        key_text = Path(settings.apple_private_key_path).read_text(encoding="utf-8")
    key_text = key_text.replace("\\n", "\n")
    now = int(utcnow().timestamp())
    payload = {
        "iss": settings.apple_team_id,
        "iat": now,
        "exp": now + 300,
        "aud": "https://appleid.apple.com",
        "sub": settings.apple_client_id,
    }
    return jwt.encode(
        payload,
        key_text,
        algorithm="ES256",
        headers={"kid": settings.apple_key_id},
    )


def _decode_id_token(
    provider: str,
    id_token: str,
    settings: Settings,
    nonce: str,
    jwks: dict[str, Any],
) -> dict[str, Any]:
    if not id_token:
        raise AppError(502, "oauth_failed", "Provider did not return an identity token")
    try:
        header = jwt.get_unverified_header(id_token)
        kid = header.get("kid")
        key_set = jwt.PyJWKSet.from_dict({"keys": jwks.get("keys", [])})
        key = next((k for k in key_set.keys if k.key_id == kid), None)
        if key is None:
            raise AppError(502, "oauth_failed", "Unknown signing key")
        payload = jwt.decode(
            id_token,
            key.key,
            algorithms=["RS256"],
            audience=_client_id(settings, provider),
            options={"require": ["exp", "iat", "sub"]},
        )
    except AppError:
        raise
    except jwt.PyJWTError as exc:
        logger.warning("oauth_id_token_invalid provider=%s error=%s", provider, exc)
        raise AppError(502, "oauth_failed", "Could not verify sign-in token")

    expected_issuers = (
        {"https://accounts.google.com", "accounts.google.com"}
        if provider == "google"
        else {"https://appleid.apple.com"}
    )
    if payload.get("iss") not in expected_issuers:
        raise AppError(502, "oauth_failed", "Unexpected token issuer")
    if nonce and payload.get("nonce") != nonce:
        raise AppError(502, "oauth_failed", "Sign-in nonce mismatch")
    return payload


async def exchange_and_verify(
    settings: Settings,
    provider: str,
    state_row: dict[str, Any],
    code: str,
) -> OAuthIdentity:
    client_id = _client_id(settings, provider)
    redirect_uri = state_row["redirect_uri"]
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            if provider == "google":
                token_resp = await client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "client_id": client_id,
                        "client_secret": settings.google_client_secret,
                        "code": code,
                        "grant_type": "authorization_code",
                        "redirect_uri": redirect_uri,
                        "code_verifier": state_row["code_verifier"],
                    },
                )
                jwks_resp = await client.get(GOOGLE_JWKS_URL)
            else:
                token_resp = await client.post(
                    APPLE_TOKEN_URL,
                    data={
                        "client_id": client_id,
                        "client_secret": _apple_client_secret(settings),
                        "code": code,
                        "grant_type": "authorization_code",
                        "redirect_uri": redirect_uri,
                        "code_verifier": state_row["code_verifier"],
                    },
                )
                jwks_resp = await client.get(APPLE_JWKS_URL)
    except httpx.HTTPError as exc:
        logger.warning("oauth_network_error provider=%s error=%s", provider, exc)
        raise AppError(502, "oauth_failed", "Could not reach sign-in provider")

    if token_resp.status_code != 200:
        logger.warning(
            "oauth_token_exchange_failed provider=%s status=%s",
            provider,
            token_resp.status_code,
        )
        raise AppError(502, "oauth_failed", "Could not verify sign-in with provider")
    if jwks_resp.status_code != 200:
        raise AppError(502, "oauth_failed", "Could not load provider signing keys")

    token_data = token_resp.json()
    payload = _decode_id_token(
        provider,
        token_data.get("id_token", ""),
        settings,
        state_row["nonce"],
        jwks_resp.json(),
    )

    email = str(payload.get("email") or "").strip().lower()
    if not email:
        raise AppError(400, "email_required", "The provider did not share an email address")
    verified = payload.get("email_verified", True)
    if isinstance(verified, str):
        verified = verified.lower() == "true"
    name = str(payload.get("name") or "").strip()
    avatar = str(payload.get("picture") or "").strip()
    return OAuthIdentity(
        provider=provider,
        provider_user_id=str(payload["sub"]),
        email=email,
        name=name,
        avatar=avatar,
        email_verified=bool(verified),
    )


async def complete_oauth_login(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    provider: str,
    identity: OAuthIdentity,
) -> AuthResult:
    email = identity.email.strip().lower()
    existing_identity = await users_repo.get_identity(
        session, provider, identity.provider_user_id
    )
    is_new = False

    if existing_identity:
        user = await users_repo.get_user_by_id(session, existing_identity["user_id"])
        if not user:
            raise AppError(400, "account_unavailable", "This account is no longer available")
    else:
        user = await users_repo.get_user_by_email(session, email)
        if user:
            if user["login_provider"] != provider:
                await record_audit_event(
                    database,
                    info=info,
                    event_type="login_conflict",
                    user_id=user["id"],
                    status_code=409,
                    metadata={
                        "email": email,
                        "attempted": provider,
                        "lastLoginMethod": user["login_provider"],
                    },
                )
                raise _conflict(user["login_provider"], email)
            await users_repo.add_identity(
                session,
                user_id=user["id"],
                provider=provider,
                provider_user_id=identity.provider_user_id,
                email=email,
            )
            await session.commit()
        else:
            user = await users_repo.create_user(
                session,
                settings,
                email=email,
                login_provider=provider,
                name=identity.name,
                avatar=identity.avatar,
                email_verified=identity.email_verified,
                profile_setup_required=True,
            )
            await users_repo.add_identity(
                session,
                user_id=user["id"],
                provider=provider,
                provider_user_id=identity.provider_user_id,
                email=email,
            )
            await session.commit()
            is_new = True
            await record_audit_event(
                database,
                info=info,
                event_type="account_created",
                user_id=user["id"],
                metadata={"email": email, "provider": provider, "method": "oauth"},
            )

    token, session_id, expires_at, max_age = await issue_session(
        session, settings, info, user["id"]
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="login_success",
        user_id=user["id"],
        session_id=session_id,
        metadata={"method": f"oauth_{provider}", "isNewUser": is_new},
    )
    return AuthResult(
        user_id=user["id"],
        token=token,
        session_id=session_id,
        expires_at=expires_at,
        max_age=max_age,
        is_new_user=is_new,
    )
