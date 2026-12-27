from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.ratelimit import RateLimiter
from app.core.request_info import RequestInfo
from app.core.security import (
    constant_time_equals,
    hash_otp,
    hash_password,
    new_token,
    sha256_hex,
    verify_password,
)
from app.core.timeutil import iso, iso_after, is_past, parse_iso, utcnow
from app.db.database import Database
from app.repositories import otp as otp_repo
from app.repositories import sessions as sessions_repo
from app.repositories import users as users_repo
from app.services.audit import record_audit_event
from app.services.mail import get_mailer

logger = logging.getLogger("joiara.auth")


@dataclass
class AuthResult:
    user_id: int
    token: str
    session_id: int
    expires_at: str
    max_age: int
    is_new_user: bool = False


def _audit(
    database: Database,
    info: RequestInfo,
    event_type: str,
    *,
    user_id: int | None = None,
    session_id: int | None = None,
    status_code: int | None = 200,
    metadata: dict | None = None,
):
    return record_audit_event(
        database,
        info=info,
        event_type=event_type,
        user_id=user_id,
        session_id=session_id,
        status_code=status_code,
        metadata=metadata,
    )


def _conflict(last_login_method: str, email: str) -> AppError:
    return AppError(
        409,
        "login_method_conflict",
        f"This email is linked to {last_login_method} sign-in.",
        data={"email": email, "lastLoginMethod": last_login_method},
    )


def _check_email_conflict_for_login(user: dict | None, email: str) -> None:
    if user and user["login_provider"] in {"google", "apple"}:
        raise _conflict(user["login_provider"], email)


async def issue_session(
    session: AsyncSession,
    settings: Settings,
    info: RequestInfo,
    user_id: int,
) -> tuple[str, int, str, int]:
    token = new_token(32)
    expires_dt = utcnow() + timedelta(days=settings.session_ttl_days)
    expires_at = iso(expires_dt)
    max_age = settings.session_ttl_days * 24 * 60 * 60
    session_id = await sessions_repo.create_session(
        session,
        user_id=user_id,
        token_hash=sha256_hex(token),
        expires_at=expires_at,
        ip=info.ip,
        user_agent=info.user_agent,
    )
    return token, session_id, expires_at, max_age


