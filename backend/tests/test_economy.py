from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.main import create_app
from app.services import payments as payments_service
from tests.conftest import make_settings
from tests.helpers import login_new_user
from tests.test_chat import post_sse


def sign_stripe(payload: bytes, secret: str, timestamp: int | None = None) -> str:
    ts = timestamp or int(time.time())
    signed = f"{ts}.".encode() + payload
    sig = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


async def test_daily_checkin_and_tasks(client: AsyncClient, app) -> None:
    await login_new_user(client, "daily@example.com")
    me = (await client.get("/api/v1/me")).json()
    assert me["dailyCheckin"]["canClaim"] is True
    assert me["dailyCheckin"]["todayClaimed"] is False
    assert me["dailyCheckin"]["currentDay"] == 0
    assert len(me["dailyCheckin"]["rewards"]) == 7
    assert me["dailyTask"]["redDot"] is False
    assert len(me["dailyTask"]["tasks"]) == 4
    assert me["blueGems"] == 0

    cfg = (await client.get("/api/v1/me/config")).json()
    assert cfg == {"dailyCheckin": {"enabled": True}}

    claimed = await client.post("/api/v1/me/checkin/claim")
    assert claimed.status_code == 200, claimed.text
    body = claimed.json()
    assert body["success"] is True
    assert body["blueGems"] == 10
    assert body["dailyCheckin"]["todayClaimed"] is True
    assert body["dailyCheckin"]["canClaim"] is False
    assert body["dailyCheckin"]["currentDay"] == 1
    assert body["dailyCheckin"]["rewards"][0]["claimed"] is True
    assert body["dailyCheckin"]["rewards"][1]["claimed"] is False

    again = await client.post("/api/v1/me/checkin/claim")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_claimed"

    # Daily tasks progress via chat rounds
    chat = (
        await client.post("/api/v1/chats", json={"characterId": 1, "createNew": False})
    ).json()
    chat_id = chat["chatId"]
    for i in range(5):
        st, ev, _ = await post_sse(
            client,
            f"/api/v1/chats/{chat_id}/messages/stream",
            {"content": f"Message {i}", "clientRequestId": f"task-{i}"},
        )
        assert st == 200 and ev[-1]["type"] == "done"
    me2 = (await client.get("/api/v1/me")).json()
    rounds_task = next(t for t in me2["dailyTask"]["tasks"] if t["taskId"] == "daily_rounds")
    assert rounds_task["progress"] == 5 and rounds_task["status"] == "claim"
    assert me2["dailyTask"]["redDot"] is True

    claim_task = await client.post("/api/v1/me/tasks/daily_rounds/claim")
    assert claim_task.status_code == 200, claim_task.text
    assert claim_task.json() == {
        "taskId": "daily_rounds",
        "status": "finished",
        "granted": True,
        "rewardSapphire": 10,
        "blueExpireDays": 30,
    }
    me3 = (await client.get("/api/v1/me")).json()
    assert me3["blueGems"] == 20
    again_task = await client.post("/api/v1/me/tasks/daily_rounds/claim")
    assert again_task.status_code == 409
    not_complete = await client.post("/api/v1/me/tasks/daily_purchase/claim")
    assert not_complete.status_code == 400
    assert not_complete.json()["error"]["code"] == "task_not_complete"
    missing = await client.post("/api/v1/me/tasks/nope/claim")
    assert missing.status_code == 404

    async with app.state.database.session_factory() as session:
        events = (
            await session.execute(text("SELECT event_type FROM audit_events ORDER BY id"))
        ).scalars().all()
    assert "checkin_claimed" in events and "task_claimed" in events


