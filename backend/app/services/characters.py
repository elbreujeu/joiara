from __future__ import annotations

import base64
import json
import re
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import is_past, iso_after, parse_iso
from app.db.database import Database
from app.repositories import characters as chars_repo
from app.repositories.config import get_config_value
from app.services.audit import record_audit_event
from app.services.config_defaults import TAGS
from app.services.images import save_image_upload

BANNED_NAME_CHARS = set("@#￥%&<>/';:~。\"\\")
ALLOWED_GENDERS = {"male", "female", "non_binary"}
ALLOWED_VISIBILITY = {"public", "private"}
CHARACTER_REPORT_REASONS = {"sexual", "violence", "political", "copyright", "minor", "other"}
BLOCKED_SEARCH_TERMS = {"csam", "child porn", "child sexual", "underage sex"}
BANNED_PHRASES = ("csam", "child porn", "child sexual", "underage sex", "minor nude")


def _validation(fields: dict[str, str]) -> AppError:
    return AppError(422, "validation_error", "Invalid request", fields=fields)


def encode_cursor(offset: int) -> str:
    raw = f"o:{offset}".encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii")
        if not raw.startswith("o:"):
            raise ValueError
        value = int(raw[2:])
        if value < 0:
            raise ValueError
        return value
    except Exception:
        raise AppError(400, "invalid_cursor", "Invalid pagination cursor")


def resolve_media_url(settings: Settings, value: str) -> str:
    if not value:
        return ""
    if value.startswith("http://") or value.startswith("https://"):
        return value
    if value.startswith("/"):
        return f"{settings.public_base_url_clean}{value}"
    return f"{settings.public_base_url_clean}/{value}"


def _parse_tags(row: dict[str, Any]) -> list[str]:
    try:
        tags = json.loads(row.get("tags_json") or "[]")
        return [str(t) for t in tags] if isinstance(tags, list) else []
    except (ValueError, TypeError):
        return []


async def _allowed_tags(session: AsyncSession) -> list[str]:
    cfg = await get_config_value(session, "common_config")
    if cfg and isinstance(cfg.get("tags"), list):
        return [str(t) for t in cfg["tags"]]
    return list(TAGS)


def _banned_fields(data: dict[str, Any]) -> set[str]:
    fields: set[str] = set()
    checks = {
        "name": data.get("name", ""),
        "identity": " ".join([data.get("identity", ""), data.get("customIdentity", "")]),
        "profile": data.get("profile", ""),
        "openingMessage": data.get("openingMessage", ""),
        "background": data.get("background", ""),
        "tags": " ".join(data.get("tags", [])),
    }
    for field, value in checks.items():
        low = str(value).lower()
        if any(phrase in low for phrase in BANNED_PHRASES):
            fields.add(field)
    return fields


