from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow_iso

CHAT_UPDATABLE = {"title", "mode", "pinned", "persona_id", "last_message_at", "deleted_at"}
MESSAGE_UPDATABLE = {
    "content",
    "status",
    "msg_type",
    "payload_json",
    "inner_thought",
    "inner_thought_unlocked_at",
    "candidate_count",
    "parent_message_id",
    "client_request_id",
}


async def get_chat(session: AsyncSession, chat_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT c.*, ch.name AS char_name, ch.image_url AS char_image, "
                "ch.identity AS char_identity, ch.profile AS char_profile, "
                "ch.gender AS char_gender, ch.age AS char_age, ch.status AS char_status, "
                "ch.deleted_at AS char_deleted_at, ch.visibility AS char_visibility, "
                "ch.owner_id AS char_owner_id, ch.opening_message AS char_opening "
                "FROM chats c JOIN characters ch ON ch.id = c.character_id "
                "WHERE c.id = :id"
            ),
            {"id": chat_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def find_existing_chat(
    session: AsyncSession, user_id: int, character_id: int
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM chats WHERE user_id=:uid AND character_id=:cid "
                "AND deleted_at IS NULL ORDER BY id DESC LIMIT 1"
            ),
            {"uid": user_id, "cid": character_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def create_chat(
    session: AsyncSession,
    *,
    user_id: int,
    character_id: int,
    mode: str,
) -> int:
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO chats (user_id, character_id, mode, pinned, created_at, updated_at) "
            "VALUES (:uid, :cid, :mode, 0, :now, :now)"
        ),
        {"uid": user_id, "cid": character_id, "mode": mode, "now": now},
    )
    return int(result.lastrowid or 0)


async def update_chat_fields(
    session: AsyncSession, chat_id: int, fields: dict[str, Any]
) -> None:
    cleaned = {k: v for k, v in fields.items() if k in CHAT_UPDATABLE}
    if not cleaned:
        return
    cleaned["updated_at"] = utcnow_iso()
    assignments = ", ".join(f"{k}=:{k}" for k in cleaned)
    cleaned["id"] = chat_id
    await session.execute(
        text(f"UPDATE chats SET {assignments} WHERE id=:id"), cleaned
    )


async def soft_delete_chat(session: AsyncSession, chat_id: int) -> None:
    now = utcnow_iso()
    await session.execute(
        text("UPDATE chats SET deleted_at=:now, updated_at=:now WHERE id=:id"),
        {"now": now, "id": chat_id},
    )


