from __future__ import annotations

import json
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow_iso


async def get_character(session: AsyncSession, character_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM characters WHERE id = :id"), {"id": character_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def insert_character(
    session: AsyncSession,
    *,
    owner_id: int | None,
    data: dict[str, Any],
    heat: int = 0,
) -> int:
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO characters ("
            "owner_id, name, gender, age, height, identity, custom_identity, profile, "
            "opening_message, background, tags_json, image_url, visibility, status, "
            "language, heat, favorited_count, created_at, updated_at"
            ") VALUES ("
            ":owner_id, :name, :gender, :age, :height, :identity, :custom_identity, :profile, "
            ":opening_message, :background, :tags_json, :image_url, :visibility, 'active', "
            ":language, :heat, 0, :now, :now)"
        ),
        {
            "owner_id": owner_id,
            "name": data["name"],
            "gender": data["gender"],
            "age": data["age"],
            "height": data["height"],
            "identity": data["identity"],
            "custom_identity": data["customIdentity"],
            "profile": data["profile"],
            "opening_message": data["openingMessage"],
            "background": data["background"],
            "tags_json": json.dumps(data["tags"], ensure_ascii=False),
            "image_url": data["imageUrl"],
            "visibility": data["visibility"],
            "language": data["language"],
            "heat": heat,
            "now": now,
        },
    )
    return int(result.lastrowid or 0)


async def update_character(
    session: AsyncSession, character_id: int, data: dict[str, Any]
) -> None:
    await session.execute(
        text(
            "UPDATE characters SET name=:name, gender=:gender, age=:age, height=:height, "
            "identity=:identity, custom_identity=:custom_identity, profile=:profile, "
            "opening_message=:opening_message, background=:background, tags_json=:tags_json, "
            "image_url=:image_url, visibility=:visibility, language=:language, updated_at=:now "
            "WHERE id=:id"
        ),
        {
            "id": character_id,
            "name": data["name"],
            "gender": data["gender"],
            "age": data["age"],
            "height": data["height"],
            "identity": data["identity"],
            "custom_identity": data["customIdentity"],
            "profile": data["profile"],
            "opening_message": data["openingMessage"],
            "background": data["background"],
            "tags_json": json.dumps(data["tags"], ensure_ascii=False),
            "image_url": data["imageUrl"],
            "visibility": data["visibility"],
            "language": data["language"],
            "now": utcnow_iso(),
        },
    )


async def soft_delete_character(session: AsyncSession, character_id: int) -> None:
    now = utcnow_iso()
    await session.execute(
        text(
            "UPDATE characters SET status='deleted', deleted_at=:now, updated_at=:now WHERE id=:id"
        ),
        {"now": now, "id": character_id},
    )


async def get_favorite_ids(
    session: AsyncSession, user_id: int, character_ids: list[int]
) -> set[int]:
    if not character_ids:
        return set()
    stmt = text(
        "SELECT character_id FROM character_favorites "
        "WHERE user_id = :uid AND character_id IN :ids"
    ).bindparams(bindparam("ids", expanding=True))
    rows = (
        await session.execute(stmt, {"uid": user_id, "ids": character_ids})
    ).scalars().all()
    return {int(x) for x in rows}


async def feed_page(
    session: AsyncSession, *, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM characters WHERE status='active' AND visibility='public' "
                "AND deleted_at IS NULL "
                "ORDER BY heat DESC, id DESC LIMIT :limit OFFSET :offset"
            ),
            {"limit": limit, "offset": offset},
        )
    ).mappings().all()
    total = (
        await session.execute(
            text(
                "SELECT COUNT(*) FROM characters WHERE status='active' AND visibility='public' "
                "AND deleted_at IS NULL"
            )
        )
    ).scalar_one()
    return [dict(r) for r in rows], int(total)


