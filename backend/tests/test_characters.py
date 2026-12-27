from __future__ import annotations

from io import BytesIO

from httpx import AsyncClient
from PIL import Image
from sqlalchemy import text

from tests.helpers import login_new_user


def png_bytes(color: tuple[int, int, int] = (120, 80, 200)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (300, 400), color).save(buf, format="PNG")
    return buf.getvalue()


async def _audit_types(app) -> list[str]:
    async with app.state.database.session_factory() as session:
        rows = (
            await session.execute(text("SELECT event_type FROM audit_events ORDER BY id"))
        ).scalars().all()
        return list(rows)


async def test_seeded_feed_and_pagination(client: AsyncClient, app) -> None:
    await login_new_user(client, "feed@example.com")
    resp = await client.get("/api/v1/feed")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 8
    assert body["empty"] is False
    assert body["hasMore"] is False
    assert body["nextCursor"] == ""
    assert body["activityCards"] == []
    assert len(body["items"]) == 8
    first = body["items"][0]
    assert first["name"] == "Luna"
    assert first["heat"] == 1840
    assert first["image"].endswith("/uploads/seed/character-1.webp")
    assert first["image"].startswith("http")
    assert first["tags"] == ["Romance", "Fantasy", "Slice of Life"]
    assert first["favorited"] is False
    assert first["gender"] == "female"

    page1 = (await client.get("/api/v1/feed", params={"limit": 3})).json()
    assert len(page1["items"]) == 3 and page1["hasMore"] is True
    assert page1["nextCursor"]
    page2 = (
        await client.get(
            "/api/v1/feed", params={"limit": 3, "cursor": page1["nextCursor"]}
        )
    ).json()
    assert len(page2["items"]) == 3
    ids1 = {i["characterId"] for i in page1["items"]}
    ids2 = {i["characterId"] for i in page2["items"]}
    assert ids1.isdisjoint(ids2)

    bad = await client.get("/api/v1/feed", params={"cursor": "not-a-cursor!"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_cursor"

    # Seed images are served as static files
    path = "/uploads/seed/character-1.webp"
    img = await client.get(path)
    assert img.status_code == 200
    assert img.headers["content-type"].startswith("image/webp")


async def test_search_sessions_and_blocked_queries(client: AsyncClient, app) -> None:
    await login_new_user(client, "search@example.com")
    resp = await client.get("/api/v1/search", params={"q": "Luna", "limit": 2})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "Luna"
    sid = body["sid"]
    assert sid and body["hasMore"] is False

    # Multi-result search + sid pagination
    first = (await client.get("/api/v1/search", params={"q": "a", "limit": 2})).json()
    assert first["hasMore"] is True
    assert first["nextCursor"]
    second = (
        await client.get(
            "/api/v1/search",
            params={"sid": first["sid"], "cursor": first["nextCursor"], "limit": 2},
        )
    ).json()
    assert second["sid"] == first["sid"]
    assert second["items"]
    assert {i["characterId"] for i in first["items"]}.isdisjoint(
        {i["characterId"] for i in second["items"]}
    )

    bad_sid = await client.get("/api/v1/search", params={"sid": "nope"})
    assert bad_sid.status_code == 400
    assert bad_sid.json()["error"]["code"] == "invalid_search_session"

    empty = await client.get("/api/v1/search", params={"q": "   "})
    assert empty.status_code == 422

    blocked = await client.get("/api/v1/search", params={"q": "csam"})
    assert blocked.status_code == 400
    assert blocked.json()["error"]["code"] == "blocked_query"

    # Another user cannot reuse this sid
    client.cookies.clear()
    await login_new_user(client, "search2@example.com")
    other = await client.get("/api/v1/search", params={"sid": sid})
    assert other.status_code == 400
    assert other.json()["error"]["code"] == "invalid_search_session"


async def test_character_detail_favorites_and_lists(client: AsyncClient, app) -> None:
    await login_new_user(client, "fav@example.com")
    detail = await client.get("/api/v1/characters/1")
    assert detail.status_code == 200, detail.text
    d = detail.json()
    assert d["name"] == "Luna"
    assert d["owner"] is False
    assert d["favorited"] is False
    assert d["canStartConversation"] is True
    assert d["unavailableReason"] == ""
    assert d["profile"] and d["openingMessage"]

    fav = await client.post("/api/v1/characters/1/favorite")
    assert fav.status_code == 200 and fav.json()["favorited"] is True
    assert fav.json()["favoritedCount"] == 1
    again = await client.post("/api/v1/characters/1/favorite")
    assert again.json()["favoritedCount"] == 1
    assert (await client.get("/api/v1/characters/1")).json()["favorited"] is True

    favs = (await client.get("/api/v1/me/favorites")).json()
    assert favs["total"] == 1
    assert favs["items"][0]["characterId"] == 1
    assert favs["items"][0]["actions"] == []

    mine = (await client.get("/api/v1/me/characters")).json()
    assert mine["total"] == 0 and mine["items"] == []

    unfav = await client.delete("/api/v1/characters/1/favorite")
    assert unfav.json() == {"favorited": False, "favoritedCount": 0}
    assert (await client.get("/api/v1/me/favorites")).json()["total"] == 0

    missing = await client.get("/api/v1/characters/99999")
    assert missing.status_code == 404

    # Anonymous gets 401
    client.cookies.clear()
    assert (await client.get("/api/v1/feed")).status_code == 401
    assert (await client.get("/api/v1/characters/1")).status_code == 401

    events = await _audit_types(app)
    assert "character_favorited" in events and "character_unfavorited" in events


async def test_draft_roundtrip(client: AsyncClient) -> None:
    await login_new_user(client, "draft@example.com")
    empty = await client.get("/api/v1/characters/draft")
    assert empty.json() == {"hasDraft": False, "draft": None}

    payload = {
        "name": "Drafty",
        "gender": "female",
        "age": "22",
        "tags": ["Romance"],
        "profile": "Partial profile",
        "visibility": "private",
    }
    saved = await client.put("/api/v1/characters/draft", json=payload)
    assert saved.status_code == 200
    assert saved.json()["draftId"] == saved.json()["draftId"]
    assert saved.json()["updateTime"]

    got = (await client.get("/api/v1/characters/draft")).json()
    assert got["hasDraft"] is True
    assert got["draft"]["name"] == "Drafty"
    assert got["draft"]["tags"] == ["Romance"]

    cleared = await client.delete("/api/v1/characters/draft")
    assert cleared.json() == {"cleared": True}
    assert (await client.get("/api/v1/characters/draft")).json()["hasDraft"] is False
    # clear is idempotent
    assert (await client.delete("/api/v1/characters/draft")).json() == {"cleared": True}


def valid_payload(image_url: str, **overrides) -> dict:
    payload = {
        "name": "Nova",
        "gender": "female",
        "age": "27",
        "height": "170",
        "identity": "Starship Pilot",
        "customIdentity": "",
        "tags": ["Sci-Fi", "Adventure"],
        "profile": "A daring pilot who charts new routes.",
        "openingMessage": "Hop in. The next jump window closes in ten minutes.",
        "background": "Raised on a trading station.",
        "visibility": "public",
        "language": "en",
        "imageUrl": image_url,
    }
    payload.update(overrides)
    return payload


async def test_character_create_update_delete_and_my_list(client: AsyncClient, app) -> None:
    await login_new_user(client, "creator@example.com")

    # Upload image
    upload = await client.post(
        "/api/v1/characters/upload-image",
        files={"file": ("char.png", png_bytes(), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    image_url = upload.json()["imageUrl"]
    assert upload.json()["as"] == "pass"
    assert "/uploads/characters/" in image_url

    # Draft exists before publish and is cleared on create
    await client.put("/api/v1/characters/draft", json={"name": "Nova"})

    # Validation errors
    bad = await client.post("/api/v1/characters", json={})
    assert bad.status_code == 422
    fields = bad.json()["error"]["fields"]
    assert {"name", "gender", "age", "identity", "tags", "profile", "openingMessage", "imageUrl"} <= set(fields)

    forbidden = await client.post(
        "/api/v1/characters",
        json=valid_payload(image_url, name="Bad@Name"),
    )
    assert forbidden.status_code == 422
    assert "name" in forbidden.json()["error"]["fields"]

    rejected = await client.post(
        "/api/v1/characters",
        json=valid_payload(image_url, profile="something csam here"),
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "text_rejected"
    assert "profile" in rejected.json()["error"]["fields"]

    bad_tag = await client.post(
        "/api/v1/characters",
        json=valid_payload(image_url, tags=["NotARealTag"]),
    )
    assert bad_tag.status_code == 422 and "tags" in bad_tag.json()["error"]["fields"]

    created = await client.post("/api/v1/characters", json=valid_payload(image_url))
    assert created.status_code == 200, created.text
    created_body = created.json()
    assert created_body["visibility"] == "public"
    assert created_body["status"] == "active"
    char_id = created_body["characterId"]

    assert (await client.get("/api/v1/characters/draft")).json()["hasDraft"] is False

    detail = (await client.get(f"/api/v1/characters/{char_id}")).json()
    assert detail["owner"] is True
    assert detail["name"] == "Nova"
    assert detail["canStartConversation"] is True

    mine = (await client.get("/api/v1/me/characters")).json()
    assert mine["total"] == 1
    item = mine["items"][0]
    assert item["characterId"] == char_id
    assert item["actions"] == ["edit", "delete"]
    assert item["originalImage"] == image_url

    feed = (await client.get("/api/v1/feed")).json()
    assert any(i["characterId"] == char_id for i in feed["items"])

    # Update
    updated = await client.patch(
        f"/api/v1/characters/{char_id}",
        json={"name": "Nova Prime", "visibility": "private"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["visibility"] == "private"
    assert updated.json()["updateTime"]
    assert (await client.get(f"/api/v1/characters/{char_id}")).json()["name"] == "Nova Prime"

    # Private char is no longer in feed or visible to another user
    feed2 = (await client.get("/api/v1/feed")).json()
    assert all(i["characterId"] != char_id for i in feed2["items"])
    client.cookies.clear()
    await login_new_user(client, "other@example.com")
    assert (await client.get(f"/api/v1/characters/{char_id}")).status_code == 404
    own_edit = await client.patch(f"/api/v1/characters/{char_id}", json={"name": "Hacked"})
    assert own_edit.status_code == 403
    own_delete = await client.delete(f"/api/v1/characters/{char_id}")
    assert own_delete.status_code == 403

    # Owner deletes
    client.cookies.clear()
    await login_new_user(client, "creator2@example.com")
    await client.post(
        "/api/v1/characters/upload-image",
        files={"file": ("c.png", png_bytes((10, 20, 30)), "image/png")},
    )
    # use original user's cookies by logging back in? Simpler delete seeded? create a new own char for deletion
    up = await client.post(
        "/api/v1/characters/upload-image",
        files={"file": ("c.png", png_bytes((10, 20, 30)), "image/png")},
    )
    new_char = (
        await client.post(
            "/api/v1/characters", json=valid_payload(up.json()["imageUrl"], name="Temp")
        )
    ).json()["characterId"]
    deleted = await client.delete(f"/api/v1/characters/{new_char}")
    assert deleted.json() == {"deleted": True}
    owner_detail = (await client.get(f"/api/v1/characters/{new_char}")).json()
    assert owner_detail["status"] == "deleted"
    assert owner_detail["canStartConversation"] is False
    assert owner_detail["unavailableReason"] == "character_deleted"
    assert owner_detail["deleteTime"] is not None
    assert all(
        i["characterId"] != new_char
        for i in (await client.get("/api/v1/feed")).json()["items"]
    )
    assert all(
        i["characterId"] != new_char
        for i in (await client.get("/api/v1/me/characters")).json()["items"]
    )

    events = await _audit_types(app)
    for expected in (
        "character_image_uploaded",
        "character_created",
        "character_updated",
        "character_deleted",
    ):
        assert expected in events


async def test_character_upload_invalid_and_report(client: AsyncClient, app) -> None:
    await login_new_user(client, "reporter@example.com")
    bad = await client.post(
        "/api/v1/characters/upload-image",
        files={"file": ("x.png", b"not image", "image/png")},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_image"

    rep = await client.post(
        "/api/v1/reports",
        json={
            "targetType": "character",
            "targetId": "1",
            "reason": "violence",
            "detail": "Too violent",
        },
    )
    assert rep.status_code == 200
    assert rep.json() == {"reported": True}

    bad_reason = await client.post(
        "/api/v1/reports",
        json={"targetType": "character", "targetId": "1", "reason": "nope"},
    )
    assert bad_reason.status_code == 422

    missing = await client.post(
        "/api/v1/reports",
        json={"targetType": "character", "targetId": "9999", "reason": "other"},
    )
    assert missing.status_code == 404

    async with app.state.database.session_factory() as session:
        row = (
            await session.execute(text("SELECT * FROM content_reports"))
        ).mappings().one()
        assert row["target_type"] == "character" and row["reason"] == "violence"
    assert "report_submitted" in await _audit_types(app)


async def test_character_deleted_owner_edit_rejected(client: AsyncClient) -> None:
    await login_new_user(client, "del@example.com")
    upload = await client.post(
        "/api/v1/characters/upload-image",
        files={"file": ("c.png", png_bytes(), "image/png")},
    )
    char_id = (
        await client.post(
            "/api/v1/characters",
            json=valid_payload(upload.json()["imageUrl"], name="Gone"),
        )
    ).json()["characterId"]
    await client.delete(f"/api/v1/characters/{char_id}")
    resp = await client.patch(f"/api/v1/characters/{char_id}", json={"name": "Back"})
    assert resp.status_code == 404
