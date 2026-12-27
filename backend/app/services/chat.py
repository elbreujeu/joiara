from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import iso_after, utcnow_iso
from app.db.database import Database
from app.repositories import characters as chars_repo
from app.repositories import chat as chat_repo
from app.repositories.config import get_config_value
from app.services import daily as daily_service
from app.services import economy
from app.services.audit import record_audit_event
from app.services.characters import resolve_media_url
from app.services.config_defaults import COMMON_CONFIG_DEFAULTS
from app.services.economy import BillingResult
from app.services.images import save_image_upload
from app.services.llm import LLMCallError, LLMContext, LLMGateway
from app.services.memory_reels import ensure_milestone_reel
from app.services.moderation import check_moderation
from app.services.prompts import (
    build_chat_messages,
    build_inner_thought_messages,
    build_inspiration_messages,
    parse_inspiration_items,
)

STAGE_RANGES = [
    ("Stranger", 1, 2),
    ("Acquaintance", 3, 4),
    ("Close", 5, 6),
    ("Bonded", 7, 8),
    ("Lover", 9, 99),
]
GIFTS = [
    "I didn't expect to enjoy our conversations this much.",
    "You make ordinary moments feel like something worth remembering.",
    "I catch myself thinking about what you'd say next.",
    "Somehow you've become my favorite part of the day.",
]
WHISPERS = [
    "Stay a little longer. I like having you here.",
    "You might be the best thing that's happened to me in this story.",
    "I keep every word you say. I can't help it.",
    "I'd choose this moment with you again and again.",
]