def validate_character_data(
    raw: dict[str, Any],
    *,
    allowed_tags: list[str],
    require_image: bool = True,
) -> dict[str, Any]:
    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    name = str(raw.get("name", "")).strip()
    if not name:
        errors["name"] = "Name is required"
    elif len(name) > 20:
        errors["name"] = "Name must be 20 characters or fewer"
    elif any(ch in BANNED_NAME_CHARS for ch in name):
        errors["name"] = "Name contains disallowed characters"
    cleaned["name"] = name

    gender = str(raw.get("gender", "")).strip()
    if gender not in ALLOWED_GENDERS:
        errors["gender"] = "Choose a valid gender"
    cleaned["gender"] = gender

    age = str(raw.get("age", "")).strip()
    if not age.isdigit() or len(age) > 5 or not (18 <= int(age) <= 120):
        errors["age"] = "Age must be a number between 18 and 120"
    cleaned["age"] = str(int(age)) if age.isdigit() else age

    height = str(raw.get("height", "")).strip()
    if height and (not height.isdigit() or len(height) > 5 or not (50 <= int(height) <= 260)):
        errors["height"] = "Height must be a number between 50 and 260 cm"
    cleaned["height"] = str(int(height)) if height.isdigit() else height

    identity = str(raw.get("identity", "")).strip()
    if not identity:
        errors["identity"] = "Enter an occupation"
    elif len(identity) < 2:
        errors["identity"] = "Identity must be at least 2 characters"
    elif len(identity) > 50:
        errors["identity"] = "Identity must be 50 characters or fewer"
    cleaned["identity"] = identity

    custom_identity = str(raw.get("customIdentity", "")).strip()
    if len(custom_identity) > 50:
        errors["customIdentity"] = "Custom identity must be 50 characters or fewer"
    cleaned["customIdentity"] = custom_identity

    tags_raw = raw.get("tags", [])
    tags: list[str] = []
    if not isinstance(tags_raw, list):
        errors["tags"] = "Tags must be a list"
        tags_raw = []
    for item in tags_raw:
        tag = str(item).strip()
        if tag:
            tags.append(tag)
    if len(tags) < 1:
        errors["tags"] = "Select at least 1 tag"
    elif len(tags) > 10:
        errors["tags"] = "Select 10 tags or fewer"
    elif len(set(tags)) != len(tags):
        errors["tags"] = "Tags must not contain duplicates"
    elif any(len(tag) > 30 for tag in tags):
        errors["tags"] = "Each tag must be 30 characters or fewer"
    elif allowed_tags and any(tag not in allowed_tags for tag in tags):
        errors["tags"] = "One or more tags are not available"
    cleaned["tags"] = tags

    profile = str(raw.get("profile", "")).strip()
    if not profile:
        errors["profile"] = "Profile is required"
    elif len(profile) > 2000:
        errors["profile"] = "Profile must be 2000 characters or fewer"
    cleaned["profile"] = profile

    opening = str(raw.get("openingMessage", "")).strip()
    if not opening:
        errors["openingMessage"] = "Opening message is required"
    elif len(opening) > 500:
        errors["openingMessage"] = "Opening message must be 500 characters or fewer"
    cleaned["openingMessage"] = opening

    background = str(raw.get("background", "")).strip()
    if len(background) > 3000:
        errors["background"] = "Background must be 3000 characters or fewer"
    cleaned["background"] = background

    visibility = str(raw.get("visibility", "public")).strip()
    if visibility not in ALLOWED_VISIBILITY:
        errors["visibility"] = "Visibility must be public or private"
    cleaned["visibility"] = visibility

    language = str(raw.get("language", "en")).strip() or "en"
    if language != "en":
        errors["language"] = "Unsupported language"
    cleaned["language"] = language

    image_url = str(raw.get("imageUrl", "")).strip()
    if require_image and not image_url:
        errors["imageUrl"] = "Upload an image before publishing"
    elif image_url and not (
        image_url.startswith("https://")
        or image_url.startswith("http://")
        or image_url.startswith("/uploads/")
    ):
        errors["imageUrl"] = "Invalid image URL"
    elif len(image_url) > 500:
        errors["imageUrl"] = "Image URL is too long"
    cleaned["imageUrl"] = image_url

    if errors:
        raise _validation(errors)
    banned = _banned_fields(cleaned)
    if banned:
        raise AppError(
            422,
            "text_rejected",
            "Some content did not pass review. Please revise it and try again.",
            fields={field: "Content did not pass review" for field in sorted(banned)},
        )
    return cleaned


def serialize_feed_item(
    settings: Settings, row: dict[str, Any], *, favorited: bool
) -> dict[str, Any]:
    image = resolve_media_url(settings, row["image_url"])
    tags = _parse_tags(row)
    return {
        "characterId": row["id"],
        "name": row["name"],
        "profile": row["profile"],
        "identity": row["identity"],
        "image": image,
        "avatar": image,
        "cover": image,
        "originalImage": image,
        "tags": tags,
        "heat": int(row["heat"]),
        "favorited": favorited,
        "age": row["age"],
        "gender": row["gender"],
        "customIdentity": row["custom_identity"],
    }


