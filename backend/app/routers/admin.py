from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.deps import (
    get_app_settings,
    get_db,
    get_database,
    get_request_info,
    require_admin,
)
from app.core.errors import AppError
from app.db.database import Database
from app.schemas.engagement import AdminConfigIn, AdminNotificationIn, AdminReportStatusIn
from app.services import engagement as engagement_service
from app.services.audit import record_audit_event
from app.repositories.config import set_config_value

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


async def _count(session: AsyncSession, query: str) -> int:
    return int((await session.execute(text(query))).scalar_one())


@router.get("/overview")
async def admin_overview(session: AsyncSession = Depends(get_db)) -> dict:
    return {
        "users": await _count(session, "SELECT COUNT(*) FROM users WHERE deleted_at IS NULL"),
        "deletedUsers": await _count(session, "SELECT COUNT(*) FROM users WHERE deleted_at IS NOT NULL"),
        "characters": await _count(session, "SELECT COUNT(*) FROM characters WHERE deleted_at IS NULL"),
        "chats": await _count(session, "SELECT COUNT(*) FROM chats WHERE deleted_at IS NULL"),
        "messages": await _count(session, "SELECT COUNT(*) FROM messages WHERE status!='deleted'"),
        "llmRequests": await _count(session, "SELECT COUNT(*) FROM llm_requests"),
        "llmErrors": await _count(session, "SELECT COUNT(*) FROM llm_requests WHERE status='error'"),
        "orders": await _count(session, "SELECT COUNT(*) FROM payment_orders"),
        "deliveredOrders": await _count(session, "SELECT COUNT(*) FROM payment_orders WHERE status='delivered'"),
        "feedback": await _count(session, "SELECT COUNT(*) FROM feedback"),
        "openReports": await _count(session, "SELECT COUNT(*) FROM content_reports WHERE status='open'"),
        "notifications": await _count(session, "SELECT COUNT(*) FROM notifications"),
    }


@router.get("/users")
async def admin_users(
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await session.execute(
            text(
                "SELECT id, email, name, role, login_provider, profile_setup_required, "
                "email_verified, deleted_at, created_at, updated_at "
                "FROM users ORDER BY id DESC LIMIT :limit"
            ),
            {"limit": limit},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "uid": r["id"],
                "email": r["email"],
                "name": r["name"],
                "role": r["role"],
                "loginProvider": r["login_provider"],
                "profileSetupRequired": bool(r["profile_setup_required"]),
                "emailVerified": bool(r["email_verified"]),
                "deletedAt": r["deleted_at"],
                "createdAt": r["created_at"],
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]
    }


@router.get("/audit-events")
async def admin_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    event_type: str | None = None,
    user_id: int | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict:
    clauses = []
    params: dict[str, Any] = {"limit": limit}
    if event_type:
        clauses.append("event_type=:event_type")
        params["event_type"] = event_type
    if user_id is not None:
        clauses.append("user_id=:user_id")
        params["user_id"] = user_id
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = (
        await session.execute(
            text(f"SELECT * FROM audit_events {where} ORDER BY id DESC LIMIT :limit"), params
        )
    ).mappings().all()
    items = []
    for r in rows:
        item = dict(r)
        try:
            item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        except (ValueError, TypeError):
            item["metadata"] = {}
        items.append(item)
    return {"items": items}


def _llm_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "requestId": row["request_id"],
        "userId": row["user_id"],
        "sessionId": row["session_id"],
        "chatId": row["chat_id"],
        "messageId": row["message_id"],
        "clientRequestId": row["client_request_id"],
        "kind": row["kind"],
        "provider": row["provider"],
        "baseUrl": row["base_url"],
        "model": row["model"],
        "stream": bool(row["stream"]),
        "status": row["status"],
        "httpStatus": row["http_status"],
        "errorCode": row["error_code"],
        "errorMessage": row["error_message"],
        "promptTokens": row["prompt_tokens"],
        "completionTokens": row["completion_tokens"],
        "reasoningTokens": row["reasoning_tokens"],
        "totalTokens": row["total_tokens"],
        "finishReason": row["finish_reason"],
        "latencyMs": row["latency_ms"],
        "timeToFirstTokenMs": row["time_to_first_token_ms"],
        "ip": row["ip"],
        "userAgent": row["user_agent"],
        "cuid": row["cuid"],
        "localLanguage": row["local_language"],
        "localTimezone": row["local_timezone"],
        "requestFile": row["request_file"],
        "responseFile": row["response_file"],
        "createdAt": row["created_at"],
        "completedAt": row["completed_at"],
    }


