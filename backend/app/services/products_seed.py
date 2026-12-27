from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

GEM_PRODUCTS = [
    {
        "id": "gems_100",
        "name": "Pocket of Gems",
        "title": "100 Gems",
        "description": "A small handful of gems for a few chats.",
        "base_gems": 100,
        "bonus_gems": 0,
        "price_cents": 99,
        "sort": 1,
    },
    {
        "id": "gems_300",
        "name": "Pouch of Gems",
        "title": "300 Gems",
        "description": "300 gems plus a small bonus.",
        "base_gems": 300,
        "bonus_gems": 30,
        "price_cents": 299,
        "original_price_cents": 349,
        "sort": 2,
    },
    {
        "id": "gems_700",
        "name": "Satchel of Gems",
        "title": "700 Gems",
        "description": "A generous stash for longer stories.",
        "base_gems": 700,
        "bonus_gems": 100,
        "price_cents": 499,
        "original_price_cents": 599,
        "sort": 3,
    },
    {
        "id": "gems_1500",
        "name": "Chest of Gems",
        "title": "1,500 Gems",
        "description": "Best value for regular chats.",
        "base_gems": 1500,
        "bonus_gems": 300,
        "price_cents": 999,
        "original_price_cents": 1299,
        "sort": 4,
    },
    {
        "id": "gems_3500",
        "name": "Vault of Gems",
        "title": "3,500 Gems",
        "description": "For the truly story-obsessed.",
        "base_gems": 3500,
        "bonus_gems": 800,
        "price_cents": 1999,
        "original_price_cents": 2499,
        "sort": 5,
    },
]

SUBSCRIPTION_PRODUCTS = [
    {
        "id": "plus_monthly",
        "name": "joiara Plus — Monthly",
        "title": "Plus Monthly",
        "description": "More gems, personas, memory and daily inspiration.",
        "tier": "plus",
        "billing_cycle": "monthly",
        "price_cents": 999,
        "monthly_gem_amount": 500,
        "platform_product_id": "joiara_plus_monthly",
        "sort": 1,
    },
    {
        "id": "plus_yearly",
        "name": "joiara Plus — Yearly",
        "title": "Plus Yearly",
        "description": "Save with a yearly Plus plan.",
        "tier": "plus",
        "billing_cycle": "yearly",
        "price_cents": 9999,
        "original_price_cents": 11988,
        "monthly_gem_amount": 500,
        "platform_product_id": "joiara_plus_yearly",
        "sort": 2,
    },
    {
        "id": "ultra_monthly",
        "name": "joiara Ultra — Monthly",
        "title": "Ultra Monthly",
        "description": "The full joiara experience with everything unlocked.",
        "tier": "ultra",
        "billing_cycle": "monthly",
        "price_cents": 1999,
        "monthly_gem_amount": 1500,
        "platform_product_id": "joiara_ultra_monthly",
        "sort": 3,
    },
    {
        "id": "ultra_yearly",
        "name": "joiara Ultra — Yearly",
        "title": "Ultra Yearly",
        "description": "Best value Ultra with two months free.",
        "tier": "ultra",
        "billing_cycle": "yearly",
        "price_cents": 19999,
        "original_price_cents": 23988,
        "monthly_gem_amount": 1500,
        "platform_product_id": "joiara_ultra_yearly",
        "sort": 4,
    },
]


async def seed_products(session: AsyncSession) -> None:
    for item in GEM_PRODUCTS:
        await session.execute(
            text(
                "INSERT OR IGNORE INTO products ("
                "id, kind, platform, name, title, description, image_url, base_gems, "
                "bonus_gems, price_cents, original_price_cents, currency, active, sort, metadata_json"
                ") VALUES ("
                ":id, 'gems', 'web', :name, :title, :description, '', :base_gems, :bonus_gems, "
                ":price_cents, :original, 'usd', 1, :sort, :meta)"
            ),
            {
                "id": item["id"],
                "name": item["name"],
                "title": item["title"],
                "description": item["description"],
                "base_gems": item["base_gems"],
                "bonus_gems": item["bonus_gems"],
                "price_cents": item["price_cents"],
                "original": item.get("original_price_cents"),
                "sort": item["sort"],
                "meta": json.dumps({"isBestValue": item["id"] == "gems_1500"}),
            },
        )
    for item in SUBSCRIPTION_PRODUCTS:
        await session.execute(
            text(
                "INSERT OR IGNORE INTO products ("
                "id, kind, platform, name, title, description, image_url, price_cents, "
                "original_price_cents, currency, tier, billing_cycle, monthly_gem_amount, "
                "platform_product_id, active, sort, metadata_json"
                ") VALUES ("
                ":id, 'subscription', 'web', :name, :title, :description, '', :price_cents, "
                ":original, 'usd', :tier, :cycle, :monthly_gems, :platform_product_id, 1, :sort, '{}')"
            ),
            {
                "id": item["id"],
                "name": item["name"],
                "title": item["title"],
                "description": item["description"],
                "price_cents": item["price_cents"],
                "original": item.get("original_price_cents"),
                "tier": item["tier"],
                "cycle": item["billing_cycle"],
                "monthly_gems": item["monthly_gem_amount"],
                "platform_product_id": item["platform_product_id"],
                "sort": item["sort"],
            },
        )
    await session.commit()