def set_auth_cookies(
    response: Response,
    settings: Settings,
    *,
    token: str,
    max_age: int,
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=settings.session_hint_cookie_name,
        value="1",
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.delete_cookie(
        key=settings.session_hint_cookie_name,
        path="/",
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
    )


async def _check_rate(
    limiter: RateLimiter,
    database: Database,
    info: RequestInfo,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    event_type: str,
    metadata: dict | None = None,
) -> None:
    allowed, retry_after = limiter.hit(key, limit, window_seconds)
    if not allowed:
        await _audit(
            database,
            info,
            event_type,
            status_code=429,
            metadata={"reason": "rate_limited", **(metadata or {})},
        )
        raise AppError(
            429,
            "rate_limited",
            "Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


async def request_email_code(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    *,
    email: str,
    purpose: str,
) -> dict:
    email = email.strip().lower()

    last_created = await otp_repo.get_latest_otp_created_at(session, email)
    if last_created:
        elapsed = (utcnow() - parse_iso(last_created)).total_seconds()
        if elapsed < settings.otp_resend_cooldown_seconds:
            retry = max(1, int(settings.otp_resend_cooldown_seconds - elapsed))
            await _audit(
                database,
                info,
                "otp_rate_limited",
                status_code=429,
                metadata={"email": email, "purpose": purpose, "reason": "cooldown"},
            )
            raise AppError(
                429,
                "otp_cooldown",
                f"Please wait {retry} seconds before requesting another code.",
                headers={"Retry-After": str(retry)},
            )

    await _check_rate(
        limiter,
        database,
        info,
        key=f"otp:email:{email}",
        limit=settings.otp_rate_limit_per_hour,
        window_seconds=3600,
        event_type="otp_rate_limited",
        metadata={"email": email, "purpose": purpose},
    )
    await _check_rate(
        limiter,
        database,
        info,
        key=f"otp:ip:{info.ip or 'unknown'}",
        limit=settings.otp_rate_limit_per_hour * 5,
        window_seconds=3600,
        event_type="otp_rate_limited",
        metadata={"email": email, "purpose": purpose},
    )

    user = await users_repo.get_user_by_email(session, email)
    if purpose == "signup" and user:
        if user["login_provider"] in {"google", "apple"}:
            await _audit(
                database,
                info,
                "login_conflict",
                user_id=user["id"],
                status_code=409,
                metadata={
                    "email": email,
                    "attempted": "email",
                    "lastLoginMethod": user["login_provider"],
                },
            )
            raise _conflict(user["login_provider"], email)
        raise AppError(
            409,
            "email_already_registered",
            "An account with this email already exists. Please sign in instead.",
        )
    if purpose == "login":
        try:
            _check_email_conflict_for_login(user, email)
        except AppError:
            if user:
                await _audit(
                    database,
                    info,
                    "login_conflict",
                    user_id=user["id"],
                    status_code=409,
                    metadata={
                        "email": email,
                        "attempted": "email",
                        "lastLoginMethod": user["login_provider"],
                    },
                )
            raise
    if purpose == "password_reset":
        # Avoid account enumeration and don't email non-email accounts.
        if not user or user["login_provider"] != "email":
            return {"success": True}

    code = f"{secrets.randbelow(1_000_000):06d}"
    await otp_repo.create_otp(
        session,
        email=email,
        code_hash=hash_otp(settings.secret_key, code),
        purpose=purpose,
        expires_at=iso_after(minutes=settings.otp_ttl_minutes),
        request_ip=info.ip,
        user_agent=info.user_agent,
    )
    await session.commit()

    mailer = get_mailer(settings)
    subject = "Your joiara verification code"
    body = (
        f"Your joiara verification code is {code}.\n\n"
        f"It expires in {settings.otp_ttl_minutes} minutes.\n"
        "If you did not request this code, you can ignore this email."
    )
    try:
        await mailer.send(to=email, subject=subject, body=body)
    except Exception:
        logger.exception("otp_email_send_failed to=%s", email)
        await _audit(
            database,
            info,
            "otp_delivery_failed",
            status_code=500,
            metadata={"email": email, "purpose": purpose, "delivery": mailer.kind},
        )
        raise AppError(500, "email_send_failed", "Could not send verification email")

    await _audit(
        database,
        info,
        "otp_requested",
        user_id=user["id"] if user else None,
        metadata={"email": email, "purpose": purpose, "delivery": mailer.kind},
    )
    result: dict = {"success": True}
    if settings.dev_show_otp:
        result["devCode"] = code
    return result


async def _verify_otp(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    email: str,
    code: str,
    purpose: str,
    user_id: int | None = None,
) -> None:
    row = await otp_repo.get_latest_otp(session, email, purpose)
    if not row or row["consumed_at"]:
        await _audit(
            database,
            info,
            "otp_failed",
            user_id=user_id,
            status_code=400,
            metadata={"email": email, "purpose": purpose, "reason": "missing_or_consumed"},
        )
        raise AppError(400, "invalid_code", "Invalid or expired code")
    if is_past(row["expires_at"]):
        await _audit(
            database,
            info,
            "otp_failed",
            user_id=user_id,
            status_code=400,
            metadata={"email": email, "purpose": purpose, "reason": "expired"},
        )
        raise AppError(400, "invalid_code", "Invalid or expired code")
    if int(row["attempts"]) >= settings.otp_max_attempts:
        await _audit(
            database,
            info,
            "otp_failed",
            user_id=user_id,
            status_code=400,
            metadata={"email": email, "purpose": purpose, "reason": "too_many_attempts"},
        )
        raise AppError(400, "invalid_code", "Invalid or expired code")

    expected = row["code_hash"]
    actual = hash_otp(settings.secret_key, code.strip())
    if not constant_time_equals(expected, actual):
        await otp_repo.increment_otp_attempts(session, row["id"])
        await session.commit()
        await _audit(
            database,
            info,
            "otp_failed",
            user_id=user_id,
            status_code=400,
            metadata={"email": email, "purpose": purpose, "reason": "wrong_code"},
        )
        raise AppError(400, "invalid_code", "Invalid or expired code")

    await otp_repo.consume_otp(session, row["id"])
    await session.commit()


async def email_login(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    *,
    email: str,
    code: str,
    invitation_code: str | None = None,
) -> AuthResult:
    email = email.strip().lower()
    await _check_rate(
        limiter,
        database,
        info,
        key=f"login:ip:{info.ip or 'unknown'}",
        limit=settings.login_rate_limit_per_15min,
        window_seconds=900,
        event_type="login_rate_limited",
        metadata={"email": email, "method": "email_code"},
    )
    user = await users_repo.get_user_by_email(session, email)
    if user and user["login_provider"] in {"google", "apple"}:
        await _audit(
            database,
            info,
            "login_conflict",
            user_id=user["id"],
            status_code=409,
            metadata={
                "email": email,
                "attempted": "email",
                "lastLoginMethod": user["login_provider"],
            },
        )
        raise _conflict(user["login_provider"], email)

    await _verify_otp(
        session,
        database,
        settings,
        info,
        email=email,
        code=code,
        purpose="login",
        user_id=user["id"] if user else None,
    )

    is_new = False
    if user is None:
        user = await users_repo.create_user(
            session,
            settings,
            email=email,
            login_provider="email",
            email_verified=True,
            profile_setup_required=True,
        )
        await session.commit()
        is_new = True
        await _audit(
            database,
            info,
            "account_created",
            user_id=user["id"],
            metadata={"email": email, "provider": "email", "method": "email_code"},
        )
    else:
        await users_repo.update_user_fields(session, user["id"], {"email_verified": 1})
        await session.commit()

    token, session_id, expires_at, max_age = await issue_session(
        session, settings, info, user["id"]
    )
    await session.commit()
    await _audit(
        database,
        info,
        "login_success",
        user_id=user["id"],
        session_id=session_id,
        metadata={"method": "email_code", "isNewUser": is_new},
    )
    del invitation_code  # invitation redemption lands in Phase 5
    return AuthResult(
        user_id=user["id"],
        token=token,
        session_id=session_id,
        expires_at=expires_at,
        max_age=max_age,
        is_new_user=is_new,
    )


async def password_register(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    *,
    email: str,
    code: str,
    password: str,
    invitation_code: str | None = None,
) -> AuthResult:
    email = email.strip().lower()
    await _check_rate(
        limiter,
        database,
        info,
        key=f"login:ip:{info.ip or 'unknown'}",
        limit=settings.login_rate_limit_per_15min,
        window_seconds=900,
        event_type="login_rate_limited",
        metadata={"email": email, "method": "password_register"},
    )
    user = await users_repo.get_user_by_email(session, email)
    if user:
        if user["login_provider"] in {"google", "apple"}:
            await _audit(
                database,
                info,
                "login_conflict",
                user_id=user["id"],
                status_code=409,
                metadata={
                    "email": email,
                    "attempted": "email",
                    "lastLoginMethod": user["login_provider"],
                },
            )
            raise _conflict(user["login_provider"], email)
        raise AppError(
            409,
            "email_already_registered",
            "An account with this email already exists. Please sign in instead.",
        )

    await _verify_otp(
        session,
        database,
        settings,
        info,
        email=email,
        code=code,
        purpose="signup",
    )

    password_hash = hash_password(password)
    user = await users_repo.create_user(
        session,
        settings,
        email=email,
        login_provider="email",
        password_hash=password_hash,
        email_verified=True,
        profile_setup_required=True,
    )
    await session.commit()
    await _audit(
        database,
        info,
        "account_created",
        user_id=user["id"],
        metadata={"email": email, "provider": "email", "method": "password"},
    )

    token, session_id, expires_at, max_age = await issue_session(
        session, settings, info, user["id"]
    )
    await session.commit()
    await _audit(
        database,
        info,
        "login_success",
        user_id=user["id"],
        session_id=session_id,
        metadata={"method": "password_register", "isNewUser": True},
    )
    del invitation_code
    return AuthResult(
        user_id=user["id"],
        token=token,
        session_id=session_id,
        expires_at=expires_at,
        max_age=max_age,
        is_new_user=True,
    )


async def password_login(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    *,
    email: str,
    password: str,
) -> AuthResult:
    email = email.strip().lower()
    await _check_rate(
        limiter,
        database,
        info,
        key=f"login:ip:{info.ip or 'unknown'}",
        limit=settings.login_rate_limit_per_15min,
        window_seconds=900,
        event_type="login_rate_limited",
        metadata={"email": email, "method": "password"},
    )
    await _check_rate(
        limiter,
        database,
        info,
        key=f"login:email:{email}",
        limit=10,
        window_seconds=900,
        event_type="login_rate_limited",
        metadata={"email": email, "method": "password"},
    )
    user = await users_repo.get_user_by_email(session, email)
    if user and user["login_provider"] in {"google", "apple"}:
        await _audit(
            database,
            info,
            "login_conflict",
            user_id=user["id"],
            status_code=409,
            metadata={
                "email": email,
                "attempted": "email",
                "lastLoginMethod": user["login_provider"],
            },
        )
        raise _conflict(user["login_provider"], email)

    password_hash = user["password_hash"] if user else None
    ok = verify_password(password_hash, password)
    if not user or not ok:
        await _audit(
            database,
            info,
            "password_login_failed",
            user_id=user["id"] if user else None,
            status_code=401,
            metadata={"email": email},
        )
        raise AppError(401, "invalid_credentials", "Invalid email or password")

    token, session_id, expires_at, max_age = await issue_session(
        session, settings, info, user["id"]
    )
    await session.commit()
    await _audit(
        database,
        info,
        "login_success",
        user_id=user["id"],
        session_id=session_id,
        metadata={"method": "password", "isNewUser": False},
    )
    return AuthResult(
        user_id=user["id"],
        token=token,
        session_id=session_id,
        expires_at=expires_at,
        max_age=max_age,
        is_new_user=False,
    )


async def password_forgot(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    limiter: RateLimiter,
    info: RequestInfo,
    *,
    email: str,
) -> dict:
    email = email.strip().lower()
    result = await request_email_code(
        session,
        database,
        settings,
        limiter,
        info,
        email=email,
        purpose="password_reset",
    )
    await _audit(
        database,
        info,
        "password_reset_requested",
        metadata={"email": email, "sent": "devCode" in result},
    )
    return result


async def password_reset(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    email: str,
    code: str,
    new_password: str,
) -> None:
    email = email.strip().lower()
    user = await users_repo.get_user_by_email(session, email)
    if not user or user["login_provider"] != "email":
        await _audit(
            database,
            info,
            "password_reset_failed",
            status_code=400,
            metadata={"email": email, "reason": "account_unavailable"},
        )
        raise AppError(400, "invalid_code", "Invalid or expired code")
    await _verify_otp(
        session,
        database,
        settings,
        info,
        email=email,
        code=code,
        purpose="password_reset",
        user_id=user["id"],
    )
    await users_repo.update_user_fields(
        session, user["id"], {"password_hash": hash_password(new_password)}
    )
    await sessions_repo.revoke_all_user_sessions(session, user["id"])
    await session.commit()
    await _audit(
        database,
        info,
        "password_reset_success",
        user_id=user["id"],
        metadata={"email": email},
    )


async def password_change(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user: dict,
    current_password: str | None,
    new_password: str,
) -> None:
    if user["password_hash"]:
        if not current_password or not verify_password(user["password_hash"], current_password):
            await _audit(
                database,
                info,
                "password_change_failed",
                user_id=user["id"],
                status_code=400,
                metadata={"reason": "invalid_current_password"},
            )
            raise AppError(400, "invalid_current_password", "Current password is incorrect")
    await users_repo.update_user_fields(
        session, user["id"], {"password_hash": hash_password(new_password)}
    )
    await session.commit()
    await _audit(
        database,
        info,
        "password_changed",
        user_id=user["id"],
        metadata={"hadPassword": bool(user["password_hash"])},
    )


async def logout_session(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    session_row: dict | None,
) -> None:
    if session_row:
        await sessions_repo.revoke_session(session, session_row["id"])
        await session.commit()
        await _audit(
            database,
            info,
            "logout",
            user_id=session_row["user_id"],
            session_id=session_row["id"],
            metadata={},
        )