async def list_chats_page(
    session: AsyncSession, *, user_id: int, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    rows = (
        await session.execute(
            text(
                "SELECT c.*, ch.name AS char_name, ch.image_url AS char_image, "
                "ch.identity AS char_identity, ch.status AS char_status, "
                "ch.deleted_at AS char_deleted_at, ch.visibility AS char_visibility, "
                "ch.owner_id AS char_owner_id, "
                "(SELECT m.id FROM messages m WHERE m.chat_id=c.id AND m.status!='deleted' "
                " ORDER BY m.id DESC LIMIT 1) AS last_message_id, "
                "(SELECT m.role FROM messages m WHERE m.chat_id=c.id AND m.status!='deleted' "
                " ORDER BY m.id DESC LIMIT 1) AS last_role, "
                "(SELECT m.content FROM messages m WHERE m.chat_id=c.id AND m.status!='deleted' "
                " ORDER BY m.id DESC LIMIT 1) AS last_content, "
                "(SELECT m.created_at FROM messages m WHERE m.chat_id=c.id AND m.status!='deleted' "
                " ORDER BY m.id DESC LIMIT 1) AS last_created_at, "
                "COALESCE(i.round_count, 0) AS round_count, i.first_user_message_at "
                "FROM chats c JOIN characters ch ON ch.id=c.character_id "
                "LEFT JOIN chat_intimacy i ON i.chat_id=c.id "
                "WHERE c.user_id=:uid AND c.deleted_at IS NULL "
                "ORDER BY c.pinned DESC, COALESCE(c.last_message_at, c.updated_at) DESC, c.id DESC "
                "LIMIT :limit OFFSET :offset"
            ),
            {"uid": user_id, "limit": limit, "offset": offset},
        )
    ).mappings().all()
    total = (
        await session.execute(
            text("SELECT COUNT(*) FROM chats WHERE user_id=:uid AND deleted_at IS NULL"),
            {"uid": user_id},
        )
    ).scalar_one()
    return [dict(r) for r in rows], int(total)


async def delete_chat_messages(session: AsyncSession, chat_id: int) -> None:
    await session.execute(text("DELETE FROM messages WHERE chat_id=:cid"), {"cid": chat_id})
    await session.execute(
        text("DELETE FROM chat_requests WHERE chat_id=:cid"), {"cid": chat_id}
    )
    await session.execute(
        text("DELETE FROM chat_inspiration_batches WHERE chat_id=:cid"), {"cid": chat_id}
    )


async def reset_intimacy(session: AsyncSession, chat_id: int) -> None:
    await session.execute(
        text(
            "UPDATE chat_intimacy SET level=0, exp=0, round_count=0, "
            "first_user_message_at=NULL, updated_at=:now WHERE chat_id=:cid"
        ),
        {"now": utcnow_iso(), "cid": chat_id},
    )
    await session.execute(text("DELETE FROM intimacy_gifts WHERE chat_id=:cid"), {"cid": chat_id})


# --- Messages ----------------------------------------------------------
async def insert_message(
    session: AsyncSession,
    *,
    chat_id: int,
    role: str,
    content: str,
    status: str = "complete",
    is_opening: bool = False,
    msg_type: str = "text",
    payload: dict | None = None,
    client_request_id: str | None = None,
    parent_message_id: int | None = None,
) -> int:
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO messages ("
            "chat_id, role, content, status, is_opening, msg_type, payload_json, "
            "client_request_id, parent_message_id, candidate_count, created_at, updated_at"
            ") VALUES ("
            ":chat_id, :role, :content, :status, :is_opening, :msg_type, :payload_json, "
            ":client_request_id, :parent_message_id, 0, :now, :now)"
        ),
        {
            "chat_id": chat_id,
            "role": role,
            "content": content,
            "status": status,
            "is_opening": 1 if is_opening else 0,
            "msg_type": msg_type,
            "payload_json": json.dumps(payload or {}),
            "client_request_id": client_request_id,
            "parent_message_id": parent_message_id,
            "now": now,
        },
    )
    return int(result.lastrowid or 0)


async def get_message(session: AsyncSession, message_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM messages WHERE id=:id"), {"id": message_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def update_message_fields(
    session: AsyncSession, message_id: int, fields: dict[str, Any]
) -> None:
    cleaned = {k: v for k, v in fields.items() if k in MESSAGE_UPDATABLE}
    if not cleaned:
        return
    cleaned["updated_at"] = utcnow_iso()
    assignments = ", ".join(f"{k}=:{k}" for k in cleaned)
    cleaned["id"] = message_id
    await session.execute(
        text(f"UPDATE messages SET {assignments} WHERE id=:id"), cleaned
    )


async def get_existing_request_user_message(
    session: AsyncSession, chat_id: int, client_request_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND role='user' "
                "AND client_request_id=:req LIMIT 1"
            ),
            {"cid": chat_id, "req": client_request_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def list_recent_messages(
    session: AsyncSession,
    chat_id: int,
    *,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], bool]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status!='deleted' "
                "ORDER BY id DESC LIMIT :limit"
            ),
            {"cid": chat_id, "limit": limit + 1},
        )
    ).mappings().all()
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return [dict(r) for r in rows], has_more