def serialize_list_item(
    settings: Settings, row: dict[str, Any], *, owner: bool
) -> dict[str, Any]:
    image = resolve_media_url(settings, row["image_url"])
    return {
        "characterId": row["id"],
        "originalImage": image,
        "image": image,
        "name": row["name"],
        "actions": ["edit", "delete"] if owner else [],
        "moreActions": [],
        "tags": _parse_tags(row),
        "profile": row["profile"],
        "heat": int(row["heat"]),
        "status": row["status"],
        "visibility": row["visibility"],
        "updatedAt": row["updated_at"],
    }


def serialize_detail(
    settings: Settings, row: dict[str, Any], *, user_id: int, favorited: bool
) -> dict[str, Any]:
    image = resolve_media_url(settings, row["image_url"])
    owner = row["owner_id"] == user_id
    deleted = bool(row["deleted_at"]) or row["status"] == "deleted"
    owner_visible = owner or (row["visibility"] == "public" and not deleted)
    can_start = (
        not deleted
        and row["status"] == "active"
        and (row["visibility"] == "public" or owner)
    )
    if deleted:
        reason = "character_deleted"
    elif not can_start:
        reason = "character_unavailable"
    else:
        reason = ""
    delete_time = None
    if row["deleted_at"]:
        try:
            delete_time = int(parse_iso(row["deleted_at"]).timestamp() * 1000)
        except ValueError:
            delete_time = None
    detail = {
        "characterId": row["id"],
        "name": row["name"],
        "avatar": image,
        "cover": image,
        "originalImage": image,
        "image": image,
        "tags": _parse_tags(row),
        "profile": row["profile"],
        "gender": row["gender"],
        "age": row["age"],
        "height": row["height"],
        "identity": row["identity"],
        "customIdentity": row["custom_identity"],
        "heat": int(row["heat"]),
        "favorited": favorited,
        "favoritedCount": int(row["favorited_count"]),
        "owner": owner,
        "status": row["status"],
        "deleteTime": delete_time,
        "canStartConversation": can_start,
        "unavailableReason": reason,
        "visibility": row["visibility"],
        "language": row["language"],
        "openingMessage": row["opening_message"],
        "background": row["background"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "ownerVisible": owner_visible,
    }
    return detail


def _is_visible_to(row: dict[str, Any], user_id: int) -> bool:
    if row["owner_id"] == user_id:
        return True
    return (
        row["status"] == "active"
        and row["visibility"] == "public"
        and not row["deleted_at"]
    )


async def feed(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    cursor: str | None,
    limit: int = 20,
) -> dict[str, Any]:
    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows, total = await chars_repo.feed_page(session, offset=offset, limit=limit + 1)
    has_more = len(rows) > limit
    rows = rows[:limit]
    fav_ids = await chars_repo.get_favorite_ids(
        session, user_id, [int(r["id"]) for r in rows]
    )
    items = [
        serialize_feed_item(settings, row, favorited=int(row["id"]) in fav_ids)
        for row in rows
    ]
    activity = await get_config_value(session, "home_activity_cards") or []
    return {
        "items": items,
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
        "empty": len(items) == 0,
        "total": total,
        "activityCards": activity if isinstance(activity, list) else [],
    }


async def search(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    q: str | None,
    sid: str | None,
    cursor: str | None,
    limit: int = 20,
) -> dict[str, Any]:
    limit = max(1, min(limit, 50))
    query = (q or "").strip()
    if sid:
        search_session = await chars_repo.get_search_session(session, sid)
        if (
            not search_session
            or int(search_session["user_id"]) != user_id
            or is_past(search_session["expires_at"])
        ):
            raise AppError(400, "invalid_search_session", "Search session expired; start a new search")
        query = search_session["query"]
    else:
        if not query:
            raise _validation({"q": "Search query is required"})
        if len(query) > 100:
            raise _validation({"q": "Search query is too long"})
        low = query.lower()
        if any(term in low for term in BLOCKED_SEARCH_TERMS):
            raise AppError(400, "blocked_query", "This search is not allowed")
        sid = uuid.uuid4().hex
        await chars_repo.create_search_session(
            session,
            session_id=sid,
            user_id=user_id,
            query=query,
            expires_at=iso_after(hours=1),
        )
        await session.commit()

    offset = decode_cursor(cursor)
    rows, total = await chars_repo.search_page(
        session, query=query, offset=offset, limit=limit + 1
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    fav_ids = await chars_repo.get_favorite_ids(
        session, user_id, [int(r["id"]) for r in rows]
    )
    items = [
        serialize_feed_item(settings, row, favorited=int(row["id"]) in fav_ids)
        for row in rows
    ]
    return {
        "items": items,
        "sid": sid,
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
        "empty": len(items) == 0,
        "total": total,
    }


async def detail(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    character_id: int,
) -> dict[str, Any]:
    row = await chars_repo.get_character(session, character_id)
    if not row:
        raise AppError(404, "character_not_found", "Character not found")
    if not _is_visible_to(row, user_id) and not (
        row["owner_id"] == user_id
    ):
        raise AppError(404, "character_not_found", "Character not found")
    if row["owner_id"] != user_id and (row["deleted_at"] or row["status"] == "deleted"):
        raise AppError(404, "character_not_found", "Character not found")
    if row["owner_id"] != user_id and row["visibility"] != "public":
        raise AppError(404, "character_not_found", "Character not found")
    fav_ids = await chars_repo.get_favorite_ids(session, user_id, [character_id])
    return serialize_detail(
        settings, row, user_id=user_id, favorited=character_id in fav_ids
    )


async def create_character(
    session: AsyncSession,
    settings: Settings,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    values: dict[str, Any],
) -> dict[str, Any]:
    allowed_tags = await _allowed_tags(session)
    cleaned = validate_character_data(values, allowed_tags=allowed_tags, require_image=True)
    character_id = await chars_repo.insert_character(
        session, owner_id=user_id, data=cleaned, heat=0
    )
    await chars_repo.clear_draft(session, user_id)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="character_created",
        user_id=user_id,
        metadata={"characterId": character_id, "visibility": cleaned["visibility"]},
    )
    return {
        "characterId": character_id,
        "status": "active",
        "visibility": cleaned["visibility"],
    }


async def update_character(
    session: AsyncSession,
    settings: Settings,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    character_id: int,
    values: dict[str, Any],
    provided: set[str],
) -> dict[str, Any]:
    row = await chars_repo.get_character(session, character_id)
    if not row or row["deleted_at"] or row["status"] == "deleted":
        raise AppError(404, "character_not_found", "Character not found")
    if row["owner_id"] != user_id:
        raise AppError(403, "forbidden", "You can only edit your own characters")

    merged = {
        "name": row["name"],
        "gender": row["gender"],
        "age": row["age"],
        "height": row["height"],
        "identity": row["identity"],
        "customIdentity": row["custom_identity"],
        "tags": _parse_tags(row),
        "profile": row["profile"],
        "openingMessage": row["opening_message"],
        "background": row["background"],
        "visibility": row["visibility"],
        "language": row["language"],
        "imageUrl": row["image_url"],
    }
    for key in provided:
        if key in merged and values.get(key) is not None:
            merged[key] = values[key]
    allowed_tags = await _allowed_tags(session)
    cleaned = validate_character_data(merged, allowed_tags=allowed_tags, require_image=True)
    await chars_repo.update_character(session, character_id, cleaned)
    row_after = await chars_repo.get_character(session, character_id)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="character_updated",
        user_id=user_id,
        metadata={"characterId": character_id, "fields": sorted(provided)},
    )
    return {
        "characterId": character_id,
        "status": row["status"],
        "visibility": cleaned["visibility"],
        "updateTime": row_after["updated_at"] if row_after else "",
    }


