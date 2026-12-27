from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow_iso


async def create_otp(
    session: AsyncSession,
    *,
    email: str,
    code_hash: str,
    purpose: str,
    expires_at: str,
    request_ip: str,
    user_agent: str,
) -> int:
    result = await session.execute(
        text(
            "INSERT INTO email_otps ("
            "email, code_hash, purpose, attempts, expires_at, created_at, request_ip, user_agent"
            ") VALUES (:email, :code_hash, :purpose, 0, :expires_at, :now, :ip, :ua)"
        ),
        {
            "email": email,
            "code_hash": code_hash,
            "purpose": purpose,
            "expires_at": expires_at,
            "now": utcnow_iso(),
            "ip": request_ip,
            "ua": user_agent,
        },
    )
    return int(result.lastrowid or 0)


async def get_latest_otp(
    session: AsyncSession, email: str, purpose: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM email_otps "
                "WHERE email = :email AND purpose = :purpose "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"email": email, "purpose": purpose},
        )
    ).mappings().first()
    return dict(row) if row else None


async def get_latest_otp_created_at(session: AsyncSession, email: str) -> str | None:
    row = (
        await session.execute(
            text("SELECT created_at FROM email_otps WHERE email = :email ORDER BY id DESC LIMIT 1"),
            {"email": email},
        )
    ).first()
    return row[0] if row else None


async def increment_otp_attempts(session: AsyncSession, otp_id: int) -> None:
    await session.execute(
        text("UPDATE email_otps SET attempts = attempts + 1 WHERE id = :id"),
        {"id": otp_id},
    )


async def consume_otp(session: AsyncSession, otp_id: int) -> None:
    await session.execute(
        text("UPDATE email_otps SET consumed_at = :now WHERE id = :id"),
        {"now": utcnow_iso(), "id": otp_id},
    )
