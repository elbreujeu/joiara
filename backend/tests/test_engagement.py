from __future__ import annotations

from io import BytesIO

from httpx import AsyncClient
from PIL import Image
from sqlalchemy import text

from tests.helpers import login_new_user
from tests.test_chat import create_chat, post_sse

ADMIN = {"X-Admin-Token": "dev-admin-token-change-me"}


def png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (200, 200), (200, 120, 80)).save(buf, format="PNG")
    return buf.getvalue()


async def test_invitations_flow(client: AsyncClient, app) -> None:
    await login_new_user(client, "inviter@example.com")
    detail = (await client.get("/api/v1/invitations")).json()
    code = detail["inviteCard"]["invitationCode"]
    assert len(code) == 6 and code.isalnum() and code.upper() == code
    assert detail["inviteCard"]["inviterRewardGems"] == 20
    assert detail["inviteCard"]["todayRewardedCount"] == 0
    assert detail["inviteCard"]["todayRewardLimit"] == 5
    assert detail["redeemCard"]["status"] == "canRedeem"
    assert detail["redeemedInvitationCode"] is None

    self_redeem = await client.post(
        "/api/v1/invitations/redeem", json={"invitationCode": code}
    )
    assert self_redeem.status_code == 400
    assert self_redeem.json()["error"]["code"] == "invitation_self"

    bad = await client.post(
        "/api/v1/invitations/redeem", json={"invitationCode": "bad"}
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invitation_invalid"

    client.cookies.clear()
    await login_new_user(client, "invitee@example.com")
    redeemed = await client.post(
        "/api/v1/invitations/redeem", json={"invitationCode": code.lower()}
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json() == {
        "receivedGems": 20,
        "redGemsBalanceAfter": 120,
        "inviterRewarded": True,
    }
    again = await client.post("/api/v1/invitations/redeem", json={"invitationCode": code})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "invitation_already_used"
    inv2 = (await client.get("/api/v1/invitations")).json()
    assert inv2["redeemedInvitationCode"] == code
    assert inv2["redeemCard"]["status"] == "alreadyUsed"

    client.cookies.clear()
    await login_new_user(client, "inviter@example.com")
    inviter = (await client.get("/api/v1/invitations")).json()
    assert inviter["inviteCard"]["todayRewardedCount"] == 1
    me = (await client.get("/api/v1/me")).json()
    assert me["redGems"] == 120

    nope = await client.post(
        "/api/v1/invitations/redeem", json={"invitationCode": "ZZZZZZ"}
    )
    assert nope.status_code == 400
    async with app.state.database.session_factory() as session:
        events = (
            await session.execute(text("SELECT event_type FROM audit_events"))
        ).scalars().all()
    assert "invitation_redeemed" in events


async def test_notifications_preferences_and_push(client: AsyncClient, app) -> None:
    await login_new_user(client, "notif@example.com")
    summary = (await client.get("/api/v1/notifications/summary")).json()
    assert summary == {"unreadCount": 0, "latest": None}
    assert (await client.get("/api/v1/notifications")).json()["items"] == []

    # Admin auth checks
    assert (await client.get("/api/v1/admin/overview")).status_code == 401
    assert (
        await client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "wrong"})
    ).status_code == 403

    created = await client.post(
        "/api/v1/admin/notifications",
        headers=ADMIN,
        json={
            "title": "Welcome to joiara",
            "body": "**Hello!** New features are here.",
            "category": "product_update",
            "cta": {"type": "open_link", "text": "Open", "target": "https://example.com"},
            "broadcast": True,
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["recipientCount"] == 1

    summary2 = (await client.get("/api/v1/notifications/summary")).json()
    assert summary2["unreadCount"] == 1
    assert summary2["latest"]["title"] == "Welcome to joiara"
    assert summary2["latest"]["notificationType"] == "product_update"

    listing = (await client.get("/api/v1/notifications")).json()
    assert listing["total"] == 1
    item = listing["items"][0]
    assert item["isRead"] is False and item["title"] == "Welcome to joiara"
    recipient_id = item["recipientId"]

    detail = await client.post(f"/api/v1/notifications/{recipient_id}/read")
    assert detail.status_code == 200
    d = detail.json()
    assert d["contentMarkdown"] == "**Hello!** New features are here."
    assert d["cta"]["type"] == "open_link"
    assert d["isRead"] is True
    assert (await client.get("/api/v1/notifications/summary")).json()["unreadCount"] == 0
    assert (await client.get("/api/v1/notifications")).json()["items"][0]["isRead"] is True
    missing = await client.post("/api/v1/notifications/99999/read")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "notification_not_found"

    pref = await client.patch(
        "/api/v1/notifications/preferences",
        json={"category": "productUpdates", "enabled": False},
    )
    assert pref.json() == {"category": "product_update", "enabled": False}
    me = (await client.get("/api/v1/me")).json()
    assert me["pushPreferences"]["productUpdates"] is False
    bad_pref = await client.patch(
        "/api/v1/notifications/preferences",
        json={"category": "nope", "enabled": True},
    )
    assert bad_pref.status_code == 422

    sub = await client.post(
        "/api/v1/notifications/push/subscribe",
        json={"endpoint": "https://push.example.com/abc", "p256dh": "key", "auth": "secret"},
    )
    assert sub.json() == {"subscribed": True}
    bad_sub = await client.post(
        "/api/v1/notifications/push/subscribe",
        json={"endpoint": "http://insecure.example.com"},
    )
    assert bad_sub.status_code == 422
    unsub = await client.request(
        "DELETE",
        "/api/v1/notifications/push/subscribe",
        json={"endpoint": "https://push.example.com/abc"},
    )
    assert unsub.json() == {"unsubscribed": True}

    admin_list = (await client.get("/api/v1/admin/notifications", headers=ADMIN)).json()
    assert admin_list["items"][0]["recipientCount"] == 1
    assert admin_list["items"][0]["readCount"] == 1


async def test_survey_flow(client: AsyncClient, app) -> None:
    await login_new_user(client, "survey@example.com")
    check = await client.post("/api/v1/surveys/check", json={})
    assert check.status_code == 200
    body = check.json()
    assert body["show"] is True
    assert body["invite"]["title"]
    assert len(body["survey"]["questions"]) == 3
    survey_id = body["surveyId"]

    bad = await client.post(
        f"/api/v1/surveys/{survey_id}/submit",
        json={"answers": [{"questionId": "q1", "answerId": "nope"}]},
    )
    assert bad.status_code == 422
    incomplete = await client.post(
        f"/api/v1/surveys/{survey_id}/submit",
        json={"answers": [{"questionId": "q1", "answerId": "a1"}]},
    )
    assert incomplete.status_code == 422
    submit = await client.post(
        f"/api/v1/surveys/{survey_id}/submit",
        json={
            "answers": [
                {"questionId": "q1", "answerId": "a1"},
                {"questionId": "q2", "answerId": "a2"},
                {"questionId": "q3", "answerId": "a3"},
            ]
        },
    )
    assert submit.status_code == 200, submit.text
    assert submit.json()["submitted"] is True
    assert submit.json()["tail"]["title"] == "Thank you!"
    assert (await client.post("/api/v1/surveys/check", json={})).json() == {"show": False}

    # Dismissing hides the survey for another user
    client.cookies.clear()
    await login_new_user(client, "survey2@example.com")
    body2 = (await client.post("/api/v1/surveys/check", json={})).json()
    assert body2["show"] is True
    action = await client.post(
        f"/api/v1/surveys/{body2['surveyId']}/action", json={"action": "dismiss"}
    )
    assert action.json() == {"recorded": True}
    assert (await client.post("/api/v1/surveys/check", json={})).json() == {"show": False}
    async with app.state.database.session_factory() as session:
        events = (
            await session.execute(text("SELECT event_type FROM audit_events"))
        ).scalars().all()
    assert "survey_submitted" in events and "survey_action" in events


async def test_feedback_upload_and_submit(client: AsyncClient, app) -> None:
    await login_new_user(client, "feedback@example.com")
    upload = await client.post(
        "/api/v1/uploads/image",
        files={"file": ("shot.png", png_bytes(), "image/png")},
    )
    assert upload.status_code == 200, upload.text
    url = upload.json()["imageUrl"]
    assert "/uploads/feedback/" in url
    bad_upload = await client.post(
        "/api/v1/uploads/image",
        files={"file": ("x.png", b"nope", "image/png")},
    )
    assert bad_upload.status_code == 400

    empty = await client.post(
        "/api/v1/feedback", json={"description": "  ", "screenshotUrls": []}
    )
    assert empty.status_code == 422
    too_many = await client.post(
        "/api/v1/feedback",
        json={"description": "hi", "screenshotUrls": ["https://x"] * 6},
    )
    assert too_many.status_code == 422
    submitted = await client.post(
        "/api/v1/feedback",
        json={"description": "Love the app!", "screenshotUrls": [url]},
    )
    assert submitted.status_code == 200, submitted.text
    fid = submitted.json()["feedbackId"]
    assert fid.isdigit()

    admin_feedback = (await client.get("/api/v1/admin/feedback", headers=ADMIN)).json()
    assert admin_feedback["items"][0]["description"] == "Love the app!"
    assert admin_feedback["items"][0]["screenshotUrls"] == [url]
    async with app.state.database.session_factory() as session:
        events = (
            await session.execute(text("SELECT event_type FROM audit_events"))
        ).scalars().all()
    assert "feedback_submitted" in events and "feedback_image_uploaded" in events


async def test_memory_reels_placeholder_and_admin_views(client: AsyncClient, app) -> None:
    await login_new_user(client, "reels@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]
    empty = (await client.get(f"/api/v1/chats/{chat_id}/memory-reels")).json()
    assert empty == {"memoryReels": [], "nextCursor": "", "hasMore": False}

    for i in range(5):
        status, events, _ = await post_sse(
            client,
            f"/api/v1/chats/{chat_id}/messages/stream",
            {"content": f"Round {i}", "clientRequestId": f"reel-req-{i}"},
        )
        assert status == 200 and events[-1]["type"] == "done"

    listing = (await client.get(f"/api/v1/chats/{chat_id}/memory-reels")).json()
    assert len(listing["memoryReels"]) == 1
    reel = listing["memoryReels"][0]
    assert reel["milestoneRound"] == 5
    assert reel["status"] == "placeholder"
    assert reel["isPlaceholder"] is True
    assert "Luna" in reel["title"]
    reel_id = reel["memoryReelId"]

    detail = (await client.get(f"/api/v1/memory-reels/{reel_id}")).json()
    assert detail["state"] == {"status": "placeholder", "placeholder": True}
    assert detail["videoUrl"] == ""
    assert detail["script"]
    unlock = await client.post(f"/api/v1/memory-reels/{reel_id}/unlock")
    assert unlock.status_code == 200
    assert unlock.json()["billingMode"] == "placeholder"
    assert unlock.json()["placeholder"] is True
    retry = await client.post(f"/api/v1/memory-reels/{reel_id}/retry")
    assert retry.json()["status"] == "placeholder"

    # Admin LLM logs list + detail with raw files
    logs = (await client.get("/api/v1/admin/llm-requests", headers=ADMIN)).json()
    assert len(logs["items"]) == 5
    first = logs["items"][0]
    assert first["kind"] == "completion"
    llm_detail = (
        await client.get(
            f"/api/v1/admin/llm-requests/{first['requestId']}", headers=ADMIN
        )
    ).json()
    assert llm_detail["request"]["model"]
    assert "content" in llm_detail["response"]
    assert llm_detail["metadata"]["requestId"] == first["requestId"]
    filtered = (
        await client.get(
            "/api/v1/admin/llm-requests",
            headers=ADMIN,
            params={"kind": "completion", "status": "success"},
        )
    ).json()
    assert len(filtered["items"]) == 5

    # Admin overview / users / audit / config / reports
    overview = (await client.get("/api/v1/admin/overview", headers=ADMIN)).json()
    assert overview["users"] == 1 and overview["llmRequests"] == 5
    users = (await client.get("/api/v1/admin/users", headers=ADMIN)).json()
    assert users["items"][0]["email"] == "reels@example.com"
    audit = (await client.get("/api/v1/admin/audit-events", headers=ADMIN)).json()
    assert len(audit["items"]) > 0 and "metadata" in audit["items"][0]

    cfg = (await client.get("/api/v1/admin/config", headers=ADMIN)).json()
    keys = [i["key"] for i in cfg["items"]]
    assert "startup" in keys and "common_config" in keys
    updated_cfg = await client.put(
        "/api/v1/admin/config/test_flag",
        headers=ADMIN,
        json={"value": {"enabled": True}},
    )
    assert updated_cfg.json() == {"key": "test_flag", "value": {"enabled": True}}

    rep = await client.post(
        "/api/v1/reports",
        json={"targetType": "character", "targetId": "1", "reason": "other", "detail": "test"},
    )
    assert rep.status_code == 200
    reports = (await client.get("/api/v1/admin/reports", headers=ADMIN)).json()
    report_id = reports["items"][0]["id"]
    patched = await client.patch(
        f"/api/v1/admin/reports/{report_id}",
        headers=ADMIN,
        json={"status": "reviewed"},
    )
    assert patched.json()["status"] == "reviewed"
    bad_status = await client.patch(
        f"/api/v1/admin/reports/{report_id}",
        headers=ADMIN,
        json={"status": "bogus"},
    )
    assert bad_status.status_code == 422

    # Another user cannot access reels or chat
    client.cookies.clear()
    await login_new_user(client, "intruder5@example.com")
    assert (await client.get(f"/api/v1/memory-reels/{reel_id}")).status_code == 404
    assert (await client.get(f"/api/v1/chats/{chat_id}/memory-reels")).status_code == 404
    assert (await client.post(f"/api/v1/memory-reels/{reel_id}/unlock")).status_code == 404
    admin_bad = await client.get("/api/v1/admin/overview", headers=ADMIN)
    assert admin_bad.status_code == 200