async def search_page(
    session: AsyncSession, *, query: str, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    like = f"%{query.lower()}%"
    where = (
        "status='active' AND visibility='public' AND deleted_at IS NULL AND ("
        "LOWER(name) LIKE :like OR LOWER(identity) LIKE :like OR LOWER(profile) LIKE :like "
        "OR LOWER(tags_json) LIKE :like)"
    )
    rows = (
        await session.execute(
            text(
                f"SELECT * FROM characters WHERE {where} "
                "ORDER BY heat DESC, id DESC LIMIT :limit OFFSET :offset"
            ),
            {"like": like, "limit": limit, "offset": offset},
        )
    ).mappings().all()
    total = (
        await session.execute(
            text(f"SELECT COUNT(*) FROM characters WHERE {where}"), {"like": like}
        )
    ).scalar_one()
    return [dict(r) for r in rows], int(total)


async def create_search_session(
    session: AsyncSession, *, session_id: str, user_id: int, query: str, expires_at: str
) -> None:
    await session.execute(
        text(
            "INSERT INTO search_sessions (id, user_id, query, created_at, expires_at) "
            "VALUES (:id, :user_id, :query, :now, :expires_at)"
        ),
        {
            "id": session_id,
            "user_id": user_id,
            "query": query,
            "now": utcnow_iso(),
            "expires_at": expires_at,
        },
    )


async def get_search_session(
    session: AsyncSession, session_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM search_sessions WHERE id = :id"), {"id": session_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def my_characters_page(
    session: AsyncSession, *, user_id: int, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM characters WHERE owner_id=:uid AND deleted_at IS NULL "
                "ORDER BY updated_at DESC, id DESC LIMIT :limit OFFSET :offset"
            ),
            {"uid": user_id, "limit": limit, "offset": offset},
        )
    ).mappings().all()
    total = (
        await session.execute(
            text(
                "SELECT COUNT(*) FROM characters WHERE owner_id=:uid AND deleted_at IS NULL"
            ),
            {"uid": user_id},
        )
    ).scalar_one()
    return [dict(r) for r in rows], int(total)


async def favorites_page(
    session: AsyncSession, *, user_id: int, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    where = (
        "cf.user_id=:uid AND c.deleted_at IS NULL AND c.status='active' "
        "AND (c.visibility='public' OR c.owner_id=:uid)"
    )
    rows = (
        await session.execute(
            text(
                "SELECT c.*, cf.created_at AS favorited_at FROM character_favorites cf "
                "JOIN characters c ON c.id = cf.character_id "
                f"WHERE {where} ORDER BY cf.created_at DESC, c.id DESC "
                "LIMIT :limit OFFSET :offset"
            ),
            {"uid": user_id, "limit": limit, "offset": offset},
        )
    ).mappings().all()
    total = (
        await session.execute(
            text(
                "SELECT COUNT(*) FROM character_favorites cf "
                "JOIN characters c ON c.id = cf.character_id "
                f"WHERE {where}"
            ),
            {"uid": user_id},
        )
    ).scalar_one()
    return [dict(r) for r in rows], int(total)


async def set_favorite(
    session: AsyncSession, *, user_id: int, character_id: int, favorited: bool
) -> int:
    if favorited:
        result = await session.execute(
            text(
                "INSERT OR IGNORE INTO character_favorites (user_id, character_id, created_at) "
                "VALUES (:uid, :cid, :now)"
            ),
            {"uid": user_id, "cid": character_id, "now": utcnow_iso()},
        )
        if result.rowcount:
            await session.execute(
                text(
                    "UPDATE characters SET favorited_count = favorited_count + 1 WHERE id=:cid"
                ),
                {"cid": character_id},
            )
    else:
        result = await session.execute(
            text(
                "DELETE FROM character_favorites WHERE user_id=:uid AND character_id=:cid"
            ),
            {"uid": user_id, "cid": character_id},
        )
        if result.rowcount:
            await session.execute(
                text(
                    "UPDATE characters SET favorited_count = MAX(0, favorited_count - 1) "
                    "WHERE id=:cid"
                ),
                {"cid": character_id},
            )
    count = (
        await session.execute(
            text("SELECT favorited_count FROM characters WHERE id=:cid"),
            {"cid": character_id},
        )
    ).scalar_one()
    return int(count)


async def get_draft(session: AsyncSession, user_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM character_drafts WHERE user_id=:uid"), {"uid": user_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def save_draft(session: AsyncSession, user_id: int, payload: dict[str, Any]) -> str:
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT INTO character_drafts (user_id, payload_json, updated_at) "
            "VALUES (:uid, :payload, :now) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "payload_json=excluded.payload_json, updated_at=excluded.updated_at"
        ),
        {
            "uid": user_id,
            "payload": json.dumps(payload, ensure_ascii=False),
            "now": now,
        },
    )
    return now


async def clear_draft(session: AsyncSession, user_id: int) -> bool:
    result = await session.execute(
        text("DELETE FROM character_drafts WHERE user_id=:uid"), {"uid": user_id}
    )
    return bool(result.rowcount)


async def insert_report(
    session: AsyncSession,
    *,
    reporter_id: int,
    target_type: str,
    target_id: str,
    reason: str,
    detail: str,
) -> int:
    result = await session.execute(
        text(
            "INSERT INTO content_reports (reporter_id, target_type, target_id, reason, detail, created_at) "
            "VALUES (:reporter, :type, :target, :reason, :detail, :now)"
        ),
        {
            "reporter": reporter_id,
            "type": target_type,
            "target": target_id,
            "reason": reason,
            "detail": detail,
            "now": utcnow_iso(),
        },
    )
    return int(result.lastrowid or 0)
