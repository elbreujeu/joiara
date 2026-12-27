from __future__ import annotations

import logging
from typing import Any

from app.core.request_info import RequestInfo
from app.db.database import Database
from app.repositories.audit import insert_audit_event

logger = logging.getLogger("joiara.audit")


async def record_audit_event(
    database: Database,
    *,
    info: RequestInfo,
    event_type: str,
    user_id: int | None = None,
    session_id: int | None = None,
    status_code: int | None = 200,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Best-effort audit logger.

    Uses its own short transaction so failure-path events still persist even if
    the request's main transaction rolls back.
    """
    try:
        async with database.session_factory() as session:
            await insert_audit_event(
                session,
                event_type=event_type,
                info=info,
                user_id=user_id,
                session_id=session_id,
                status_code=status_code,
                metadata=metadata,
            )
            await session.commit()
    except Exception:
        logger.exception("audit_write_failed event_type=%s", event_type)
