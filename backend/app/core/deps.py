from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.security import sha256_hex
from app.core.timeutil import is_past, parse_iso, utcnow, utcnow_iso
from app.db.database import Database
from app.repositories import sessions as sessions_repo
from app.repositories import users as users_repo


@dataclass
class AuthContext:
    user: dict[str, Any]
    session: dict[str, Any]

    @property
    def user_id(self) -> int:
        return int(self.user["id"])

    @property
    def session_id(self) -> int:
        return int(self.session["id"])


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    async with database.session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_request_info(request: Request) -> RequestInfo:
    return request.state.request_info


async def get_optional_auth(
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthContext | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    row = await sessions_repo.get_session_by_token_hash(session, sha256_hex(token))
    if not row or row["revoked_at"] or is_past(row["expires_at"]):
        return None
    user = await users_repo.get_user_by_id(session, row["user_id"])
    if not user:
        return None

    last_seen = row.get("last_seen_at")
    if not last_seen or (utcnow() - parse_iso(last_seen)).total_seconds() > 60:
        await sessions_repo.touch_session(session, row["id"], utcnow_iso())
        await session.commit()

    request.state.user_id = user["id"]
    request.state.session_id = row["id"]
    return AuthContext(user=user, session=row)


async def get_current_auth(
    auth: AuthContext | None = Depends(get_optional_auth),
) -> AuthContext:
    if auth is None:
        raise AppError(401, "unauthorized", "Authentication required")
    return auth


async def require_auth(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    return auth


async def require_admin(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    token = request.headers.get("x-admin-token", "").strip()
    if not token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token:
        raise AppError(401, "unauthorized", "Admin token required")
    if not settings.admin_token or not hmac.compare_digest(token, settings.admin_token):
        raise AppError(403, "invalid_admin_token", "Invalid admin token")