def sse(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


def _validation(fields: dict[str, str]) -> AppError:
    return AppError(422, "validation_error", "Invalid request", fields=fields)


async def _common_config(session: AsyncSession) -> dict[str, Any]:
    cfg = await get_config_value(session, "common_config")
    merged = dict(COMMON_CONFIG_DEFAULTS)
    if cfg:
        merged.update(cfg)
    return merged


async def _chat_modes(session: AsyncSession) -> list[dict[str, Any]]:
    cfg = await _common_config(session)
    modes = cfg.get("chatModes")
    if isinstance(modes, list) and modes:
        return sorted([m for m in modes if isinstance(m, dict) and m.get("key")], key=lambda m: m.get("sort", 0))
    return list(COMMON_CONFIG_DEFAULTS["chatModes"])


async def get_mode_config(session: AsyncSession, key: str) -> dict[str, Any]:
    for mode in await _chat_modes(session):
        if mode.get("key") == key:
            return mode
    raise AppError(400, "invalid_mode", "Unknown chat mode")


def _mode_price(mode_cfg: dict[str, Any]) -> int:
    price = mode_cfg.get("price") or {}
    try:
        return max(0, int(price.get("gems", 0)))
    except (TypeError, ValueError):
        return 0


async def _membership_tier(session: AsyncSession, user_id: int) -> str:
    from sqlalchemy import text

    row = (
        await session.execute(
            text("SELECT tier FROM memberships WHERE user_id=:uid"), {"uid": user_id}
        )
    ).first()
    return str(row[0]) if row and row[0] else "none"


async def _membership_benefit_int(
    session: AsyncSession, settings: Settings, user_id: int, key: str, default: int
) -> int:
    tier = await _membership_tier(session, user_id)
    cfg = await _common_config(session)
    benefits = cfg.get("membershipBenefits") or {}
    if tier in {"plus", "ultra"} and isinstance(benefits.get(tier), dict):
        value = benefits[tier].get(key)
        try:
            return int(str(value))
        except (TypeError, ValueError):
            pass
    return default


def compute_stats(round_count: int, first_user_message_time: str | None) -> dict[str, Any]:
    rc = int(round_count or 0)
    level = 1 + rc // 5
    progress = (rc % 5) / 5.0
    stage = "Lover"
    for name, lo, hi in STAGE_RANGES:
        if lo <= level <= hi:
            stage = name
            break
    return {
        "intimacy": rc,
        "intimacyLevel": level,
        "intimacyStage": stage,
        "intimacyProgress": progress,
        "roundCount": rc,
        "firstUserMessageTime": first_user_message_time,
        "nextLevelIntimacyDelta": 5 - (rc % 5),
    }


def _availability(chat_row: dict[str, Any]) -> tuple[bool, str]:
    if chat_row.get("char_deleted_at") or chat_row.get("char_status") == "deleted":
        return False, "character_deleted"
    if chat_row.get("char_status") != "active":
        return False, "character_unavailable"
    if (
        chat_row.get("char_visibility") != "public"
        and chat_row.get("char_owner_id") != chat_row.get("user_id")
    ):
        return False, "character_unavailable"
    return True, ""


def _character_blob(settings: Settings, chat_row: dict[str, Any]) -> dict[str, Any]:
    image = resolve_media_url(settings, chat_row.get("char_image") or "")
    return {
        "characterId": chat_row["character_id"],
        "name": chat_row["char_name"],
        "avatar": image,
        "cover": image,
        "originalImage": image,
        "image": image,
        "profile": chat_row.get("char_profile") or "",
        "identity": chat_row.get("char_identity") or "",
    }


def serialize_persona(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "personaId": row["id"],
        "name": row["name"],
        "age": row["age"],
        "gender": row["gender"],
        "about": row["about"],
        "avatarUrl": row["avatar_url"],
        "isDefault": bool(row["is_default"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


async def serialize_message(session: AsyncSession, row: dict[str, Any]) -> dict[str, Any]:
    candidates = []
    if int(row.get("candidate_count") or 0) > 0:
        cands = await chat_repo.get_candidates(session, row["id"])
        candidates = [
            {
                "candidateIndex": c["candidate_index"],
                "content": c["content"],
                "createTime": c["created_at"],
                "selected": c["content"] == row["content"],
            }
            for c in cands
        ]
    try:
        payload = json.loads(row.get("payload_json") or "{}")
    except (ValueError, TypeError):
        payload = {}
    role = row["role"]
    status = row["status"]
    unlocked = bool(row.get("inner_thought_unlocked_at"))
    inner_thought = (
        {"content": row["inner_thought"], "unlocked": True}
        if unlocked and row.get("inner_thought")
        else None
    )
    return {
        "messageId": row["id"],
        "role": role,
        "talkerType": role,
        "content": row["content"],
        "status": status,
        "msgType": row["msg_type"],
        "payload": payload,
        "createTime": row["created_at"],
        "updatedAt": row["updated_at"],
        "cursor": str(row["id"]),
        "isOpening": bool(row["is_opening"]),
        "clientRequestId": row.get("client_request_id"),
        "candidateCount": int(row.get("candidate_count") or 0),
        "nextCandidateIndex": int(row.get("candidate_count") or 0),
        "candidates": candidates,
        "canRetry": role == "assistant" and status == "failed",
        "canEdit": role == "user" and status == "complete",
        "canDelete": status != "deleted",
        "canReport": role in {"user", "assistant"} and status != "deleted",
        "canRegenerate": role == "assistant" and status == "complete" and not bool(row["is_opening"]),
        "canContinue": role == "assistant" and status == "complete",
        "innerThought": inner_thought,
        "hasInnerThought": bool(row.get("inner_thought")),
        "innerThoughtUnlocked": unlocked,
    }


async def _selected_persona(
    session: AsyncSession, chat: dict[str, Any]
) -> dict[str, Any] | None:
    persona_id = chat.get("persona_id")
    if not persona_id:
        return None
    persona = await chat_repo.get_persona(session, int(persona_id))
    if not persona or int(persona["user_id"]) != int(chat["user_id"]):
        return None
    return {
        "personaId": persona["id"],
        "name": persona["name"],
        "avatarUrl": persona["avatar_url"],
        "gender": persona["gender"],
        "age": persona["age"],
        "about": persona["about"],
    }


async def _get_owned_chat(
    session: AsyncSession, user_id: int, chat_id: int
) -> dict[str, Any]:
    chat = await chat_repo.get_chat(session, chat_id)
    if not chat or chat.get("deleted_at") or int(chat["user_id"]) != user_id:
        raise AppError(404, "chat_not_found", "Chat not found")
    return chat


async def build_chat_detail(
    session: AsyncSession, settings: Settings, user_id: int, chat_id: int
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    messages, has_more = await chat_repo.list_recent_messages(session, chat_id, limit=50)
    serialized_messages = [await serialize_message(session, m) for m in messages]
    stats_row = await chat_repo.ensure_intimacy(session, chat_id)
    stats = compute_stats(
        int(stats_row.get("round_count") or 0),
        stats_row.get("first_user_message_at"),
    )
    mem_cfg = await chat_repo.get_memory_config(session, chat_id)
    can_send, reason = _availability(chat)
    persona = await _selected_persona(session, chat)
    return {
        "chatId": chat["id"],
        "characterId": chat["character_id"],
        "title": chat["title"],
        "mode": chat["mode"],
        "pinned": bool(chat["pinned"]),
        "createdAt": chat["created_at"],
        "updatedAt": chat["updated_at"],
        "character": _character_blob(settings, chat),
        "messages": serialized_messages,
        "nextCursor": str(messages[0]["id"]) if messages and has_more else "",
        "hasMore": has_more,
        "stats": stats,
        "canSend": can_send,
        "unavailableReason": reason,
        "selectedPersona": persona,
        "memory": {
            "visible": True,
            "enabled": bool(mem_cfg["enabled"]) if mem_cfg else True,
        },
    }


async def start_chat(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    character_id: int,
    create_new: bool,
) -> dict[str, Any]:
    character = await chars_repo.get_character(session, character_id)
    if not character or character.get("deleted_at") or character.get("status") == "deleted":
        raise AppError(404, "character_not_found", "Character not found")
    owner = character.get("owner_id") == user_id
    if character.get("visibility") != "public" and not owner:
        raise AppError(404, "character_not_found", "Character not found")
    if character.get("status") != "active":
        raise AppError(400, "character_unavailable", "This character is not available for chat")

    if not create_new:
        existing = await chat_repo.find_existing_chat(session, user_id, character_id)
        if existing:
            return await build_chat_detail(session, settings, user_id, existing["id"])

    modes = await _chat_modes(session)
    default_mode = "daily" if any(m["key"] == "daily" for m in modes) else modes[0]["key"]
    chat_id = await chat_repo.create_chat(
        session, user_id=user_id, character_id=character_id, mode=default_mode
    )
    await chat_repo.ensure_intimacy(session, chat_id)
    now = utcnow_iso()
    if character.get("opening_message"):
        await chat_repo.insert_message(
            session,
            chat_id=chat_id,
            role="assistant",
            content=character["opening_message"],
            status="complete",
            is_opening=True,
        )
        await chat_repo.update_chat_fields(
            session, chat_id, {"last_message_at": now, "updated_at": now}
        )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="chat_started",
        user_id=user_id,
        metadata={"chatId": chat_id, "characterId": character_id, "mode": default_mode},
    )
    return await build_chat_detail(session, settings, user_id, chat_id)


async def list_chats(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    cursor: str | None,
    limit: int,
) -> dict[str, Any]:
    from app.services.characters import decode_cursor, encode_cursor

    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows, total = await chat_repo.list_chats_page(
        session, user_id=user_id, offset=offset, limit=limit + 1
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = []
    for row in rows:
        can_send, reason = _availability(row)
        last_message = None
        if row.get("last_message_id"):
            last_message = {
                "messageId": row["last_message_id"],
                "role": row["last_role"],
                "talkerType": row["last_role"],
                "content": row["last_content"],
                "createTime": row["last_created_at"],
            }
        items.append(
            {
                "chatId": row["id"],
                "characterId": row["character_id"],
                "title": row["title"],
                "mode": row["mode"],
                "pinned": bool(row["pinned"]),
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
                "character": {
                    "characterId": row["character_id"],
                    "name": row["char_name"],
                    "avatar": resolve_media_url(settings, row.get("char_image") or ""),
                    "cover": resolve_media_url(settings, row.get("char_image") or ""),
                    "originalImage": resolve_media_url(settings, row.get("char_image") or ""),
                    "identity": row.get("char_identity") or "",
                },
                "lastMessage": last_message,
                "intimacyLevel": 1 + int(row.get("round_count") or 0) // 5,
                "roundCount": int(row.get("round_count") or 0),
                "canSend": can_send,
                "unavailableReason": reason,
            }
        )
    return {
        "items": items,
        "total": total,
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
    }


async def patch_chat(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    values: dict[str, Any],
    provided: set[str],
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    updates: dict[str, Any] = {}
    events: list[str] = []
    if "pinned" in provided and values.get("pinned") is not None:
        updates["pinned"] = 1 if values["pinned"] else 0
        events.append("chat_pinned")
    if "mode" in provided and values.get("mode") is not None:
        mode = str(values["mode"]).strip()
        await get_mode_config(session, mode)
        updates["mode"] = mode
        events.append("chat_mode_changed")
    if "title" in provided and values.get("title") is not None:
        title = str(values["title"]).strip()
        if len(title) > 80:
            raise _validation({"title": "Title must be 80 characters or fewer"})
        updates["title"] = title
    if updates:
        await chat_repo.update_chat_fields(session, chat_id, updates)
        await session.commit()
        for event in events:
            await record_audit_event(
                database,
                info=info,
                event_type=event,
                user_id=user_id,
                metadata={
                    "chatId": chat_id,
                    **({"pinned": bool(updates["pinned"])} if "pinned" in updates else {}),
                    **({"mode": updates["mode"]} if "mode" in updates else {}),
                },
            )
    chat_after = await chat_repo.get_chat(session, chat_id)
    assert chat_after is not None
    del chat
    return {
        "chatId": chat_id,
        "pinned": bool(chat_after["pinned"]),
        "mode": chat_after["mode"],
        "title": chat_after["title"],
    }


async def delete_chat(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
) -> dict[str, bool]:
    await _get_owned_chat(session, user_id, chat_id)
    await chat_repo.soft_delete_chat(session, chat_id)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="chat_deleted",
        user_id=user_id,
        metadata={"chatId": chat_id},
    )
    return {"deleted": True}


async def reset_chat(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    character = await chars_repo.get_character(session, int(chat["character_id"]))
    await chat_repo.delete_chat_messages(session, chat_id)
    await chat_repo.reset_intimacy(session, chat_id)
    now = utcnow_iso()
    if character and character.get("opening_message"):
        await chat_repo.insert_message(
            session,
            chat_id=chat_id,
            role="assistant",
            content=character["opening_message"],
            status="complete",
            is_opening=True,
        )
        await chat_repo.update_chat_fields(
            session, chat_id, {"last_message_at": now, "updated_at": now}
        )
    else:
        await chat_repo.update_chat_fields(
            session, chat_id, {"last_message_at": None, "updated_at": now}
        )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="chat_reset",
        user_id=user_id,
        metadata={"chatId": chat_id},
    )
    return await build_chat_detail(session, settings, user_id, chat_id)


async def enter_actions(
    session: AsyncSession, *, user_id: int, chat_id: int
) -> dict[str, Any]:
    await _get_owned_chat(session, user_id, chat_id)
    return {"chatId": chat_id, "actions": []}


async def get_history(
    session: AsyncSession,
    *,
    user_id: int,
    chat_id: int,
    cursor: str | None,
    limit: int,
    direction: str | None,
    anchor_message_id: int | None,
) -> dict[str, Any]:
    await _get_owned_chat(session, user_id, chat_id)
    limit = max(1, min(limit, 50))
    direction = (direction or "older").lower()
    if direction in {"older", "newer"}:
        anchor: int | None = None
        if cursor:
            try:
                anchor = int(cursor)
            except ValueError:
                raise AppError(400, "invalid_cursor", "Invalid pagination cursor")
        if direction == "newer":
            if anchor is None:
                raise _validation({"cursor": "Cursor is required"})
            rows, has_more = await chat_repo.history_newer(
                session, chat_id, after_id=anchor, limit=limit
            )
            next_cursor = str(rows[-1]["id"]) if rows and has_more else ""
        else:
            rows, has_more = await chat_repo.history_older(
                session, chat_id, before_id=anchor, limit=limit
            )
            next_cursor = str(rows[0]["id"]) if rows and has_more else ""
        return {
            "messages": [await serialize_message(session, r) for r in rows],
            "nextCursor": next_cursor,
            "hasMore": has_more,
        }
    if direction == "around":
        if cursor:
            raise _validation({"cursor": "Cursor must not be sent with direction=around"})
        if not anchor_message_id or anchor_message_id <= 0:
            raise _validation(
                {"anchorMessageId": "A positive anchorMessageId is required for direction=around"}
            )
        anchor_msg = await chat_repo.get_message(session, anchor_message_id)
        if not anchor_msg or int(anchor_msg["chat_id"]) != chat_id:
            raise AppError(404, "message_not_found", "Message not found")
        rows, has_more = await chat_repo.history_around(
            session, chat_id, anchor_id=anchor_message_id, limit=limit
        )
        return {
            "messages": [await serialize_message(session, r) for r in rows],
            "nextCursor": "",
            "hasMore": has_more,
        }
    raise _validation({"direction": "Direction must be older, newer or around"})


async def search_messages(
    session: AsyncSession,
    *,
    user_id: int,
    chat_id: int,
    keyword: str | None,
    cursor: str | None,
    limit: int,
) -> dict[str, Any]:
    from app.services.characters import decode_cursor, encode_cursor

    await _get_owned_chat(session, user_id, chat_id)
    q = (keyword or "").strip()
    if not q:
        raise _validation({"keyword": "Keyword is required"})
    if len(q) > 100:
        raise _validation({"keyword": "Keyword is too long"})
    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows = await chat_repo.search_messages_db(
        session, chat_id, q, limit=limit + 1, offset=offset
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "messages": [
            {
                "messageId": r["id"],
                "createTime": r["created_at"],
                "talkerType": r["role"],
                "content": r["content"],
            }
            for r in rows
        ],
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
    }


async def _get_owned_message(
    session: AsyncSession, user_id: int, message_id: int
) -> tuple[dict[str, Any], dict[str, Any]]:
    message = await chat_repo.get_message(session, message_id)
    if not message or message["status"] == "deleted":
        raise AppError(404, "message_not_found", "Message not found")
    chat = await _get_owned_chat(session, user_id, int(message["chat_id"]))
    return message, chat


async def edit_message(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    message_id: int,
    content: str,
) -> dict[str, Any]:
    message, _chat = await _get_owned_message(session, user_id, message_id)
    if message["role"] != "user":
        raise AppError(400, "cannot_edit_message", "Only user messages can be edited")
    clean = content.strip()
    if not clean:
        raise _validation({"content": "Message cannot be empty"})
    if len(clean) > 4000:
        raise _validation({"content": "Message must be 4000 characters or fewer"})
    check_moderation(clean, field="content")
    await chat_repo.update_message_fields(session, message_id, {"content": clean})
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="message_edited",
        user_id=user_id,
        metadata={"messageId": message_id, "chatId": message["chat_id"]},
    )
    updated = await chat_repo.get_message(session, message_id)
    assert updated is not None
    return await serialize_message(session, updated)


async def delete_message(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    message_id: int,
) -> dict[str, bool]:
    message, _chat = await _get_owned_message(session, user_id, message_id)
    await chat_repo.update_message_fields(session, message_id, {"status": "deleted"})
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="message_deleted",
        user_id=user_id,
        metadata={"messageId": message_id, "chatId": message["chat_id"]},
    )
    return {"deleted": True}


# ---------------------------------------------------------------------------
# LLM streaming preparation
# ---------------------------------------------------------------------------
@dataclass
class PreparedMessageStream:
    kind: str  # completion|continue|retry|regenerate
    chat: dict[str, Any]
    assistant_message_id: int
    client_request_id: str | None
    messages: list[dict[str, str]]
    chat_request_id: int | None = None
    existing_content: str = ""
    candidate_index: int | None = None
    charge_key: str | None = None
    charged_gems: int = 0
    billing: BillingResult | None = None
    duplicate: bool = False
    duplicate_request: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


async def _prompt_inputs(
    session: AsyncSession, chat: dict[str, Any], user_id: int
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None, bool, str, int]:
    character = await chars_repo.get_character(session, int(chat["character_id"]))
    if not character:
        raise AppError(404, "character_not_found", "Character not found")
    mode_cfg = await get_mode_config(session, chat["mode"])
    persona = None
    if chat.get("persona_id"):
        persona = await chat_repo.get_persona(session, int(chat["persona_id"]))
        if persona and int(persona["user_id"]) != user_id:
            persona = None
    mem_cfg = await chat_repo.get_memory_config(session, int(chat["id"]))
    memory_enabled = bool(mem_cfg["enabled"]) if mem_cfg else True
    max_tokens_ctx = int(mem_cfg["max_tokens"]) if mem_cfg else 2000
    custom_row = await chat_repo.get_custom_memory(session, int(chat["id"]))
    custom_memory = custom_row["content"] if custom_row and memory_enabled else ""
    return character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens_ctx


def _is_duplicate_request_prepared(
    chat: dict[str, Any], req: dict[str, Any]
) -> PreparedMessageStream:
    return PreparedMessageStream(
        kind=req["kind"],
        chat=chat,
        assistant_message_id=int(req["target_message_id"] or 0),
        client_request_id=req["client_request_id"],
        messages=[],
        duplicate=True,
        duplicate_request=req,
    )


async def prepare_completion(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    content: str,
    client_request_id: str,
    inspiration_id: str | None = None,
) -> PreparedMessageStream:
    chat = await _get_owned_chat(session, user_id, chat_id)
    can_send, reason = _availability(chat)
    if not can_send:
        raise AppError(400, "character_unavailable", "This character is no longer available for chat", data={"reason": reason})
    clean = content.strip()
    if not clean:
        raise _validation({"content": "Message cannot be empty"})
    if len(clean) > 4000:
        raise _validation({"content": "Message must be 4000 characters or fewer"})
    check_moderation(clean, field="content")

    existing_req = await chat_repo.get_chat_request(session, chat_id, client_request_id)
    if existing_req:
        return _is_duplicate_request_prepared(chat, existing_req)

    inspiration_row = None
    if inspiration_id:
        inspiration_row = await chat_repo.get_inspiration(session, inspiration_id)
        if (
            not inspiration_row
            or int(inspiration_row["chat_id"]) != chat_id
            or int(inspiration_row["user_id"]) != user_id
        ):
            raise AppError(400, "invalid_inspiration", "Inspiration is not valid for this chat")

    mode_cfg = await get_mode_config(session, chat["mode"])
    cost = _mode_price(mode_cfg)
    now = utcnow_iso()

    user_message_id = await chat_repo.insert_message(
        session,
        chat_id=chat_id,
        role="user",
        content=clean,
        status="complete",
        client_request_id=client_request_id,
    )
    assistant_id = await chat_repo.insert_message(
        session,
        chat_id=chat_id,
        role="assistant",
        content="",
        status="streaming",
        client_request_id=client_request_id,
        parent_message_id=user_message_id,
    )
    charge_key = f"chat:{chat_id}:{client_request_id}:charge"
    await economy.charge_gems(
        session,
        user_id=user_id,
        amount=cost,
        reason="chat_message",
        idempotency_key=charge_key,
        ref_type="chat",
        ref_id=str(chat_id),
    )
    request_row_id = await chat_repo.insert_chat_request(
        session,
        chat_id=chat_id,
        user_id=user_id,
        client_request_id=client_request_id,
        kind="completion",
        request_message_id=user_message_id,
        target_message_id=assistant_id,
    )
    if inspiration_row:
        await chat_repo.mark_inspiration_consumed(session, inspiration_id)
    await chat_repo.update_chat_fields(
        session, chat_id, {"last_message_at": now, "updated_at": now}
    )
    await session.commit()

    character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens = (
        await _prompt_inputs(session, chat, user_id)
    )
    history = await chat_repo.list_context_messages(
        session, chat_id, max_id_exclusive=assistant_id
    )
    messages = build_chat_messages(
        character,
        mode_cfg,
        history,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        max_tokens=max_tokens,
    )
    return PreparedMessageStream(
        kind="completion",
        chat=chat,
        assistant_message_id=assistant_id,
        client_request_id=client_request_id,
        messages=messages,
        chat_request_id=request_row_id,
        charge_key=charge_key,
        charged_gems=cost,
    )


async def prepare_continue(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    client_request_id: str,
    selected_message_id: int | None,
) -> PreparedMessageStream:
    chat = await _get_owned_chat(session, user_id, chat_id)
    can_send, reason = _availability(chat)
    if not can_send:
        raise AppError(400, "character_unavailable", "This character is no longer available for chat", data={"reason": reason})

    existing_req = await chat_repo.get_chat_request(session, chat_id, client_request_id)
    if existing_req:
        return _is_duplicate_request_prepared(chat, existing_req)

    target_id: int | None = None
    if selected_message_id:
        msg = await chat_repo.get_message(session, selected_message_id)
        if msg and int(msg["chat_id"]) == chat_id and msg["role"] == "assistant" and msg["status"] != "deleted":
            target_id = int(msg["id"])
    if target_id is None:
        messages_all = await chat_repo.list_context_messages(session, chat_id)
        for msg in reversed(messages_all):
            if msg["role"] == "assistant" and msg["status"] == "complete":
                target_id = int(msg["id"])
                break
    if target_id is None:
        raise AppError(404, "message_not_found", "No assistant message to continue")
    target = await chat_repo.get_message(session, target_id)
    if not target or target["status"] != "complete":
        raise AppError(400, "cannot_continue", "This message cannot be continued")

    mode_cfg = await get_mode_config(session, chat["mode"])
    cost = _mode_price(mode_cfg)
    charge_key = f"chat:{chat_id}:{client_request_id}:charge"
    now = utcnow_iso()
    await economy.charge_gems(
        session,
        user_id=user_id,
        amount=cost,
        reason="chat_continue",
        idempotency_key=charge_key,
        ref_type="chat",
        ref_id=str(chat_id),
    )
    request_row_id = await chat_repo.insert_chat_request(
        session,
        chat_id=chat_id,
        user_id=user_id,
        client_request_id=client_request_id,
        kind="continue",
        request_message_id=None,
        target_message_id=target_id,
    )
    await chat_repo.update_chat_fields(
        session, chat_id, {"last_message_at": now, "updated_at": now}
    )
    await session.commit()

    character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens = (
        await _prompt_inputs(session, chat, user_id)
    )
    history = await chat_repo.list_context_messages(
        session, chat_id, max_id_exclusive=target_id + 1
    )
    existing_content = target["content"]
    llm_messages = build_chat_messages(
        character,
        mode_cfg,
        history,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        max_tokens=max_tokens,
        append_user_instruction=(
            "[Continue the assistant's previous message seamlessly from where it stopped. "
            "Output only the continuation, without repeating the existing text.]"
        ),
    )
    return PreparedMessageStream(
        kind="continue",
        chat=chat,
        assistant_message_id=target_id,
        client_request_id=client_request_id,
        messages=llm_messages,
        chat_request_id=request_row_id,
        existing_content=existing_content,
        charge_key=charge_key,
        charged_gems=cost,
    )


async def prepare_retry(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    client_request_id: str,
) -> PreparedMessageStream:
    chat = await _get_owned_chat(session, user_id, chat_id)
    can_send, reason = _availability(chat)
    if not can_send:
        raise AppError(400, "character_unavailable", "This character is no longer available for chat", data={"reason": reason})

    existing_req = await chat_repo.get_chat_request(session, chat_id, client_request_id)
    if existing_req:
        return _is_duplicate_request_prepared(chat, existing_req)

    failed = await chat_repo.latest_failed_assistant_message(session, chat_id)
    if not failed:
        raise AppError(404, "no_failed_message", "There is no failed message to retry")
    assistant_id = int(failed["id"])

    mode_cfg = await get_mode_config(session, chat["mode"])
    cost = _mode_price(mode_cfg)
    charge_key = f"chat:{chat_id}:{client_request_id}:charge"
    now = utcnow_iso()
    await economy.charge_gems(
        session,
        user_id=user_id,
        amount=cost,
        reason="chat_retry",
        idempotency_key=charge_key,
        ref_type="chat",
        ref_id=str(chat_id),
    )
    request_row_id = await chat_repo.insert_chat_request(
        session,
        chat_id=chat_id,
        user_id=user_id,
        client_request_id=client_request_id,
        kind="retry",
        request_message_id=failed.get("parent_message_id"),
        target_message_id=assistant_id,
    )
    await chat_repo.update_message_fields(
        session, assistant_id, {"content": "", "status": "streaming"}
    )
    await chat_repo.update_chat_fields(
        session, chat_id, {"last_message_at": now, "updated_at": now}
    )
    await session.commit()

    character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens = (
        await _prompt_inputs(session, chat, user_id)
    )
    history = await chat_repo.list_context_messages(
        session, chat_id, max_id_exclusive=assistant_id
    )
    messages = build_chat_messages(
        character,
        mode_cfg,
        history,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        max_tokens=max_tokens,
    )
    return PreparedMessageStream(
        kind="retry",
        chat=chat,
        assistant_message_id=assistant_id,
        client_request_id=client_request_id,
        messages=messages,
        chat_request_id=request_row_id,
        charge_key=charge_key,
        charged_gems=cost,
    )


async def prepare_regenerate(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    message_id: int,
    candidate_index: int | None,
) -> PreparedMessageStream:
    message, chat = await _get_owned_message(session, user_id, message_id)
    if message["role"] != "assistant":
        raise AppError(400, "cannot_regenerate", "Only assistant messages can be regenerated")
    if message["status"] != "complete" or message["is_opening"]:
        raise AppError(400, "cannot_regenerate", "This message cannot be regenerated")
    can_send, reason = _availability(chat)
    if not can_send:
        raise AppError(400, "character_unavailable", "This character is no longer available for chat", data={"reason": reason})

    next_index = int(message.get("candidate_count") or 0)
    idx = next_index if candidate_index is None else int(candidate_index)
    if idx < 0:
        raise _validation({"candidateIndex": "Invalid candidate index"})
    if await chat_repo.candidate_exists(session, message_id, idx):
        raise AppError(409, "candidate_exists", "This candidate already exists")

    mode_cfg = await get_mode_config(session, chat["mode"])
    cost = _mode_price(mode_cfg)
    charge_key = f"regenerate:{message_id}:{idx}:{uuid.uuid4().hex}"
    billing = await economy.consume_entitlement_or_charge(
        session,
        user_id=user_id,
        entitlement_kind="regenerate",
        cost_gems=cost,
        reason="chat_regenerate",
        idempotency_key=charge_key,
        ref_type="message",
        ref_id=str(message_id),
    )
    await session.commit()

    character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens = (
        await _prompt_inputs(session, chat, user_id)
    )
    history = await chat_repo.list_context_messages(
        session, chat["id"], max_id_exclusive=message_id
    )
    llm_messages = build_chat_messages(
        character,
        mode_cfg,
        history,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        max_tokens=max_tokens,
        extra_instruction=(
            "Write a fresh alternative reply to the user's last message. "
            "It should feel like a different take on the same moment, not a repeat of a previous reply."
        ),
    )
    return PreparedMessageStream(
        kind="regenerate",
        chat=chat,
        assistant_message_id=message_id,
        client_request_id=None,
        messages=llm_messages,
        candidate_index=idx,
        billing=billing,
        charge_key=charge_key,
    )


async def _llm_delta_events(
    gateway: LLMGateway,
    context: LLMContext,
    messages: list[dict[str, str]],
    *,
    max_tokens: int = 2048,
    temperature: float = 0.8,
) -> Any:
    """Yields ("delta", (index, piece)) frames then ("result", LLMCallResult)."""
    queue: asyncio.Queue[str] = asyncio.Queue()

    async def on_delta(piece: str) -> None:
        await queue.put(piece)

    task = asyncio.create_task(
        gateway.stream_chat(
            context,
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            on_delta=on_delta,
        )
    )
    pending_get: asyncio.Task[str] | None = None
    index = 0
    try:
        while True:
            if task.done() and queue.empty():
                break
            pending_get = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait(
                {pending_get, task}, return_when=asyncio.FIRST_COMPLETED
            )
            if pending_get in done:
                piece = pending_get.result()
                pending_get = None
                yield ("delta", (index, piece))
                index += 1
            else:
                pending_get.cancel()
                pending_get = None
            if task.done() and queue.empty():
                break
        result = await task
        yield ("result", result)
    except asyncio.CancelledError:
        if pending_get is not None:
            pending_get.cancel()
        if not task.done():
            task.cancel()
        try:
            await task
        except BaseException:
            pass
        raise
    finally:
        if pending_get is not None and not pending_get.done():
            pending_get.cancel()


async def _refund_prepared_failure(
    session: AsyncSession, prepared: PreparedMessageStream, user_id: int, *, no_output: bool
) -> None:
    if prepared.kind == "regenerate" and prepared.billing is not None:
        await economy.refund_billing(session, user_id, prepared.billing)
    elif prepared.charged_gems > 0 and prepared.charge_key and no_output:
        await economy.refund_gems(
            session,
            user_id=user_id,
            amount=prepared.charged_gems,
            reason="refund",
            idempotency_key=f"{prepared.charge_key}:refund",
            ref_type="chat",
            ref_id=str(prepared.chat["id"]),
        )


async def _handle_stream_failure(
    database: Database,
    prepared: PreparedMessageStream,
    user_id: int,
    *,
    partial: str,
    error_code: str,
    error_message: str,
) -> None:
    async with database.session_factory() as session:
        now = utcnow_iso()
        if prepared.kind in {"completion", "retry"}:
            await chat_repo.update_message_fields(
                session,
                prepared.assistant_message_id,
                {"content": partial, "status": "failed"},
            )
            await chat_repo.update_chat_fields(
                session, int(prepared.chat["id"]), {"updated_at": now}
            )
        if prepared.chat_request_id:
            await chat_repo.update_chat_request(
                session,
                prepared.chat_request_id,
                status="failed",
                error_code=error_code,
                error_message=error_message,
            )
        no_output = (not partial.strip()) or prepared.kind == "continue"
        await _refund_prepared_failure(session, prepared, user_id, no_output=no_output)
        await session.commit()


async def _finalize_stream_success(
    database: Database,
    prepared: PreparedMessageStream,
    user_id: int,
    content: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, int], dict[str, Any] | None]:
    async with database.session_factory() as session:
        now = utcnow_iso()
        final_content = (
            prepared.existing_content + content
            if prepared.kind == "continue"
            else content
        )
        msg = await chat_repo.get_message(session, prepared.assistant_message_id)
        if not msg:
            raise AppError(404, "message_not_found", "Message not found")
        candidate_result = None
        update_fields: dict[str, Any] = {
            "content": final_content,
            "status": "complete",
        }
        if prepared.kind == "regenerate" and prepared.candidate_index is not None:
            idx = prepared.candidate_index
            if not await chat_repo.candidate_exists(
                session, prepared.assistant_message_id, idx
            ):
                await chat_repo.insert_candidate(
                    session,
                    message_id=prepared.assistant_message_id,
                    candidate_index=idx,
                    content=final_content,
                )
            update_fields["candidate_count"] = max(
                int(msg.get("candidate_count") or 0), idx + 1
            )
            candidate_result = {
                "candidateIndex": idx,
                "content": final_content,
                "createTime": now,
                "selected": True,
            }
        await chat_repo.update_message_fields(
            session, prepared.assistant_message_id, update_fields
        )
        chat_id = int(prepared.chat["id"])
        await chat_repo.update_chat_fields(
            session, chat_id, {"last_message_at": now, "updated_at": now}
        )
        if prepared.kind in {"completion", "retry"}:
            before_intimacy = await chat_repo.ensure_intimacy(session, chat_id)
            old_level = chat_repo.level_for_rounds(int(before_intimacy.get("round_count") or 0))
            intimacy = await chat_repo.increment_round(session, chat_id, now)
            new_level = chat_repo.level_for_rounds(int(intimacy.get("round_count") or 0))
            await daily_service.bump_task_progress(session, user_id, "round", 1)
            if new_level > old_level:
                await daily_service.bump_task_progress(session, user_id, "level_up", new_level - old_level)
            new_rounds = int(intimacy.get("round_count") or 0)
            if new_rounds > 0 and new_rounds % 5 == 0:
                await ensure_milestone_reel(session, prepared.chat, new_rounds)
        else:
            intimacy = await chat_repo.ensure_intimacy(session, chat_id)
        if prepared.chat_request_id:
            await chat_repo.update_chat_request(
                session, prepared.chat_request_id, status="complete"
            )
        await session.commit()

        updated = await chat_repo.get_message(session, prepared.assistant_message_id)
        assert updated is not None
        serialized = await serialize_message(session, updated)
        stats = compute_stats(
            int(intimacy.get("round_count") or 0),
            intimacy.get("first_user_message_at"),
        )
        wallet = await economy.get_wallet(session, user_id)
        return serialized, stats, wallet, candidate_result


async def message_sse_stream(
    database: Database,
    settings: Settings,
    prepared: PreparedMessageStream,
    info: RequestInfo,
    *,
    user_id: int,
    session_id: int | None,
) -> Any:
    """Async generator yielding SSE frames for completion/continue/retry/regenerate."""
    if prepared.duplicate:
        req = prepared.duplicate_request or {}
        async with database.session_factory() as session:
            msg = await chat_repo.get_message(session, prepared.assistant_message_id)
            if req.get("status") == "complete" and msg and msg["status"] == "complete":
                serialized = await serialize_message(session, msg)
                intimacy = await chat_repo.ensure_intimacy(
                    session, int(prepared.chat["id"])
                )
                stats = compute_stats(
                    int(intimacy.get("round_count") or 0),
                    intimacy.get("first_user_message_at"),
                )
                wallet = await economy.get_wallet(session, user_id)
                yield sse(
                    "start",
                    {
                        "type": "start",
                        "duplicate": True,
                        "clientRequestId": prepared.client_request_id,
                        "sendMessageId": prepared.assistant_message_id,
                        "message": serialized,
                    },
                )
                yield sse(
                    "done",
                    {
                        "type": "done",
                        "duplicate": True,
                        "clientRequestId": prepared.client_request_id,
                        "sendMessageId": prepared.assistant_message_id,
                        "message": serialized,
                        "stats": stats,
                        "wallet": wallet,
                        "gems": wallet["gems"],
                        "actions": [],
                        "clientTrackActions": [],
                        "intimacyLevelUpActions": [],
                        "appendedMessages": [],
                    },
                )
            else:
                yield sse(
                    "error",
                    {
                        "type": "error",
                        "duplicate": True,
                        "clientRequestId": prepared.client_request_id,
                        "sendMessageId": prepared.assistant_message_id,
                        "code": req.get("error_code") or "generation_failed",
                        "message": req.get("error_message") or "Generation failed",
                        "canRetry": True,
                        "messageInfo": {
                            "messageId": prepared.assistant_message_id,
                            "canRetry": True,
                        },
                    },
                )
        return

    async with database.session_factory() as session:
        placeholder = await chat_repo.get_message(session, prepared.assistant_message_id)
        serialized_placeholder = (
            await serialize_message(session, placeholder) if placeholder else None
        )
    yield sse(
        "start",
        {
            "type": "start",
            "duplicate": False,
            "clientRequestId": prepared.client_request_id,
            "sendMessageId": prepared.assistant_message_id,
            "message": serialized_placeholder,
        },
    )

    gateway = LLMGateway(settings, database)
    context = LLMContext(
        user_id=user_id,
        kind=prepared.kind,
        info=info,
        session_id=session_id,
        chat_id=int(prepared.chat["id"]),
        message_id=prepared.assistant_message_id,
        client_request_id=prepared.client_request_id,
    )
    partial_parts: list[str] = []
    result = None
    try:
        async for kind, payload in _llm_delta_events(
            gateway, context, prepared.messages
        ):
            if kind == "delta":
                index, piece = payload
                partial_parts.append(piece)
                yield sse("delta", {"type": "delta", "index": index, "content": piece})
            elif kind == "result":
                result = payload
        if result is None or not result.content.strip():
            raise LLMCallError("empty_response", "The model returned an empty reply")
        serialized, stats, wallet, candidate = await _finalize_stream_success(
            database, prepared, user_id, result.content
        )
        done_payload: dict[str, Any] = {
            "type": "done",
            "duplicate": False,
            "clientRequestId": prepared.client_request_id,
            "sendMessageId": prepared.assistant_message_id,
            "message": serialized,
            "stats": stats,
            "wallet": wallet,
            "gems": wallet["gems"],
            "actions": [],
            "clientTrackActions": [],
            "intimacyLevelUpActions": [],
            "appendedMessages": [],
        }
        if candidate is not None:
            done_payload["candidate"] = candidate
        yield sse("done", done_payload)
    except asyncio.CancelledError:
        await asyncio.shield(
            _handle_stream_failure(
                database,
                prepared,
                user_id,
                partial="".join(partial_parts),
                error_code="cancelled",
                error_message="Generation cancelled",
            )
        )
        raise
    except Exception as exc:
        code = "generation_failed"
        message = "The reply could not be generated. Please try again."
        if isinstance(exc, LLMCallError):
            code = exc.code
            message = exc.message
        await _handle_stream_failure(
            database,
            prepared,
            user_id,
            partial="".join(partial_parts),
            error_code=code,
            error_message=message,
        )
        yield sse(
            "error",
            {
                "type": "error",
                "duplicate": False,
                "clientRequestId": prepared.client_request_id,
                "sendMessageId": prepared.assistant_message_id,
                "code": code,
                "message": message,
                "canRetry": prepared.kind != "regenerate",
                "messageInfo": {
                    "messageId": prepared.assistant_message_id,
                    "canRetry": prepared.kind != "regenerate",
                },
            },
        )


# ---------------------------------------------------------------------------
# Inner thought
# ---------------------------------------------------------------------------
@dataclass
class PreparedInnerThought:
    message_id: int
    chat: dict[str, Any]
    messages: list[dict[str, str]]
    billing: BillingResult | None = None
    existing_thought: str | None = None


async def prepare_inner_thought(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    *,
    user_id: int,
    message_id: int,
) -> PreparedInnerThought:
    message, chat = await _get_owned_message(session, user_id, message_id)
    if message["role"] != "assistant" or message["status"] != "complete":
        raise AppError(400, "cannot_unlock_inner_thought", "Inner thought is not available for this message")
    if message.get("inner_thought") and message.get("inner_thought_unlocked_at"):
        return PreparedInnerThought(
            message_id=message_id,
            chat=chat,
            messages=[],
            existing_thought=message["inner_thought"],
        )

    cfg = await _common_config(session)
    try:
        cost = max(0, int(cfg.get("innerThoughtCostGems") or 2))
    except (TypeError, ValueError):
        cost = 2
    charge_key = f"inner_thought:{message_id}:{uuid.uuid4().hex}"
    billing = await economy.consume_entitlement_or_charge(
        session,
        user_id=user_id,
        entitlement_kind="inner_thought",
        cost_gems=cost,
        reason="inner_thought",
        idempotency_key=charge_key,
        ref_type="message",
        ref_id=str(message_id),
    )
    await session.commit()

    character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens = (
        await _prompt_inputs(session, chat, user_id)
    )
    history = await chat_repo.list_context_messages(
        session, int(chat["id"]), max_id_exclusive=message_id + 1
    )
    llm_messages = build_inner_thought_messages(
        character,
        mode_cfg,
        history,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        max_tokens=max_tokens,
    )
    return PreparedInnerThought(
        message_id=message_id,
        chat=chat,
        messages=llm_messages,
        billing=billing,
    )


async def _entitlement_fields(
    session: AsyncSession, user_id: int
) -> dict[str, int]:
    ent = await economy.ensure_entitlements_current(session, user_id)
    return {
        "inspirationFreeRemaining": int(ent["inspiration_free_remaining"]),
        "inspirationFreeTotal": int(ent["inspiration_free_total"]),
        "innerThoughtFreeRemaining": int(ent["inner_thought_free_remaining"]),
        "innerThoughtFreeTotal": int(ent["inner_thought_free_total"]),
        "memoryReelFreeRemaining": int(ent["memory_reel_free_remaining"]),
        "memoryReelFreeTotal": int(ent["memory_reel_free_total"]),
        "regenerateFreeRemaining": int(ent["regenerate_free_remaining"]),
        "regenerateFreeTotal": int(ent["regenerate_free_total"]),
    }


async def inner_thought_sse_stream(
    database: Database,
    settings: Settings,
    prepared: PreparedInnerThought,
    info: RequestInfo,
    *,
    user_id: int,
    session_id: int | None,
) -> Any:
    if prepared.existing_thought:
        async with database.session_factory() as session:
            msg = await chat_repo.get_message(session, prepared.message_id)
            assert msg is not None
            serialized = await serialize_message(session, msg)
            intimacy = await chat_repo.ensure_intimacy(session, int(prepared.chat["id"]))
            stats = compute_stats(
                int(intimacy.get("round_count") or 0),
                intimacy.get("first_user_message_at"),
            )
            ent_fields = await _entitlement_fields(session, user_id)
        yield sse("start", {"type": "start", "messageId": prepared.message_id, "existing": True})
        yield sse("delta", {"type": "delta", "index": 0, "content": prepared.existing_thought})
        yield sse(
            "done",
            {
                "type": "done",
                "messageId": prepared.message_id,
                "message": serialized,
                "innerThought": {"content": prepared.existing_thought, "unlocked": True},
                "stats": stats,
                **ent_fields,
                "duplicate": True,
            },
        )
        return

    yield sse("start", {"type": "start", "messageId": prepared.message_id, "existing": False})
    gateway = LLMGateway(settings, database)
    context = LLMContext(
        user_id=user_id,
        kind="inner_thought",
        info=info,
        session_id=session_id,
        chat_id=int(prepared.chat["id"]),
        message_id=prepared.message_id,
    )
    partial_parts: list[str] = []
    result = None
    try:
        async for kind, payload in _llm_delta_events(
            gateway, context, prepared.messages, max_tokens=512, temperature=0.7
        ):
            if kind == "delta":
                index, piece = payload
                partial_parts.append(piece)
                yield sse("delta", {"type": "delta", "index": index, "content": piece})
            elif kind == "result":
                result = payload
        content = (result.content if result else "").strip()
        if not content:
            raise LLMCallError("empty_response", "The model returned an empty inner thought")
        async with database.session_factory() as session:
            now = utcnow_iso()
            await chat_repo.update_message_fields(
                session,
                prepared.message_id,
                {"inner_thought": content, "inner_thought_unlocked_at": now},
            )
            await session.commit()
            msg = await chat_repo.get_message(session, prepared.message_id)
            assert msg is not None
            serialized = await serialize_message(session, msg)
            intimacy = await chat_repo.ensure_intimacy(session, int(prepared.chat["id"]))
            stats = compute_stats(
                int(intimacy.get("round_count") or 0),
                intimacy.get("first_user_message_at"),
            )
            ent_fields = await _entitlement_fields(session, user_id)
        yield sse(
            "done",
            {
                "type": "done",
                "messageId": prepared.message_id,
                "message": serialized,
                "innerThought": {"content": content, "unlocked": True},
                "stats": stats,
                **ent_fields,
                "duplicate": False,
            },
        )
    except asyncio.CancelledError:
        if prepared.billing is not None:
            async def _refund() -> None:
                async with database.session_factory() as session:
                    await economy.refund_billing(session, user_id, prepared.billing)
                    await session.commit()

            await asyncio.shield(_refund())
        raise
    except Exception as exc:
        code = exc.code if isinstance(exc, LLMCallError) else "inner_thought_failed"
        message = (
            exc.message
            if isinstance(exc, LLMCallError)
            else "Inner thought could not be unlocked. Please try again."
        )
        if prepared.billing is not None:
            async with database.session_factory() as session:
                await economy.refund_billing(session, user_id, prepared.billing)
                await session.commit()
        yield sse(
            "error",
            {
                "type": "error",
                "messageId": prepared.message_id,
                "code": code,
                "message": message,
            },
        )


# ---------------------------------------------------------------------------
# Inspiration
# ---------------------------------------------------------------------------
async def generate_inspiration(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    session_id: int | None,
    chat_id: int,
    client_request_id: str | None,
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)

    if client_request_id:
        existing = await chat_repo.get_inspiration_batch_by_request(
            session, chat_id, client_request_id
        )
        if existing:
            items = await chat_repo.get_inspiration_items(session, existing["id"])
            ent = await _entitlement_fields(session, user_id)
            return {
                "items": [
                    {"inspirationId": item["id"], "content": item["content"]}
                    for item in items
                ],
                "batchId": existing["id"],
                "inspirationFreeRemaining": ent["inspirationFreeRemaining"],
                "inspirationFreeTotal": ent["inspirationFreeTotal"],
                "duplicate": True,
            }

    cfg = await _common_config(session)
    try:
        cost = max(0, int(cfg.get("inspirationGenerateCostGems") or 4))
    except (TypeError, ValueError):
        cost = 4
    charge_key = f"inspiration:{chat_id}:{client_request_id or uuid.uuid4().hex}:charge"
    billing = await economy.consume_entitlement_or_charge(
        session,
        user_id=user_id,
        entitlement_kind="inspiration",
        cost_gems=cost,
        reason="inspiration",
        idempotency_key=charge_key,
        ref_type="chat",
        ref_id=str(chat_id),
    )
    await session.commit()

    character, mode_cfg, persona, memory_enabled, custom_memory, max_tokens = (
        await _prompt_inputs(session, chat, user_id)
    )
    history = await chat_repo.list_context_messages(session, chat_id)
    history = history[-40:]
    messages = build_inspiration_messages(
        character,
        mode_cfg,
        history,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        max_tokens=max_tokens,
    )
    gateway = LLMGateway(settings, database)
    context = LLMContext(
        user_id=user_id,
        kind="inspiration",
        info=info,
        session_id=session_id,
        chat_id=chat_id,
        client_request_id=client_request_id,
    )
    try:
        result = await gateway.stream_chat(
            context, messages, max_tokens=600, temperature=0.9
        )
        suggestions = parse_inspiration_items(result.content)
    except Exception:
        async with database.session_factory() as refund_session:
            await economy.refund_billing(refund_session, user_id, billing)
            await refund_session.commit()
        raise AppError(
            502,
            "inspiration_failed",
            "Could not generate inspiration. Please try again.",
        )

    batch_id = uuid.uuid4().hex
    items_with_ids = [(uuid.uuid4().hex, text) for text in suggestions]
    await chat_repo.insert_inspiration_batch(
        session,
        batch_id=batch_id,
        chat_id=chat_id,
        user_id=user_id,
        client_request_id=client_request_id,
        items=items_with_ids,
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="inspiration_generated",
        user_id=user_id,
        metadata={"chatId": chat_id, "billingMode": billing.billing_mode},
    )
    ent = await _entitlement_fields(session, user_id)
    return {
        "items": [
            {"inspirationId": item_id, "content": content}
            for item_id, content in items_with_ids
        ],
        "batchId": batch_id,
        "inspirationFreeRemaining": ent["inspirationFreeRemaining"],
        "inspirationFreeTotal": ent["inspirationFreeTotal"],
        "billingMode": billing.billing_mode,
        "duplicate": False,
    }


# ---------------------------------------------------------------------------
# Personas
# ---------------------------------------------------------------------------
async def _persona_create_limit(
    session: AsyncSession, settings: Settings, user_id: int
) -> int:
    return await _membership_benefit_int(
        session, settings, user_id, "chatPersonaLimit", 3
    )


def _validate_persona(values: dict[str, Any]) -> dict[str, Any]:
    errors: dict[str, str] = {}
    name = str(values.get("name", "")).strip()
    if not name:
        errors["name"] = "Name is required"
    elif len(name) > 30:
        errors["name"] = "Name must be 30 characters or fewer"
    age = str(values.get("age", "")).strip()
    if age and (not age.isdigit() or len(age) > 3 or int(age) > 120):
        errors["age"] = "Age must be a valid number"
    gender = str(values.get("gender", "")).strip()
    if gender not in {"male", "female", "non_binary"}:
        errors["gender"] = "Choose a valid gender"
    about = str(values.get("about", "")).strip()
    if len(about) > 500:
        errors["about"] = "About must be 500 characters or fewer"
    avatar = str(values.get("avatarUrl", "")).strip()
    if avatar and not (
        avatar.startswith("https://")
        or avatar.startswith("http://")
        or avatar.startswith("/uploads/")
    ):
        errors["avatarUrl"] = "Invalid avatar URL"
    if len(avatar) > 500:
        errors["avatarUrl"] = "Avatar URL is too long"
    if errors:
        raise _validation(errors)
    check_moderation(name, field="name")
    check_moderation(about, field="about")
    return {
        "name": name,
        "age": age,
        "gender": gender,
        "about": about,
        "avatar_url": avatar,
        "is_default": bool(values.get("isDefault", False)),
    }


async def list_personas(
    session: AsyncSession, settings: Settings, *, user_id: int
) -> dict[str, Any]:
    rows = await chat_repo.list_personas(session, user_id)
    return {
        "personas": [serialize_persona(r) for r in rows],
        "createLimit": await _persona_create_limit(session, settings, user_id),
    }


async def create_persona(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    values: dict[str, Any],
) -> dict[str, Any]:
    cleaned = _validate_persona(values)
    limit = await _persona_create_limit(session, settings, user_id)
    count = await chat_repo.count_personas(session, user_id)
    if count >= limit:
        raise AppError(
            403,
            "benefit_limit_reached",
            f"You can create up to {limit} personas on your current plan.",
        )
    if cleaned["is_default"]:
        await chat_repo.clear_default_personas(session, user_id)
    persona_id = await chat_repo.insert_persona(
        session,
        user_id=user_id,
        name=cleaned["name"],
        age=cleaned["age"],
        gender=cleaned["gender"],
        about=cleaned["about"],
        avatar_url=cleaned["avatar_url"],
        is_default=cleaned["is_default"],
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="persona_created",
        user_id=user_id,
        metadata={"personaId": persona_id},
    )
    row = await chat_repo.get_persona(session, persona_id)
    assert row is not None
    return serialize_persona(row)


async def update_persona(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    persona_id: int,
    values: dict[str, Any],
) -> dict[str, Any]:
    row = await chat_repo.get_persona(session, persona_id)
    if not row or int(row["user_id"]) != user_id:
        raise AppError(404, "persona_not_found", "Persona not found")
    cleaned = _validate_persona(values)
    if cleaned["is_default"]:
        await chat_repo.clear_default_personas(session, user_id)
    await chat_repo.update_persona(
        session,
        persona_id,
        name=cleaned["name"],
        age=cleaned["age"],
        gender=cleaned["gender"],
        about=cleaned["about"],
        avatar_url=cleaned["avatar_url"],
        is_default=cleaned["is_default"],
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="persona_updated",
        user_id=user_id,
        metadata={"personaId": persona_id},
    )
    updated = await chat_repo.get_persona(session, persona_id)
    assert updated is not None
    return serialize_persona(updated)


async def delete_persona(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    persona_id: int,
) -> dict[str, bool]:
    row = await chat_repo.get_persona(session, persona_id)
    if not row or int(row["user_id"]) != user_id:
        raise AppError(404, "persona_not_found", "Persona not found")
    await chat_repo.delete_persona(session, persona_id)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="persona_deleted",
        user_id=user_id,
        metadata={"personaId": persona_id},
    )
    return {"deleted": True}


async def upload_persona_image(
    session: AsyncSession,
    settings: Settings,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    data: bytes,
    content_type: str | None,
) -> dict[str, str]:
    relative, url = await save_image_upload(
        settings,
        subdir=f"personas/{user_id}",
        data=data,
        content_type=content_type,
        max_dimension=512,
    )
    await record_audit_event(
        database,
        info=info,
        event_type="persona_image_uploaded",
        user_id=user_id,
        metadata={"path": relative},
    )
    return {"imageUrl": url, "as": "pass"}


async def select_persona(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    persona_id: int | None,
) -> dict[str, Any]:
    await _get_owned_chat(session, user_id, chat_id)
    if persona_id is not None:
        row = await chat_repo.get_persona(session, persona_id)
        if not row or int(row["user_id"]) != user_id:
            raise AppError(404, "persona_not_found", "Persona not found")
    await chat_repo.update_chat_fields(session, chat_id, {"persona_id": persona_id})
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="persona_selected",
        user_id=user_id,
        metadata={"chatId": chat_id, "personaId": persona_id},
    )
    return {"chatId": chat_id, "selectedPersonaId": persona_id}


