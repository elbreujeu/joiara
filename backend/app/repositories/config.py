from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.request_info import utcnow_iso


async def get_config_value(session: AsyncSession, key: str) -> dict | None:
    result = await session.execute(
        text("SELECT value_json FROM app_config WHERE key = :key"),
        {"key": key},
    )
    row = result.first()
    if row is None:
        return None
    return json.loads(row[0])


async def set_config_value(session: AsyncSession, key: str, value: dict) -> None:
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT INTO app_config(key, value_json, updated_at) "
            "VALUES (:key, :value_json, :updated_at) "
            "ON CONFLICT(key) DO UPDATE SET "
            "value_json = excluded.value_json, updated_at = excluded.updated_at"
        ),
        {
            "key": key,
            "value_json": json.dumps(value, ensure_ascii=False),
            "updated_at": now,
        },
    )
