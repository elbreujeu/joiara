from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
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
from app.schemas.character import CharacterIn, CharacterUpdateIn, DraftIn, ReportIn
from app.services import characters as chars_service
from app.services.images import MAX_UPLOAD_BYTES

router_public = APIRouter(tags=["characters"])
router_characters = APIRouter(prefix="/characters", tags=["characters"])
router_me = APIRouter(prefix="/me", tags=["characters"])
router_reports = APIRouter(prefix="/reports", tags=["characters"])


@router_public.get("/feed")
async def get_feed(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.feed(
        session, settings, user_id=auth.user_id, cursor=cursor, limit=limit
    )


@router_public.get("/search")
async def search_characters(
    q: str | None = None,
    sid: str | None = None,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.search(
        session,
        settings,
        user_id=auth.user_id,
        q=q,
        sid=sid,
        cursor=cursor,
        limit=limit,
    )


@router_characters.get("/draft")
async def get_draft(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chars_service.get_draft(session, auth.user_id)


@router_characters.put("/draft")
async def save_draft(
    body: DraftIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chars_service.save_draft(session, auth.user_id, body.to_storage())


@router_characters.delete("/draft")
async def clear_draft(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chars_service.clear_draft(session, auth.user_id)


@router_characters.post("/upload-image")
async def upload_character_image(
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
    return await chars_service.upload_character_image(
        session,
        settings,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        data=data,
        content_type=upload.content_type,
    )


@router_characters.post("")
async def create_character(
    request: Request,
    body: CharacterIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.create_character(
        session,
        settings,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        values=body.model_dump(),
    )


@router_characters.get("/{character_id}")
async def get_character(
    character_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.detail(
        session, settings, user_id=auth.user_id, character_id=character_id
    )


@router_characters.patch("/{character_id}")
async def update_character(
    request: Request,
    character_id: int,
    body: CharacterUpdateIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.update_character(
        session,
        settings,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        character_id=character_id,
        values=body.model_dump(),
        provided=set(body.model_fields_set),
    )


@router_characters.delete("/{character_id}")
async def delete_character(
    request: Request,
    character_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chars_service.delete_character(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        character_id=character_id,
    )


@router_characters.post("/{character_id}/favorite")
async def favorite_character(
    request: Request,
    character_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chars_service.set_favorite(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        character_id=character_id,
        favorited=True,
    )


@router_characters.delete("/{character_id}/favorite")
async def unfavorite_character(
    request: Request,
    character_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chars_service.set_favorite(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        character_id=character_id,
        favorited=False,
    )


@router_me.get("/characters")
async def my_characters(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.my_characters(
        session, settings, user_id=auth.user_id, cursor=cursor, limit=limit
    )


@router_me.get("/favorites")
async def favorite_list(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chars_service.favorite_list(
        session, settings, user_id=auth.user_id, cursor=cursor, limit=limit
    )


@router_reports.post("")
async def create_report(
    request: Request,
    body: ReportIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    enforce_rate_limit(
        request,
        key=f"report:{auth.user_id}",
        limit=settings.report_rate_limit_per_hour,
        window_seconds=3600,
    )
    return await chars_service.create_report(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        target_type=body.targetType,
        target_id=str(body.targetId),
        reason=body.reason,
        detail=body.detail,
    )