async def test_product_catalogs_and_mock_gem_purchase(client: AsyncClient, app) -> None:
    await login_new_user(client, "buyer@example.com")
    catalog = (await client.get("/api/v1/payment/products")).json()
    assert len(catalog["items"]) == 5
    assert catalog["discountPercent"] >= 20
    item = next(i for i in catalog["items"] if i["productId"] == "gems_1500")
    assert item["baseGems"] == 1500 and item["bonusGems"] == 300
    assert item["totalGems"] == 1800
    assert item["priceCents"] == 999
    assert item["priceDisplay"] == "$9.99"
    assert item["isBestValue"] is True

    subs = (await client.get("/api/v1/payment/subscription/products")).json()
    assert len(subs["items"]) == 4
    assert {i["tier"] for i in subs["items"]} == {"plus", "ultra"}
    assert {i["billingCycle"] for i in subs["items"]} == {"monthly", "yearly"}

    created = await client.post(
        "/api/v1/payment/orders",
        json={
            "productId": "gems_1500",
            "clientRequestId": "order-req-1",
            "returnUrl": "/my/paywall",
        },
    )
    assert created.status_code == 200, created.text
    order = created.json()
    assert order["kind"] == "gems"
    assert order["status"] == "pending" and order["orderStatus"] == "pending"
    assert order["payChannel"] == "mock" and order["isMock"] is True
    assert order["amountCents"] == 999
    assert order["checkoutUrl"] == ""
    order_id = order["orderId"]

    # Idempotent create with same clientRequestId
    again = await client.post(
        "/api/v1/payment/orders",
        json={"productId": "gems_1500", "clientRequestId": "order-req-1"},
    )
    assert again.json()["orderId"] == order_id

    status_before = (await client.get(f"/api/v1/payment/orders/{order_id}")).json()
    assert status_before["status"] == "pending"

    paid = await client.post(f"/api/v1/payment/orders/{order_id}/mock-complete")
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "delivered"
    assert paid.json()["orderStatus"] == "delivered"
    me = (await client.get("/api/v1/me")).json()
    assert me["redGems"] == 100 + 1800
    assert me["gems"] == 1900
    purchase_task = next(t for t in me["dailyTask"]["tasks"] if t["taskId"] == "daily_purchase")
    assert purchase_task["status"] == "claim"
    claim_purchase = await client.post("/api/v1/me/tasks/daily_purchase/claim")
    assert claim_purchase.status_code == 200
    me2 = (await client.get("/api/v1/me")).json()
    assert me2["blueGems"] == 20

    # Replaying mock complete is idempotent
    paid2 = await client.post(f"/api/v1/payment/orders/{order_id}/mock-complete")
    assert paid2.status_code == 200
    assert (await client.get("/api/v1/me")).json()["redGems"] == 1900

    ledger = (await client.get("/api/v1/wallet/ledger")).json()
    reasons = [i["reason"] for i in ledger["items"]]
    assert "signup_bonus" in reasons and "payment_purchase" in reasons

    # Isolation: another user cannot view or complete the order
    client.cookies.clear()
    await login_new_user(client, "otherbuyer@example.com")
    assert (await client.get(f"/api/v1/payment/orders/{order_id}")).status_code == 404
    assert (
        await client.post(f"/api/v1/payment/orders/{order_id}/mock-complete")
    ).status_code == 404

    async with app.state.database.session_factory() as session:
        events = (
            await session.execute(text("SELECT event_type FROM audit_events ORDER BY id"))
        ).scalars().all()
    assert "payment_order_created" in events and "payment_completed" in events


async def test_membership_purchase_updates_snapshot_and_multiplier(
    client: AsyncClient, app
) -> None:
    await login_new_user(client, "member@example.com")
    created = (
        await client.post(
            "/api/v1/payment/orders",
            json={"productId": "plus_monthly", "clientRequestId": "sub-1"},
        )
    ).json()
    assert created["kind"] == "subscription"
    order_id = created["orderId"]
    paid = await client.post(f"/api/v1/payment/orders/{order_id}/mock-complete")
    assert paid.status_code == 200 and paid.json()["status"] == "delivered"
    me = (await client.get("/api/v1/me")).json()
    membership = me["membership"]
    assert membership["tier"] == "plus"
    assert membership["billingCycle"] == "monthly"
    assert membership["provider"] == "mock"
    assert membership["autoRenew"] is True
    assert membership["expireTime"] > int(time.time())
    assert me["redGems"] == 100 + 500

    checkin = (await client.post("/api/v1/me/checkin/claim")).json()
    # Plus check-in multiplier is 1.5 -> base 10 becomes 15
    assert checkin["dailyCheckin"]["rewardMultiplier"] == 1.5
    assert checkin["blueGems"] == 15

    # Upgrade to ultra yearly
    order2 = (
        await client.post(
            "/api/v1/payment/orders",
            json={"productId": "ultra_yearly", "clientRequestId": "sub-2"},
        )
    ).json()
    await client.post(f"/api/v1/payment/orders/{order2['orderId']}/mock-complete")
    me2 = (await client.get("/api/v1/me")).json()
    assert me2["membership"]["tier"] == "ultra"
    assert me2["membership"]["billingCycle"] == "yearly"
    assert me2["membership"]["lastTier"] == "plus"
    assert me2["redGems"] == 100 + 500 + 1500


