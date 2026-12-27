from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow_iso


async def create_session(
    session: AsyncSession,
    *,
    user_id: int,
    token_hash: str,
    expires_at: str,
    ip: str,
    user_agent: str,
) -> int:
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO sessions ("
            "user_id, token_hash, created_at, expires_at, last_seen_at, ip, user_agent"
            ") VALUES (:user_id, :token_hash, :now, :expires_at, :now, :ip, :user_agent)"
        ),
        {
            "user_id": user_id,
            "token_hash": token_hash,
            "now": now,
            "expires_at": expires_at,
            "ip": ip,
            "user_agent": user_agent,
        },
    )
    return int(result.lastrowid or 0)


async def get_session_by_token_hash(
    session: AsyncSession, token_hash: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM sessions WHERE token_hash = :token_hash"),
            {"token_hash": token_hash},
        )
    ).mappings().first()
    return dict(row) if row else None


async def touch_session(session: AsyncSession, session_id: int, seen_at: str) -> None:
    await session.execute(
        text("UPDATE sessions SET last_seen_at = :seen_at WHERE id = :id"),
        {"seen_at": seen_at, "id": session_id},
    )


async def revoke_session(session: AsyncSession, session_id: int) -> None:
    await session.execute(
        text(
            "UPDATE sessions SET revoked_at = :now WHERE id = :id AND revoked_at IS NULL"
        ),
        {"now": utcnow_iso(), "id": session_id},
    )


async def revoke_all_user_sessions(session: AsyncSession, user_id: int) -> None:
    await session.execute(
        text(
            "UPDATE sessions SET revoked_at = :now "
            "WHERE user_id = :user_id AND revoked_at IS NULL"
        ),
        {"now": utcnow_iso(), "user_id": user_id},
    )