async def list_context_messages(
    session: AsyncSession,
    chat_id: int,
    *,
    max_id_exclusive: int | None = None,
    include_failed: bool = False,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"cid": chat_id}
    clause = "AND id < :max_id" if max_id_exclusive is not None else ""
    if max_id_exclusive is not None:
        params["max_id"] = max_id_exclusive
    statuses = "'complete'" if not include_failed else "'complete','failed'"
    rows = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status IN (" + statuses + ") "
                f"AND is_opening IN (0,1) {clause} ORDER BY id ASC"
            ),
            params,
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def history_older(
    session: AsyncSession, chat_id: int, *, before_id: int | None, limit: int
) -> tuple[list[dict[str, Any]], bool]:
    params: dict[str, Any] = {"cid": chat_id, "limit": limit + 1}
    clause = ""
    if before_id is not None:
        clause = "AND id < :before"
        params["before"] = before_id
    rows = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status!='deleted' "
                f"{clause} ORDER BY id DESC LIMIT :limit"
            ),
            params,
        )
    ).mappings().all()
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return [dict(r) for r in rows], has_more


async def history_newer(
    session: AsyncSession, chat_id: int, *, after_id: int, limit: int
) -> tuple[list[dict[str, Any]], bool]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status!='deleted' "
                "AND id > :after ORDER BY id ASC LIMIT :limit"
            ),
            {"cid": chat_id, "after": after_id, "limit": limit + 1},
        )
    ).mappings().all()
    has_more = len(rows) > limit
    return [dict(r) for r in rows[:limit]], has_more


async def history_around(
    session: AsyncSession, chat_id: int, *, anchor_id: int, limit: int
) -> tuple[list[dict[str, Any]], bool]:
    half = max(1, limit // 2)
    before = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status!='deleted' "
                "AND id <= :anchor ORDER BY id DESC LIMIT :lim"
            ),
            {"cid": chat_id, "anchor": anchor_id, "lim": half + 1},
        )
    ).mappings().all()
    after = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status!='deleted' "
                "AND id > :anchor ORDER BY id ASC LIMIT :lim"
            ),
            {"cid": chat_id, "anchor": anchor_id, "lim": half + 1},
        )
    ).mappings().all()
    has_more = len(before) > half or len(after) > half
    combined = list(reversed(before[:half])) + list(after[:half])
    return [dict(r) for r in combined], has_more


async def search_messages_db(
    session: AsyncSession,
    chat_id: int,
    keyword: str,
    *,
    limit: int,
    offset: int = 0,
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND status!='deleted' "
                "AND LOWER(content) LIKE :kw ORDER BY id DESC LIMIT :limit OFFSET :offset"
            ),
            {
                "cid": chat_id,
                "kw": f"%{keyword.lower()}%",
                "limit": limit,
                "offset": offset,
            },
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def latest_failed_assistant_message(
    session: AsyncSession, chat_id: int
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM messages WHERE chat_id=:cid AND role='assistant' "
                "AND status='failed' AND is_opening=0 ORDER BY id DESC LIMIT 1"
            ),
            {"cid": chat_id},
        )
    ).mappings().first()
    return dict(row) if row else None


# --- Candidates --------------------------------------------------------
async def get_candidates(session: AsyncSession, message_id: int) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM message_candidates WHERE message_id=:mid "
                "ORDER BY candidate_index ASC"
            ),
            {"mid": message_id},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def candidate_exists(session: AsyncSession, message_id: int, index: int) -> bool:
    row = (
        await session.execute(
            text(
                "SELECT id FROM message_candidates WHERE message_id=:mid AND candidate_index=:idx"
            ),
            {"mid": message_id, "idx": index},
        )
    ).first()
    return row is not None


async def insert_candidate(
    session: AsyncSession, *, message_id: int, candidate_index: int, content: str
) -> None:
    await session.execute(
        text(
            "INSERT INTO message_candidates (message_id, candidate_index, content, created_at) "
            "VALUES (:mid, :idx, :content, :now)"
        ),
        {"mid": message_id, "idx": candidate_index, "content": content, "now": utcnow_iso()},
    )


