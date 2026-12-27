from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow_iso


async def create_oauth_state(
    session: AsyncSession,
    *,
    state: str,
    provider: str,
    code_verifier: str,
    nonce: str,
    redirect_uri: str,
    expires_at: str,
) -> None:
    await session.execute(
        text(
            "INSERT INTO oauth_states ("
            "state, provider, code_verifier, nonce, redirect_uri, created_at, expires_at"
            ") VALUES (:state, :provider, :verifier, :nonce, :redirect_uri, :now, :expires_at)"
        ),
        {
            "state": state,
            "provider": provider,
            "verifier": code_verifier,
            "nonce": nonce,
            "redirect_uri": redirect_uri,
            "now": utcnow_iso(),
            "expires_at": expires_at,
        },
    )


async def get_oauth_state(session: AsyncSession, state: str) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM oauth_states WHERE state = :state"),
            {"state": state},
        )
    ).mappings().first()
    return dict(row) if row else None


async def consume_oauth_state(session: AsyncSession, state: str) -> None:
    await session.execute(
        text("UPDATE oauth_states SET consumed_at = :now WHERE state = :state"),
        {"now": utcnow_iso(), "state": state},
    )
