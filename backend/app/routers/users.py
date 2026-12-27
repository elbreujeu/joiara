from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.deps import require_auth

router = APIRouter(tags=["users"])


@router.get("/me")
async def get_me(_auth=Depends(require_auth)) -> dict:
    return {}