@router.get("/llm-requests")
async def admin_llm_requests(
    limit: int = Query(default=100, ge=1, le=500),
    user_id: int | None = None,
    chat_id: int | None = None,
    kind: str | None = None,
    status: str | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict:
    clauses = []
    params: dict[str, Any] = {"limit": limit}
    if user_id is not None:
        clauses.append("user_id=:user_id")
        params["user_id"] = user_id
    if chat_id is not None:
        clauses.append("chat_id=:chat_id")
        params["chat_id"] = chat_id
    if kind:
        clauses.append("kind=:kind")
        params["kind"] = kind
    if status:
        clauses.append("status=:status")
        params["status"] = status
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = (
        await session.execute(
            text(f"SELECT * FROM llm_requests {where} ORDER BY id DESC LIMIT :limit"),
            params,
        )
    ).mappings().all()
    return {"items": [_llm_row(dict(r)) for r in rows]}


@router.get("/llm-requests/{request_id}")
async def admin_llm_request_detail(
    request_id: str,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    row = (
        await session.execute(
            text("SELECT * FROM llm_requests WHERE request_id=:rid"), {"rid": request_id}
        )
    ).mappings().first()
    if not row:
        raise AppError(404, "llm_request_not_found", "LLM request not found")
    row_dict = dict(row)

    def read_json(rel_path: str) -> Any:
        path = settings.resolved_requests_dir / rel_path
        if not path.is_file():
            return None
        text_content = path.read_text(encoding="utf-8", errors="replace")
        try:
            return json.loads(text_content)
        except ValueError:
            return text_content

    return {
        "metadata": _llm_row(row_dict),
        "request": read_json(row_dict["request_file"]),
        "response": read_json(row_dict["response_file"]),
    }


@router.get("/reports")
async def admin_reports(
    limit: int = Query(default=100, ge=1, le=500),
    status: str | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict:
    params: dict[str, Any] = {"limit": limit}
    where = ""
    if status:
        where = "WHERE status=:status"
        params["status"] = status
    rows = (
        await session.execute(
            text(f"SELECT * FROM content_reports {where} ORDER BY id DESC LIMIT :limit"),
            params,
        )
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.patch("/reports/{report_id}")
async def admin_update_report(
    request: Request,
    report_id: int,
    body: AdminReportStatusIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    existing = (
        await session.execute(
            text("SELECT id FROM content_reports WHERE id=:id"), {"id": report_id}
        )
    ).first()
    if not existing:
        raise AppError(404, "report_not_found", "Report not found")
    await session.execute(
        text("UPDATE content_reports SET status=:status WHERE id=:id"),
        {"status": body.status, "id": report_id},
    )
    await session.commit()
    await record_audit_event(
        database,
        info=get_request_info(request),
        event_type="admin_action",
        metadata={"action": "report_status_updated", "reportId": report_id, "status": body.status},
    )
    row = (
        await session.execute(
            text("SELECT * FROM content_reports WHERE id=:id"), {"id": report_id}
        )
    ).mappings().one()
    return dict(row)


@router.get("/feedback")
async def admin_feedback(
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await session.execute(
            text("SELECT * FROM feedback ORDER BY id DESC LIMIT :limit"), {"limit": limit}
        )
    ).mappings().all()
    items = []
    for r in rows:
        try:
            urls = json.loads(r["screenshot_urls_json"] or "[]")
        except (ValueError, TypeError):
            urls = []
        items.append(
            {
                "id": r["id"],
                "userId": r["user_id"],
                "description": r["description"],
                "screenshotUrls": urls,
                "createdAt": r["created_at"],
            }
        )
    return {"items": items}


@router.get("/config")
async def admin_get_config(session: AsyncSession = Depends(get_db)) -> dict:
    rows = (
        await session.execute(text("SELECT * FROM app_config ORDER BY key"))
    ).mappings().all()
    return {
        "items": [
            {
                "key": r["key"],
                "value": json.loads(r["value_json"]),
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]
    }


@router.put("/config/{key}")
async def admin_set_config(
    request: Request,
    key: str,
    body: AdminConfigIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    clean_key = key.strip()
    if not clean_key or len(clean_key) > 64:
        raise AppError(422, "validation_error", "Invalid request", fields={"key": "Invalid config key"})
    await set_config_value(session, clean_key, body.value)
    await session.commit()
    await record_audit_event(
        database,
        info=get_request_info(request),
        event_type="admin_action",
        metadata={"action": "config_updated", "key": clean_key},
    )
    return {"key": clean_key, "value": body.value}


@router.get("/notifications")
async def admin_notifications(
    limit: int = Query(default=100, ge=1, le=200),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await session.execute(
            text(
                "SELECT n.*, "
                "(SELECT COUNT(*) FROM notification_recipients r WHERE r.notification_id=n.id) AS recipients, "
                "(SELECT COUNT(*) FROM notification_recipients r WHERE r.notification_id=n.id AND r.read_at IS NOT NULL) AS read_count "
                "FROM notifications n ORDER BY n.id DESC LIMIT :limit"
            ),
            {"limit": limit},
        )
    ).mappings().all()
    items = []
    for r in rows:
        try:
            cta = json.loads(r["action_json"] or "{}")
        except (ValueError, TypeError):
            cta = {}
        items.append(
            {
                "notificationId": r["id"],
                "title": r["title"],
                "body": r["body"],
                "imageUrl": r["image_url"],
                "cta": cta if cta else None,
                "category": r["category"],
                "publishedAt": r["published_at"],
                "createdAt": r["created_at"],
                "recipientCount": int(r["recipients"]),
                "readCount": int(r["read_count"]),
            }
        )
    return {"items": items}


@router.post("/notifications")
async def admin_create_notification(
    request: Request,
    body: AdminNotificationIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await engagement_service.create_notification(
        session,
        database,
        get_request_info(request),
        title=body.title,
        body=body.body,
        image_url=body.imageUrl,
        cta=body.cta,
        category=body.category,
        broadcast=body.broadcast,
        user_ids=body.userIds,
    )
