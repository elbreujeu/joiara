from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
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
from app.schemas.chat import (
    ChatPatchIn,
    ContinueIn,
    CustomMemoryIn,
    InspirationIn,
    MemoryPreviewIn,
    MemorySaveIn,
    MessageEditIn,
    PersonaIn,
    PersonaSelectIn,
    RegenerateIn,
    RetryIn,
    SendMessageIn,
    StartChatIn,
)
from app.services import chat as chat_service
from app.services.images import MAX_UPLOAD_BYTES

router = APIRouter(tags=["chat"])


def _check_llm_rate(request: Request, auth: AuthContext, settings: Settings) -> None:
    enforce_rate_limit(
        request,
        key=f"llm:{auth.user_id}",
        limit=settings.llm_rate_limit_per_5min,
        window_seconds=300,
    )


def _check_upload_rate(request: Request, auth: AuthContext, settings: Settings) -> None:
    enforce_rate_limit(
        request,
        key=f"upload:{auth.user_id}",
        limit=settings.upload_rate_limit_per_hour,
        window_seconds=3600,
    )


def _sse_response(generator) -> StreamingResponse:
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# --- Chats -------------------------------------------------------------
@router.post("/chats")
async def start_chat(
    request: Request,
    body: StartChatIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.start_chat(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        character_id=body.characterId,
        create_new=body.createNew,
    )


@router.get("/chats")
async def list_chats(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.list_chats(
        session, settings, user_id=auth.user_id, cursor=cursor, limit=limit
    )


@router.get("/chats/{chat_id}")
async def get_chat_detail(
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.build_chat_detail(
        session, settings, auth.user_id, chat_id
    )


@router.patch("/chats/{chat_id}")
async def patch_chat(
    request: Request,
    chat_id: int,
    body: ChatPatchIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.patch_chat(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        values=body.model_dump(),
        provided=set(body.model_fields_set),
    )


@router.delete("/chats/{chat_id}")
async def delete_chat(
    request: Request,
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.delete_chat(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
    )


@router.post("/chats/{chat_id}/reset")
async def reset_chat(
    request: Request,
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.reset_chat(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
    )


@router.post("/chats/{chat_id}/enter-actions")
async def enter_actions(
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.enter_actions(
        session, user_id=auth.user_id, chat_id=chat_id
    )


@router.get("/chats/{chat_id}/messages")
async def history(
    chat_id: int,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    direction: str | None = None,
    anchorMessageId: int | None = None,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.get_history(
        session,
        user_id=auth.user_id,
        chat_id=chat_id,
        cursor=cursor,
        limit=limit,
        direction=direction,
        anchor_message_id=anchorMessageId,
    )


@router.get("/chats/{chat_id}/messages/search")
async def search_messages(
    chat_id: int,
    q: str | None = None,
    keyword: str | None = None,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.search_messages(
        session,
        user_id=auth.user_id,
        chat_id=chat_id,
        keyword=q if q is not None else keyword,
        cursor=cursor,
        limit=limit,
    )


@router.post("/chats/{chat_id}/messages/stream")
async def send_message_stream(
    request: Request,
    chat_id: int,
    body: SendMessageIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    _check_llm_rate(request, auth, settings)
    prepared = await chat_service.prepare_completion(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        content=body.content,
        client_request_id=body.clientRequestId,
        inspiration_id=body.inspirationId,
    )
    return _sse_response(
        chat_service.message_sse_stream(
            database,
            settings,
            prepared,
            get_request_info(request),
            user_id=auth.user_id,
            session_id=auth.session_id,
        )
    )


@router.post("/messages/{message_id}/continue/stream")
async def continue_stream(
    request: Request,
    message_id: int,
    body: ContinueIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    _check_llm_rate(request, auth, settings)
    message = await chat_service.chat_repo.get_message(session, message_id)
    if not message or message["status"] == "deleted":
        raise AppError(404, "message_not_found", "Message not found")
    chat_id = int(message["chat_id"])
    # Ownership is enforced by prepare_continue.
    if body.selectedMessageId:
        target = await chat_service.chat_repo.get_message(session, body.selectedMessageId)
        if target and int(target["chat_id"]) != chat_id:
            raise AppError(400, "invalid_message", "Selected message is not in this chat")
    prepared = await chat_service.prepare_continue(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        client_request_id=body.clientRequestId,
        selected_message_id=message_id,
    )
    return _sse_response(
        chat_service.message_sse_stream(
            database,
            settings,
            prepared,
            get_request_info(request),
            user_id=auth.user_id,
            session_id=auth.session_id,
        )
    )


@router.post("/chats/{chat_id}/retry/stream")
async def retry_stream(
    request: Request,
    chat_id: int,
    body: RetryIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    _check_llm_rate(request, auth, settings)
    prepared = await chat_service.prepare_retry(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        client_request_id=body.clientRequestId,
    )
    return _sse_response(
        chat_service.message_sse_stream(
            database,
            settings,
            prepared,
            get_request_info(request),
            user_id=auth.user_id,
            session_id=auth.session_id,
        )
    )


@router.post("/messages/{message_id}/regenerate/stream")
async def regenerate_stream(
    request: Request,
    message_id: int,
    body: RegenerateIn | None = None,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    _check_llm_rate(request, auth, settings)
    prepared = await chat_service.prepare_regenerate(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        message_id=message_id,
        candidate_index=body.candidateIndex if body else None,
    )
    return _sse_response(
        chat_service.message_sse_stream(
            database,
            settings,
            prepared,
            get_request_info(request),
            user_id=auth.user_id,
            session_id=auth.session_id,
        )
    )


@router.post("/messages/{message_id}/inner-thought/stream")
async def inner_thought_stream(
    request: Request,
    message_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    _check_llm_rate(request, auth, settings)
    prepared = await chat_service.prepare_inner_thought(
        session,
        database,
        settings,
        user_id=auth.user_id,
        message_id=message_id,
    )
    return _sse_response(
        chat_service.inner_thought_sse_stream(
            database,
            settings,
            prepared,
            get_request_info(request),
            user_id=auth.user_id,
            session_id=auth.session_id,
        )
    )


@router.patch("/messages/{message_id}")
async def edit_message(
    request: Request,
    message_id: int,
    body: MessageEditIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.edit_message(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        message_id=message_id,
        content=body.content,
    )


@router.delete("/messages/{message_id}")
async def delete_message(
    request: Request,
    message_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.delete_message(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        message_id=message_id,
    )


@router.post("/chats/{chat_id}/inspiration")
async def inspiration(
    request: Request,
    chat_id: int,
    body: InspirationIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    _check_llm_rate(request, auth, settings)
    return await chat_service.generate_inspiration(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        session_id=auth.session_id,
        chat_id=chat_id,
        client_request_id=body.clientRequestId,
    )


# --- Memory / custom memory -------------------------------------------
@router.get("/chats/{chat_id}/memory")
async def get_memory(
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.get_memory_detail(
        session, user_id=auth.user_id, chat_id=chat_id
    )


@router.post("/chats/{chat_id}/memory/preview")
async def preview_memory(
    chat_id: int,
    body: MemoryPreviewIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.preview_memory(
        session, user_id=auth.user_id, chat_id=chat_id, max_tokens=body.maxTokens
    )


@router.put("/chats/{chat_id}/memory")
async def save_memory(
    request: Request,
    chat_id: int,
    body: MemorySaveIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.save_memory_config(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        enabled=body.enabled,
        max_tokens=body.maxTokens,
        global_policy=body.globalPolicy,
        apply_all=body.applyAll,
    )


@router.get("/chats/{chat_id}/custom-memory")
async def get_custom_memory(
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.get_custom_memory_detail(
        session, settings, user_id=auth.user_id, chat_id=chat_id
    )


@router.put("/chats/{chat_id}/custom-memory")
async def save_custom_memory(
    request: Request,
    chat_id: int,
    body: CustomMemoryIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.save_custom_memory(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        content=body.content,
    )


# --- Intimacy ----------------------------------------------------------
@router.get("/chats/{chat_id}/intimacy")
async def intimacy_detail(
    chat_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.get_intimacy_detail(
        session, user_id=auth.user_id, chat_id=chat_id
    )


@router.post("/chats/{chat_id}/intimacy/gifts/{completed_level}/open")
async def open_intimacy_gift(
    request: Request,
    chat_id: int,
    completed_level: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.open_intimacy_gift(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        completed_level=completed_level,
    )


# --- Personas ----------------------------------------------------------
@router.get("/personas")
async def list_personas(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.list_personas(session, settings, user_id=auth.user_id)


@router.post("/personas")
async def create_persona(
    request: Request,
    body: PersonaIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await chat_service.create_persona(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        values=body.model_dump(),
    )


@router.put("/personas/{persona_id}")
async def update_persona(
    request: Request,
    persona_id: int,
    body: PersonaIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.update_persona(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        persona_id=persona_id,
        values=body.model_dump(),
    )


@router.delete("/personas/{persona_id}")
async def delete_persona(
    request: Request,
    persona_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.delete_persona(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        persona_id=persona_id,
    )


@router.post("/personas/upload-image")
async def upload_persona_image(
    request: Request,
    file: UploadFile | None = File(default=None),
    fileName: UploadFile | None = File(default=None),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    _check_upload_rate(request, auth, settings)
    upload = file or fileName
    if upload is None:
        raise AppError(422, "validation_error", "Invalid request", fields={"file": "File is required"})
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    return await chat_service.upload_persona_image(
        session,
        settings,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        data=data,
        content_type=upload.content_type,
    )


@router.post("/chats/{chat_id}/persona")
async def select_persona(
    request: Request,
    chat_id: int,
    body: PersonaSelectIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await chat_service.select_persona(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        chat_id=chat_id,
        persona_id=body.personaId,
    )