# --- Chat requests (idempotency) --------------------------------------
async def get_chat_request(
    session: AsyncSession, chat_id: int, client_request_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM chat_requests WHERE chat_id=:cid AND client_request_id=:req"
            ),
            {"cid": chat_id, "req": client_request_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def insert_chat_request(
    session: AsyncSession,
    *,
    chat_id: int,
    user_id: int,
    client_request_id: str,
    kind: str,
    request_message_id: int | None,
    target_message_id: int | None,
) -> int:
    result = await session.execute(
        text(
            "INSERT INTO chat_requests ("
            "chat_id, user_id, client_request_id, kind, request_message_id, "
            "target_message_id, status, created_at"
            ") VALUES (:cid, :uid, :req, :kind, :rmid, :tmid, 'pending', :now)"
        ),
        {
            "cid": chat_id,
            "uid": user_id,
            "req": client_request_id,
            "kind": kind,
            "rmid": request_message_id,
            "tmid": target_message_id,
            "now": utcnow_iso(),
        },
    )
    return int(result.lastrowid or 0)


async def update_chat_request(
    session: AsyncSession,
    request_id: int,
    *,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
    target_message_id: int | None = None,
) -> None:
    fields = {
        "status": status,
        "error_code": error_code,
        "error_message": error_message,
        "completed_at": utcnow_iso(),
    }
    if target_message_id is not None:
        fields["target_message_id"] = target_message_id
    assignments = ", ".join(f"{k}=:{k}" for k in fields)
    fields["id"] = request_id
    await session.execute(
        text(f"UPDATE chat_requests SET {assignments} WHERE id=:id"), fields
    )


# --- Personas ----------------------------------------------------------
async def list_personas(session: AsyncSession, user_id: int) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM chat_personas WHERE user_id=:uid "
                "ORDER BY is_default DESC, id ASC"
            ),
            {"uid": user_id},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def get_persona(session: AsyncSession, persona_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM chat_personas WHERE id=:id"), {"id": persona_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def count_personas(session: AsyncSession, user_id: int) -> int:
    return int(
        (
            await session.execute(
                text("SELECT COUNT(*) FROM chat_personas WHERE user_id=:uid"),
                {"uid": user_id},
            )
        ).scalar_one()
    )


async def clear_default_personas(session: AsyncSession, user_id: int) -> None:
    await session.execute(
        text("UPDATE chat_personas SET is_default=0 WHERE user_id=:uid"), {"uid": user_id}
    )


async def insert_persona(
    session: AsyncSession,
    *,
    user_id: int,
    name: str,
    age: str,
    gender: str,
    about: str,
    avatar_url: str,
    is_default: bool,
) -> int:
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO chat_personas ("
            "user_id, name, age, gender, about, avatar_url, is_default, created_at, updated_at"
            ") VALUES (:uid, :name, :age, :gender, :about, :avatar, :is_default, :now, :now)"
        ),
        {
            "uid": user_id,
            "name": name,
            "age": age,
            "gender": gender,
            "about": about,
            "avatar": avatar_url,
            "is_default": 1 if is_default else 0,
            "now": now,
        },
    )
    return int(result.lastrowid or 0)


async def update_persona(
    session: AsyncSession,
    persona_id: int,
    *,
    name: str,
    age: str,
    gender: str,
    about: str,
    avatar_url: str,
    is_default: bool,
) -> None:
    await session.execute(
        text(
            "UPDATE chat_personas SET name=:name, age=:age, gender=:gender, about=:about, "
            "avatar_url=:avatar, is_default=:is_default, updated_at=:now WHERE id=:id"
        ),
        {
            "id": persona_id,
            "name": name,
            "age": age,
            "gender": gender,
            "about": about,
            "avatar": avatar_url,
            "is_default": 1 if is_default else 0,
            "now": utcnow_iso(),
        },
    )


