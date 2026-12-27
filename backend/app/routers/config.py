from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db
from app.services.config import get_common_config_payload, get_startup_payload

router = APIRouter(tags=["config"])


@router.get("/startup")
async def startup(
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await get_startup_payload(session)


@router.get("/config")
async def common_config(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await get_common_config_payload(session, request.app.state.settings)