async def test_stripe_order_creation_and_webhook(
    tmp_path: Path, monkeypatch
) -> None:
    settings = make_settings(
        tmp_path,
        stripe_secret_key="sk_test_123",
        stripe_webhook_secret="whsec_test_123",
    )
    app = create_app(settings)
    calls: list[dict] = []

    async def fake_create_stripe_session(settings_, *, order_id, user_id, product, success_url, cancel_url):
        calls.append(
            {
                "order_id": order_id,
                "product": product["id"],
                "success_url": success_url,
                "cancel_url": cancel_url,
            }
        )
        idx = len(calls)
        return f"cs_test_{idx}", f"https://checkout.stripe.com/c/pay/cs_test_{idx}"

    monkeypatch.setattr(
        payments_service, "_create_stripe_session", fake_create_stripe_session
    )
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "stripe@example.com")
            resp = await client.post(
                "/api/v1/payment/orders",
                json={
                    "productId": "gems_700",
                    "clientRequestId": "stripe-req-1",
                    "returnUrl": "http://localhost:5173/my/paywall",
                    "failUrl": "http://localhost:5173/my/paywall?failed=1",
                },
            )
            assert resp.status_code == 200, resp.text
            order = resp.json()
            assert order["payChannel"] == "stripe" and order["isMock"] is False
            assert order["checkoutUrl"] == "https://checkout.stripe.com/c/pay/cs_test_1"
            order_id = order["orderId"]
            assert len(calls) == 1
            assert calls[0]["product"] == "gems_700"
            assert f"orderId={order_id}" in calls[0]["success_url"]
            assert "status=success" in calls[0]["success_url"]

            mock_attempt = await client.post(
                f"/api/v1/payment/orders/{order_id}/mock-complete"
            )
            assert mock_attempt.status_code == 400
            assert mock_attempt.json()["error"]["code"] == "mock_payment_unavailable"

            # Webhook without signature fails
            bad = await client.post(
                "/api/v1/webhooks/stripe",
                content=b"{}",
                headers={"Stripe-Signature": "t=1,v1=bad"},
            )
            assert bad.status_code == 400
            assert bad.json()["error"]["code"] == "invalid_signature"

            payload = json.dumps(
                {
                    "id": "evt_1",
                    "type": "checkout.session.completed",
                    "data": {
                        "object": {
                            "id": "cs_test_1",
                            "payment_status": "paid",
                            "metadata": {"orderId": order_id},
                        }
                    },
                }
            ).encode()
            good = await client.post(
                "/api/v1/webhooks/stripe",
                content=payload,
                headers={
                    "Stripe-Signature": sign_stripe(payload, "whsec_test_123"),
                    "Content-Type": "application/json",
                },
            )
            assert good.status_code == 200, good.text
            assert good.json() == {"received": True, "processed": True}

            me = (await client.get("/api/v1/me")).json()
            assert me["redGems"] == 100 + 800
            order_now = (await client.get(f"/api/v1/payment/orders/{order_id}")).json()
            assert order_now["status"] == "delivered"

            # Replaying the same event id is ignored
            dup = await client.post(
                "/api/v1/webhooks/stripe",
                content=payload,
                headers={"Stripe-Signature": sign_stripe(payload, "whsec_test_123")},
            )
            assert dup.json() == {"received": True, "duplicate": True}
            assert (await client.get("/api/v1/me")).json()["redGems"] == 900

            # Expired checkout closes a pending order
            resp2 = await client.post(
                "/api/v1/payment/orders",
                json={"productId": "gems_100", "clientRequestId": "stripe-req-2"},
            )
            order2 = resp2.json()
            expired_payload = json.dumps(
                {
                    "id": "evt_2",
                    "type": "checkout.session.expired",
                    "data": {"object": {"id": "cs_test_2", "metadata": {"orderId": order2["orderId"]}}},
                }
            ).encode()
            expired = await client.post(
                "/api/v1/webhooks/stripe",
                content=expired_payload,
                headers={"Stripe-Signature": sign_stripe(expired_payload, "whsec_test_123")},
            )
            assert expired.status_code == 200
            status2 = (await client.get(f"/api/v1/payment/orders/{order2['orderId']}")).json()
            assert status2["status"] == "closed"
    monkeypatch.undo()


async def test_stripe_subscription_webhook(tmp_path: Path, monkeypatch) -> None:
    settings = make_settings(
        tmp_path,
        stripe_secret_key="sk_test_123",
        stripe_webhook_secret="whsec_test_123",
    )
    app = create_app(settings)

    async def fake_session(settings_, *, order_id, user_id, product, success_url, cancel_url):
        return "cs_sub_1", "https://checkout.stripe.com/c/pay/cs_sub_1"

    monkeypatch.setattr(payments_service, "_create_stripe_session", fake_session)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "stripesub@example.com")
            order = (
                await client.post(
                    "/api/v1/payment/orders",
                    json={"productId": "ultra_monthly", "clientRequestId": "sub-stripe"},
                )
            ).json()
            payload = json.dumps(
                {
                    "id": "evt_sub_1",
                    "type": "checkout.session.completed",
                    "data": {
                        "object": {
                            "id": "cs_sub_1",
                            "payment_status": "paid",
                            "metadata": {"orderId": order["orderId"]},
                        }
                    },
                }
            ).encode()
            resp = await client.post(
                "/api/v1/webhooks/stripe",
                content=payload,
                headers={"Stripe-Signature": sign_stripe(payload, "whsec_test_123")},
            )
            assert resp.status_code == 200
            me = (await client.get("/api/v1/me")).json()
            assert me["membership"]["tier"] == "ultra"
            assert me["membership"]["billingCycle"] == "monthly"
            assert me["redGems"] == 100 + 1500
    monkeypatch.undo()
