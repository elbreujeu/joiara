from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.deps import (
    AuthContext,
    get_app_settings,
    get_current_auth,
    get_db,
    get_database,
    get_request_info,
)
from app.core.errors import AppError
from app.core.ratelimit import enforce_rate_limit
from app.db.database import Database
from app.schemas.auth import DeleteAccountIn, ProfileUpdateIn
from app.services import auth as auth_service
from app.services import profile as profile_service
from app.services.images import MAX_UPLOAD_BYTES

router = APIRouter(tags=["users"])


@router.get("/me")
async def get_me(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await profile_service.build_user_snapshot(session, settings, auth.user_id)


@router.patch("/me")
async def update_me(
    request: Request,
    body: ProfileUpdateIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await profile_service.update_profile(
        session,
        settings,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        values=body.model_dump(),
        provided=set(body.model_fields_set),
    )


@router.post("/me/avatar")
async def upload_avatar(
    request: Request,
    file: UploadFile | None = File(default=None),
    fileName: UploadFile | None = File(default=None),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    enforce_rate_limit(
        request,
        key=f"upload:{auth.user_id}",
        limit=settings.upload_rate_limit_per_hour,
        window_seconds=3600,
    )
    upload = file or fileName
    if upload is None:
        raise AppError(422, "validation_error", "Invalid request", fields={"file": "File is required"})
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    return await profile_service.upload_avatar(
        session,
        settings,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        data=data,
        content_type=upload.content_type,
    )


@router.post("/me/delete")
async def delete_me(
    request: Request,
    body: DeleteAccountIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    if not body.confirm:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            fields={"confirm": "Must be true"},
        )
    await profile_service.delete_account(
        session,
        database,
        get_request_info(request),
        user=auth.user,
    )
    response = JSONResponse({"deleted": True})
    auth_service.clear_auth_cookies(response, settings)
    return response