# ---------------------------------------------------------------------------
# Memory config & custom memory
# ---------------------------------------------------------------------------
def _estimate_usage_tokens(messages: list[dict[str, Any]]) -> int:
    chars = sum(len(str(m.get("content") or "")) for m in messages)
    return max(0, (chars + 3) // 4)


async def _memory_detail(
    session: AsyncSession, chat_id: int, chat: dict[str, Any]
) -> dict[str, Any]:
    cfg = await chat_repo.get_memory_config(session, chat_id)
    enabled = bool(cfg["enabled"]) if cfg else True
    max_tokens = int(cfg["max_tokens"]) if cfg else 2000
    policy = {}
    if cfg:
        try:
            policy = json.loads(cfg.get("global_policy_json") or "{}")
        except (ValueError, TypeError):
            policy = {}
    mode_cfg = await get_mode_config(session, chat["mode"])
    base = _mode_price(mode_cfg)
    rate = int(mode_cfg.get("memoryFeeRate") or 0)
    memory_fee = round(base * rate / 100)
    history = await chat_repo.list_context_messages(session, chat_id)
    usage_tokens = _estimate_usage_tokens(history)
    return {
        "enabled": enabled,
        "maxTokens": max_tokens,
        "usageTokens": usage_tokens,
        "chatMode": {
            "key": mode_cfg["key"],
            "title": mode_cfg.get("title", ""),
            "price": mode_cfg.get("price", {}),
        },
        "globalPolicy": {
            "applyAll": bool(policy.get("applyAll", False)) if isinstance(policy, dict) else False
        },
        "limits": {"min": 200, "max": 8000, "step": 100},
        "price": {"base": base, "memory": memory_fee, "total": base + memory_fee},
    }


async def get_memory_detail(
    session: AsyncSession, *, user_id: int, chat_id: int
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    return await _memory_detail(session, chat_id, chat)


async def preview_memory(
    session: AsyncSession, *, user_id: int, chat_id: int, max_tokens: int
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    if max_tokens < 200 or max_tokens > 8000:
        raise _validation({"maxTokens": "maxTokens must be between 200 and 8000"})
    mode_cfg = await get_mode_config(session, chat["mode"])
    base = _mode_price(mode_cfg)
    rate = int(mode_cfg.get("memoryFeeRate") or 0)
    memory_fee = round(base * rate / 100)
    return {
        "maxTokens": max_tokens,
        "price": {"base": base, "memory": memory_fee, "total": base + memory_fee},
    }


async def save_memory_config(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    enabled: bool,
    max_tokens: int,
    global_policy: dict[str, Any] | None,
    apply_all: bool,
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    if max_tokens < 200 or max_tokens > 8000:
        raise _validation({"maxTokens": "maxTokens must be between 200 and 8000"})
    policy = dict(global_policy or {})
    policy["applyAll"] = bool(apply_all)
    await chat_repo.upsert_memory_config(
        session,
        chat_id=chat_id,
        enabled=enabled,
        max_tokens=max_tokens,
        global_policy=policy,
    )
    if apply_all:
        await chat_repo.apply_memory_to_all_chats(
            session, user_id, enabled=enabled, max_tokens=max_tokens
        )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="memory_config_updated",
        user_id=user_id,
        metadata={"chatId": chat_id, "enabled": enabled, "maxTokens": max_tokens, "applyAll": apply_all},
    )
    return await _memory_detail(session, chat_id, chat)


async def _custom_memory_limit(
    session: AsyncSession, settings: Settings, user_id: int
) -> int:
    return await _membership_benefit_int(
        session, settings, user_id, "customMemoryLimit", 500
    )


async def get_custom_memory_detail(
    session: AsyncSession, settings: Settings, *, user_id: int, chat_id: int
) -> dict[str, Any]:
    await _get_owned_chat(session, user_id, chat_id)
    row = await chat_repo.get_custom_memory(session, chat_id)
    limit = await _custom_memory_limit(session, settings, user_id)
    return {"content": row["content"] if row else "", "effectiveLimit": limit}


async def save_custom_memory(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    content: str,
) -> dict[str, Any]:
    await _get_owned_chat(session, user_id, chat_id)
    limit = await _custom_memory_limit(session, settings, user_id)
    clean = content.strip()
    if len(clean) > limit:
        raise _validation(
            {"content": f"Custom Memory can contain at most {limit} characters"}
        )
    check_moderation(clean, field="content")
    await chat_repo.upsert_custom_memory(
        session, chat_id=chat_id, user_id=user_id, content=clean
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="custom_memory_updated",
        user_id=user_id,
        metadata={"chatId": chat_id, "length": len(clean)},
    )
    return {"content": clean, "effectiveLimit": limit}


# ---------------------------------------------------------------------------
# Intimacy
# ---------------------------------------------------------------------------
def _stage_for_level(level: int) -> str:
    for name, lo, hi in STAGE_RANGES:
        if lo <= level <= hi:
            return name
    return "Lover"


async def get_intimacy_detail(
    session: AsyncSession, *, user_id: int, chat_id: int
) -> dict[str, Any]:
    chat = await _get_owned_chat(session, user_id, chat_id)
    row = await chat_repo.ensure_intimacy(session, int(chat["id"]))
    round_count = int(row.get("round_count") or 0)
    stats = compute_stats(round_count, row.get("first_user_message_at"))
    current_level = stats["intimacyLevel"]
    gifts = {}
    from sqlalchemy import text as sql_text

    gift_rows = (
        await session.execute(
            sql_text("SELECT * FROM intimacy_gifts WHERE chat_id=:cid"),
            {"cid": chat_id},
        )
    ).mappings().all()
    for g in gift_rows:
        gifts[int(g["completed_level"])] = dict(g)
    levels = []
    max_level = max(10, current_level + 1)
    for lvl in range(1, max_level + 1):
        complete_intimacy = lvl * 5
        completed = round_count >= complete_intimacy
        has_gift = lvl % 2 == 0
        gift = gifts.get(lvl)
        levels.append(
            {
                "level": lvl,
                "stage": _stage_for_level(lvl),
                "completed": completed,
                "completeIntimacy": complete_intimacy,
                "basicRewardGems": 10,
                "hasGift": has_gift,
                "giftOpened": gift is not None,
                "giftType": gift["gift_type"] if gift else ("whisper" if has_gift else ""),
                "gemsAmount": int(gift["gems_amount"]) if gift else 0,
                "whisper": gift["whisper"] if gift else "",
            }
        )
    stages = [
        {
            "stage": name,
            "startLevel": lo,
            "endLevel": hi,
            "current": lo <= current_level <= hi,
            "completed": current_level > hi,
        }
        for name, lo, hi in STAGE_RANGES
    ]
    return {
        "chatId": chat_id,
        "intimacy": round_count,
        "currentLevel": current_level,
        "currentStage": stats["intimacyStage"],
        "intimacyProgress": stats["intimacyProgress"],
        "nextLevelIntimacyDelta": stats["nextLevelIntimacyDelta"],
        "roundCount": round_count,
        "firstUserMessageTime": row.get("first_user_message_at"),
        "stages": stages,
        "levels": levels,
    }


async def open_intimacy_gift(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    chat_id: int,
    completed_level: int,
) -> dict[str, Any]:
    await _get_owned_chat(session, user_id, chat_id)
    if completed_level <= 0:
        raise _validation({"completedLevel": "Invalid level"})
    existing = await chat_repo.get_gift(session, chat_id, completed_level)
    if existing:
        return {
            "chatId": chat_id,
            "completedLevel": completed_level,
            "giftType": existing["gift_type"],
            "gemsAmount": int(existing["gems_amount"]),
            "whisper": existing["whisper"],
        }
    intimacy = await chat_repo.ensure_intimacy(session, chat_id)
    round_count = int(intimacy.get("round_count") or 0)
    if round_count < completed_level * 5:
        raise AppError(400, "gift_not_available", "This gift is not unlocked yet")
    gems_amount = 10
    whisper = WHISPERS[(completed_level - 1) % len(WHISPERS)]
    gift = await chat_repo.insert_gift(
        session,
        chat_id=chat_id,
        completed_level=completed_level,
        gift_type="whisper",
        gems_amount=gems_amount,
        whisper=whisper,
    )
    await economy.refund_gems(
        session,
        user_id=user_id,
        amount=gems_amount,
        reason="intimacy_gift",
        idempotency_key=f"intimacy_gift:{chat_id}:{completed_level}",
        ref_type="chat",
        ref_id=str(chat_id),
    )
    await daily_service.bump_task_progress(session, user_id, "gift_open", 1)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="intimacy_gift_opened",
        user_id=user_id,
        metadata={"chatId": chat_id, "completedLevel": completed_level},
    )
    return {
        "chatId": chat_id,
        "completedLevel": completed_level,
        "giftType": gift["gift_type"],
        "gemsAmount": int(gift["gems_amount"]),
        "whisper": gift["whisper"],
    }
