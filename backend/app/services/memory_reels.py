from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import utcnow_iso
from app.db.database import Database
from app.repositories import chat as chat_repo
from app.services import economy
from app.services.audit import record_audit_event
from app.services.characters import decode_cursor, encode_cursor, resolve_media_url


async def ensure_milestone_reel(
    session: AsyncSession, chat: dict[str, Any], milestone_round: int
) -> int | None:
    if milestone_round <= 0:
        return None
    now = utcnow_iso()
    character_name = chat.get("char_name") or "Your character"
    cover = chat.get("char_image") or ""
    title = f"{character_name} · Memory reel"
    script = (
        f"A memory from round {milestone_round} with {character_name}. "
        "Video generation is coming soon — this is a placeholder reel for now."
    )
    result = await session.execute(
        text(
            "INSERT OR IGNORE INTO memory_reels ("
            "chat_id, user_id, milestone_round, status, title, script, cover_url, "
            "video_url, payload_json, created_at, updated_at"
            ") VALUES ("
            ":cid, :uid, :milestone, 'placeholder', :title, :script, :cover, '', '{}', :now, :now)"
        ),
        {
            "cid": int(chat["id"]),
            "uid": int(chat["user_id"]),
            "milestone": milestone_round,
            "title": title,
            "script": script,
            "cover": cover,
            "now": now,
        },
    )
    return int(result.lastrowid or 0) if result.rowcount else None


def serialize_reel(settings: Settings, row: dict[str, Any]) -> dict[str, Any]:
    cover = resolve_media_url(settings, row.get("cover_url") or "")
    char_image = resolve_media_url(settings, row.get("char_image") or "")
    return {
        "memoryReelId": row["id"],
        "chatId": row["chat_id"],
        "milestoneRound": int(row["milestone_round"]),
        "status": row["status"],
        "title": row["title"],
        "script": row["script"],
        "coverUrl": cover,
        "videoUrl": row["video_url"],
        "characterName": row.get("char_name") or "",
        "characterImage": char_image,
        "isPlaceholder": row["status"] == "placeholder",
        "publishedTime": row["created_at"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


async def _owned_chat(session: AsyncSession, user_id: int, chat_id: int) -> dict[str, Any]:
    chat = await chat_repo.get_chat(session, chat_id)
    if not chat or chat.get("deleted_at") or int(chat["user_id"]) != user_id:
        raise AppError(404, "chat_not_found", "Chat not found")
    return chat


async def list_reels(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    chat_id: int,
    cursor: str | None,
    limit: int,
) -> dict[str, Any]:
    await _owned_chat(session, user_id, chat_id)
    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows = (
        await session.execute(
            text(
                "SELECT r.*, ch.name AS char_name, ch.image_url AS char_image "
                "FROM memory_reels r JOIN chats c ON c.id=r.chat_id "
                "JOIN characters ch ON ch.id=c.character_id "
                "WHERE r.chat_id=:cid AND r.user_id=:uid "
                "ORDER BY r.milestone_round DESC, r.id DESC LIMIT :limit OFFSET :offset"
            ),
            {"cid": chat_id, "uid": user_id, "limit": limit + 1, "offset": offset},
        )
    ).mappings().all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "memoryReels": [serialize_reel(settings, dict(r)) for r in rows],
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
    }


async def _get_owned_reel(
    session: AsyncSession, settings: Settings, *, user_id: int, reel_id: int
) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "SELECT r.*, ch.name AS char_name, ch.image_url AS char_image "
                "FROM memory_reels r JOIN chats c ON c.id=r.chat_id "
                "JOIN characters ch ON ch.id=c.character_id "
                "WHERE r.id=:rid AND r.user_id=:uid"
            ),
            {"rid": reel_id, "uid": user_id},
        )
    ).mappings().first()
    if not row:
        raise AppError(404, "memory_reel_not_found", "Memory reel not found")
    return dict(row)


async def get_reel_detail(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    reel_id: int,
) -> dict[str, Any]:
    row = await _get_owned_reel(session, settings, user_id=user_id, reel_id=reel_id)
    ent = await economy.ensure_entitlements_current(session, user_id)
    data = serialize_reel(settings, row)
    data.update(
        {
            "state": {"status": row["status"], "placeholder": True},
            "memoryReelFreeRemaining": int(ent["memory_reel_free_remaining"]),
            "memoryReelFreeTotal": int(ent["memory_reel_free_total"]),
        }
    )
    return data


async def unlock_reel(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    reel_id: int,
) -> dict[str, Any]:
    row = await _get_owned_reel(session, settings, user_id=user_id, reel_id=reel_id)
    ent = await economy.ensure_entitlements_current(session, user_id)
    await record_audit_event(
        database,
        info=info,
        event_type="memory_reel_unlock_requested",
        user_id=user_id,
        metadata={"memoryReelId": reel_id, "placeholder": True},
    )
    return {
        "memoryReelId": row["id"],
        "status": row["status"],
        "billingMode": "placeholder",
        "memoryReelFreeRemaining": int(ent["memory_reel_free_remaining"]),
        "memoryReelFreeTotal": int(ent["memory_reel_free_total"]),
        "placeholder": True,
    }


async def retry_reel(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    settings: Settings,
    *,
    user_id: int,
    reel_id: int,
) -> dict[str, Any]:
    del settings
    row = (
        await session.execute(
            text("SELECT * FROM memory_reels WHERE id=:rid AND user_id=:uid"),
            {"rid": reel_id, "uid": user_id},
        )
    ).mappings().first()
    if not row:
        raise AppError(404, "memory_reel_not_found", "Memory reel not found")
    ent = await economy.ensure_entitlements_current(session, user_id)
    await record_audit_event(
        database,
        info=info,
        event_type="memory_reel_retry_requested",
        user_id=user_id,
        metadata={"memoryReelId": reel_id, "placeholder": True},
    )
    return {
        "memoryReelId": row["id"],
        "status": row["status"],
        "billingMode": "placeholder",
        "memoryReelFreeRemaining": int(ent["memory_reel_free_remaining"]),
        "memoryReelFreeTotal": int(ent["memory_reel_free_total"]),
        "placeholder": True,
    }
