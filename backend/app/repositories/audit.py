from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.request_info import RequestInfo, utcnow_iso


async def insert_audit_event(
    session: AsyncSession,
    *,
    event_type: str,
    info: RequestInfo,
    user_id: int | None = None,
    session_id: int | None = None,
    status_code: int | None = 200,
    metadata: dict[str, Any] | None = None,
) -> int:
    result = await session.execute(
        text(
            "INSERT INTO audit_events ("
            "user_id, session_id, event_type, ip, user_agent, request_id, method, path, "
            "status_code, cuid, local_language, local_timezone, metadata_json, created_at"
            ") VALUES ("
            ":user_id, :session_id, :event_type, :ip, :user_agent, :request_id, :method, :path, "
            ":status_code, :cuid, :local_language, :local_timezone, :metadata_json, :created_at"
            ")"
        ),
        {
            "user_id": user_id,
            "session_id": session_id,
            "event_type": event_type,
            "ip": info.ip,
            "user_agent": info.user_agent,
            "request_id": info.request_id,
            "method": info.method,
            "path": info.path,
            "status_code": status_code,
            "cuid": info.cuid,
            "local_language": info.local_language,
            "local_timezone": info.local_timezone,
            "metadata_json": json.dumps(metadata or {}, ensure_ascii=False),
            "created_at": utcnow_iso(),
        },
    )
    return int(result.lastrowid or 0)