async def delete_character(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    character_id: int,
) -> dict[str, bool]:
    row = await chars_repo.get_character(session, character_id)
    if not row or row["deleted_at"] or row["status"] == "deleted":
        raise AppError(404, "character_not_found", "Character not found")
    if row["owner_id"] != user_id:
        raise AppError(403, "forbidden", "You can only delete your own characters")
    await chars_repo.soft_delete_character(session, character_id)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="character_deleted",
        user_id=user_id,
        metadata={"characterId": character_id},
    )
    return {"deleted": True}


async def upload_character_image(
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
        subdir=f"characters/{user_id}",
        data=data,
        content_type=content_type,
        max_dimension=1536,
    )
    await record_audit_event(
        database,
        info=info,
        event_type="character_image_uploaded",
        user_id=user_id,
        metadata={"path": relative, "bytes": len(data)},
    )
    return {"imageUrl": url, "as": "pass"}


async def get_draft(session: AsyncSession, user_id: int) -> dict[str, Any]:
    row = await chars_repo.get_draft(session, user_id)
    if not row:
        return {"hasDraft": False, "draft": None}
    payload = json.loads(row["payload_json"])
    payload["draftId"] = str(user_id)
    payload["updateTime"] = row["updated_at"]
    return {"hasDraft": True, "draft": payload}


