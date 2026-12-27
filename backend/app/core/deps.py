from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.db.database import Database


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


async def require_auth(_request: Request):
    """Placeholder auth dependency.

    Phase 1 replaces this with real session lookup; until then protected
    endpoints consistently answer 401 in the documented error shape.
    """
    raise AppError(401, "unauthorized", "Authentication required")