async def delete_persona(session: AsyncSession, persona_id: int) -> None:
    await session.execute(
        text("UPDATE chats SET persona_id=NULL WHERE persona_id=:id"), {"id": persona_id}
    )
    await session.execute(
        text("DELETE FROM chat_personas WHERE id=:id"), {"id": persona_id}
    )


# --- Memory ------------------------------------------------------------
async def get_memory_config(session: AsyncSession, chat_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM chat_memory_configs WHERE chat_id=:cid"), {"cid": chat_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def upsert_memory_config(
    session: AsyncSession,
    *,
    chat_id: int,
    enabled: bool,
    max_tokens: int,
    global_policy: dict[str, Any],
) -> None:
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT INTO chat_memory_configs "
            "(chat_id, enabled, max_tokens, global_policy_json, updated_at) "
            "VALUES (:cid, :enabled, :max_tokens, :policy, :now) "
            "ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled, "
            "max_tokens=excluded.max_tokens, global_policy_json=excluded.global_policy_json, "
            "updated_at=excluded.updated_at"
        ),
        {
            "cid": chat_id,
            "enabled": 1 if enabled else 0,
            "max_tokens": max_tokens,
            "policy": json.dumps(global_policy or {}),
            "now": now,
        },
    )


async def apply_memory_to_all_chats(
    session: AsyncSession, user_id: int, *, enabled: bool, max_tokens: int
) -> None:
    now = utcnow_iso()
    chat_ids = (
        await session.execute(
            text("SELECT id FROM chats WHERE user_id=:uid AND deleted_at IS NULL"),
            {"uid": user_id},
        )
    ).scalars().all()
    for cid in chat_ids:
        await session.execute(
            text(
                "INSERT INTO chat_memory_configs "
                "(chat_id, enabled, max_tokens, global_policy_json, updated_at) "
                "VALUES (:cid, :enabled, :max_tokens, '{}', :now) "
                "ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled, "
                "max_tokens=excluded.max_tokens, updated_at=excluded.updated_at"
            ),
            {"cid": cid, "enabled": 1 if enabled else 0, "max_tokens": max_tokens, "now": now},
        )


async def get_custom_memory(session: AsyncSession, chat_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM custom_memories WHERE chat_id=:cid"), {"cid": chat_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def upsert_custom_memory(
    session: AsyncSession, *, chat_id: int, user_id: int, content: str
) -> None:
    await session.execute(
        text(
            "INSERT INTO custom_memories (chat_id, user_id, content, updated_at) "
            "VALUES (:cid, :uid, :content, :now) "
            "ON CONFLICT(chat_id) DO UPDATE SET content=excluded.content, "
            "updated_at=excluded.updated_at"
        ),
        {"cid": chat_id, "uid": user_id, "content": content, "now": utcnow_iso()},
    )


# --- Intimacy ----------------------------------------------------------
async def ensure_intimacy(session: AsyncSession, chat_id: int) -> dict[str, Any]:
    row = (
        await session.execute(
            text("SELECT * FROM chat_intimacy WHERE chat_id=:cid"), {"cid": chat_id}
        )
    ).mappings().first()
    if row:
        return dict(row)
    await session.execute(
        text(
            "INSERT OR IGNORE INTO chat_intimacy "
            "(chat_id, level, exp, round_count, updated_at) VALUES (:cid, 0, 0, 0, :now)"
        ),
        {"cid": chat_id, "now": utcnow_iso()},
    )
    row = (
        await session.execute(
            text("SELECT * FROM chat_intimacy WHERE chat_id=:cid"), {"cid": chat_id}
        )
    ).mappings().one()
    return dict(row)