async def save_draft(
    session: AsyncSession, user_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    updated_at = await chars_repo.save_draft(session, user_id, payload)
    await session.commit()
    return {"draftId": str(user_id), "updateTime": updated_at}


async def clear_draft(session: AsyncSession, user_id: int) -> dict[str, bool]:
    await chars_repo.clear_draft(session, user_id)
    await session.commit()
    return {"cleared": True}


async def set_favorite(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    character_id: int,
    favorited: bool,
) -> dict[str, Any]:
    row = await chars_repo.get_character(session, character_id)
    if not row or not _is_visible_to(row, user_id):
        raise AppError(404, "character_not_found", "Character not found")
    count = await chars_repo.set_favorite(
        session, user_id=user_id, character_id=character_id, favorited=favorited
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="character_favorited" if favorited else "character_unfavorited",
        user_id=user_id,
        metadata={"characterId": character_id},
    )
    return {"favorited": favorited, "favoritedCount": count}


async def my_characters(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    cursor: str | None,
    limit: int = 20,
) -> dict[str, Any]:
    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows, total = await chars_repo.my_characters_page(
        session, user_id=user_id, offset=offset, limit=limit + 1
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [serialize_list_item(settings, row, owner=True) for row in rows]
    return {
        "items": items,
        "total": total,
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
    }


async def favorite_list(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    cursor: str | None,
    limit: int = 20,
) -> dict[str, Any]:
    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows, total = await chars_repo.favorites_page(
        session, user_id=user_id, offset=offset, limit=limit + 1
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        serialize_list_item(settings, row, owner=row["owner_id"] == user_id)
        for row in rows
    ]
    return {
        "items": items,
        "total": total,
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
    }


async def create_report(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    target_type: str,
    target_id: str,
    reason: str,
    detail: str,
) -> dict[str, bool]:
    target_type = target_type.strip().lower()
    reason = reason.strip().lower()
    detail = detail.strip()
    if target_type not in {"character", "message", "whisper", "user"}:
        raise _validation({"targetType": "Invalid report target"})
    if not str(target_id).strip():
        raise _validation({"targetId": "Target is required"})
    if target_type == "character":
        if reason not in CHARACTER_REPORT_REASONS:
            raise _validation({"reason": "Choose a valid reason"})
        try:
            cid = int(target_id)
        except (TypeError, ValueError):
            raise _validation({"targetId": "Invalid target"})
        row = await chars_repo.get_character(session, cid)
        if not row:
            raise AppError(404, "character_not_found", "Character not found")
    else:
        if not reason:
            raise _validation({"reason": "Reason is required"})
    if len(detail) > 1000:
        raise _validation({"detail": "Details must be 1000 characters or fewer"})
    await chars_repo.insert_report(
        session,
        reporter_id=user_id,
        target_type=target_type,
        target_id=str(target_id),
        reason=reason,
        detail=detail,
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="report_submitted",
        user_id=user_id,
        metadata={"targetType": target_type, "targetId": str(target_id), "reason": reason},
    )
    return {"reported": True}
