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
from app.schemas.engagement import (
    FeedbackIn,
    PreferenceUpdateIn,
    PushSubscribeIn,
    PushUnsubscribeIn,
    RedeemInvitationIn,
    SurveyActionIn,
    SurveyCheckIn,
    SurveySubmitIn,
)
from app.services import engagement as engagement_service
from app.services import memory_reels as reels_service
from app.services.audit import record_audit_event
from app.services.images import MAX_UPLOAD_BYTES, save_image_upload

router = APIRouter(tags=["engagement"])


# --- Invitations -------------------------------------------------------
@router.get("/invitations")
async def invitation_detail(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await engagement_service.invitation_detail(session, auth.user_id)


@router.post("/invitations/redeem")
async def redeem_invitation(
    request: Request,
    body: RedeemInvitationIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    enforce_rate_limit(
        request,
        key=f"invite_redeem:{auth.user_id}",
        limit=settings.invite_redeem_rate_limit_per_hour,
        window_seconds=3600,
    )
    return await engagement_service.redeem_invitation(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        invitation_code=body.invitationCode,
    )


# --- Notifications -----------------------------------------------------
@router.get("/notifications/summary")
async def notification_summary(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await engagement_service.notification_summary(session, auth.user_id)


@router.get("/notifications")
async def list_notifications(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await engagement_service.list_notifications(
        session, user_id=auth.user_id, cursor=cursor, limit=limit
    )


@router.post("/notifications/{recipient_id}/read")
async def read_notification(
    request: Request,
    recipient_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await engagement_service.get_notification_detail(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        recipient_id=recipient_id,
    )


@router.patch("/notifications/preferences")
async def update_notification_preference(
    request: Request,
    body: PreferenceUpdateIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await engagement_service.update_notification_preference(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        category=body.category,
        enabled=body.enabled,
    )


@router.post("/notifications/push/subscribe")
async def push_subscribe(
    request: Request,
    body: PushSubscribeIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await engagement_service.subscribe_push(
        session,
        user_id=auth.user_id,
        endpoint=body.endpoint,
        p256dh=body.p256dh,
        auth=body.auth,
        user_agent=get_request_info(request).user_agent,
    )


@router.delete("/notifications/push/subscribe")
async def push_unsubscribe(
    body: PushUnsubscribeIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await engagement_service.unsubscribe_push(
        session, user_id=auth.user_id, endpoint=body.endpoint
    )


# --- Surveys -----------------------------------------------------------
@router.post("/surveys/check")
async def survey_check(
    body: SurveyCheckIn | None = None,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    del body
    return await engagement_service.survey_check(session, user_id=auth.user_id)


@router.post("/surveys/{survey_id}/submit")
async def survey_submit(
    request: Request,
    survey_id: int,
    body: SurveySubmitIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await engagement_service.survey_submit(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        survey_id=survey_id,
        answers=[a.model_dump() for a in body.answers],
    )


@router.post("/surveys/{survey_id}/action")
async def survey_action(
    request: Request,
    survey_id: int,
    body: SurveyActionIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await engagement_service.survey_action(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        survey_id=survey_id,
        action=body.action,
    )


# --- Feedback ----------------------------------------------------------
@router.post("/uploads/image")
async def upload_feedback_image(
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
    relative, url = await save_image_upload(
        settings,
        subdir=f"feedback/{auth.user_id}",
        data=data,
        content_type=upload.content_type,
        max_dimension=1600,
    )
    await record_audit_event(
        database,
        info=get_request_info(request),
        event_type="feedback_image_uploaded",
        user_id=auth.user_id,
        metadata={"path": relative},
    )
    return {"imageUrl": url}


@router.post("/feedback")
async def submit_feedback(
    request: Request,
    body: FeedbackIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    enforce_rate_limit(
        request,
        key=f"feedback:{auth.user_id}",
        limit=settings.feedback_rate_limit_per_hour,
        window_seconds=3600,
    )
    return await engagement_service.submit_feedback(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        description=body.description,
        screenshot_urls=body.screenshotUrls,
    )


# --- Memory reels (placeholder) ---------------------------------------
@router.get("/chats/{chat_id}/memory-reels")
async def list_memory_reels(
    chat_id: int,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await reels_service.list_reels(
        session,
        settings,
        user_id=auth.user_id,
        chat_id=chat_id,
        cursor=cursor,
        limit=limit,
    )


@router.get("/memory-reels/{reel_id}")
async def get_memory_reel(
    reel_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await reels_service.get_reel_detail(
        session, settings, user_id=auth.user_id, reel_id=reel_id
    )


@router.post("/memory-reels/{reel_id}/unlock")
async def unlock_memory_reel(
    request: Request,
    reel_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await reels_service.unlock_reel(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        reel_id=reel_id,
    )


@router.post("/memory-reels/{reel_id}/retry")
async def retry_memory_reel(
    request: Request,
    reel_id: int,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await reels_service.retry_reel(
        session,
        database,
        get_request_info(request),
        settings,
        user_id=auth.user_id,
        reel_id=reel_id,
    )