async def increment_round(
    session: AsyncSession, chat_id: int, now_iso: str
) -> dict[str, Any]:
    row = await ensure_intimacy(session, chat_id)
    round_count = int(row["round_count"]) + 1
    first_time = row["first_user_message_at"] or now_iso
    await session.execute(
        text(
            "UPDATE chat_intimacy SET round_count=:rc, level=:level, exp=:exp, "
            "first_user_message_at=:ft, updated_at=:now WHERE chat_id=:cid"
        ),
        {
            "rc": round_count,
            "level": level_for_rounds(round_count),
            "exp": round_count * 10,
            "ft": first_time,
            "now": now_iso,
            "cid": chat_id,
        },
    )
    return {
        **row,
        "round_count": round_count,
        "level": level_for_rounds(round_count),
        "first_user_message_at": first_time,
    }


def level_for_rounds(round_count: int) -> int:
    return 1 + round_count // 5


async def get_gift(session: AsyncSession, chat_id: int, level: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM intimacy_gifts WHERE chat_id=:cid AND completed_level=:lvl"),
            {"cid": chat_id, "lvl": level},
        )
    ).mappings().first()
    return dict(row) if row else None


async def insert_gift(
    session: AsyncSession,
    *,
    chat_id: int,
    completed_level: int,
    gift_type: str,
    gems_amount: int,
    whisper: str,
) -> dict[str, Any]:
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT OR IGNORE INTO intimacy_gifts "
            "(chat_id, completed_level, gift_type, gems_amount, whisper, opened_at) "
            "VALUES (:cid, :lvl, :gift_type, :gems, :whisper, :now)"
        ),
        {
            "cid": chat_id,
            "lvl": completed_level,
            "gift_type": gift_type,
            "gems": gems_amount,
            "whisper": whisper,
            "now": now,
        },
    )
    gift = await get_gift(session, chat_id, completed_level)
    assert gift is not None
    return gift


# --- Inspirations ------------------------------------------------------
async def get_inspiration_batch_by_request(
    session: AsyncSession, chat_id: int, client_request_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM chat_inspiration_batches "
                "WHERE chat_id=:cid AND client_request_id=:req"
            ),
            {"cid": chat_id, "req": client_request_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def get_inspiration_items(
    session: AsyncSession, batch_id: str
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM chat_inspirations WHERE batch_id=:bid "
                "ORDER BY position ASC, id ASC"
            ),
            {"bid": batch_id},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def insert_inspiration_batch(
    session: AsyncSession,
    *,
    batch_id: str,
    chat_id: int,
    user_id: int,
    client_request_id: str | None,
    items: list[tuple[str, str]],
) -> None:
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT INTO chat_inspiration_batches "
            "(id, chat_id, user_id, client_request_id, created_at) "
            "VALUES (:id, :cid, :uid, :req, :now)"
        ),
        {
            "id": batch_id,
            "cid": chat_id,
            "uid": user_id,
            "req": client_request_id,
            "now": now,
        },
    )
    for position, (inspiration_id, content) in enumerate(items):
        await session.execute(
            text(
                "INSERT INTO chat_inspirations "
                "(id, batch_id, chat_id, user_id, position, content, created_at) "
                "VALUES (:id, :bid, :cid, :uid, :position, :content, :now)"
            ),
            {
                "id": inspiration_id,
                "bid": batch_id,
                "cid": chat_id,
                "uid": user_id,
                "position": position,
                "content": content,
                "now": now,
            },
        )


async def get_inspiration(
    session: AsyncSession, inspiration_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM chat_inspirations WHERE id=:id"), {"id": inspiration_id}
        )
    ).mappings().first()
    return dict(row) if row else None


async def mark_inspiration_consumed(session: AsyncSession, inspiration_id: str) -> None:
    await session.execute(
        text("UPDATE chat_inspirations SET consumed_at=:now WHERE id=:id AND consumed_at IS NULL"),
        {"now": utcnow_iso(), "id": inspiration_id},
    )
