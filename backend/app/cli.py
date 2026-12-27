from __future__ import annotations

import argparse
import asyncio

from app.config import get_settings
from app.db.database import Database
from app.db.migrate import run_migrations
from app.services.characters_seed import seed_characters
from app.services.config import seed_default_config
from app.services.engagement_seed import seed_engagement
from app.services.products_seed import seed_products


async def _init_database(seed: bool = True) -> None:
    settings = get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_uploads_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_requests_dir.mkdir(parents=True, exist_ok=True)

    applied = await run_migrations(settings)
    print(f"Applied migrations: {applied or 'none (up to date)'}")

    if seed:
        database = Database(settings)
        try:
            async with database.session_factory() as session:
                await seed_default_config(session)
                await session.commit()
                await seed_characters(session, settings)
                await seed_products(session)
                await seed_engagement(session)
            print("Seeded default config, sample characters, products and survey (idempotent).")
        finally:
            await database.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="joiara backend CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db", help="Run migrations and seed default config")
    p_init.add_argument("--no-seed", action="store_true", help="Skip seeding config")

    sub.add_parser("seed", help="Seed default config")

    args = parser.parse_args()
    if args.command == "init-db":
        asyncio.run(_init_database(seed=not args.no_seed))
    elif args.command == "seed":
        asyncio.run(_init_database(seed=True))


if __name__ == "__main__":
    main()
