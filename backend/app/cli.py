from __future__ import annotations

import argparse
import asyncio
import shutil
from datetime import timedelta

from sqlalchemy import text

from app.config import get_settings
from app.core.timeutil import iso, utcnow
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


async def prune_llm_logs(days: int, settings=None) -> int:
    settings = settings or get_settings()
    cutoff = iso(utcnow() - timedelta(days=days))
    database = Database(settings)
    removed = 0
    try:
        async with database.session_factory() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT request_id, request_file FROM llm_requests "
                        "WHERE created_at < :cutoff"
                    ),
                    {"cutoff": cutoff},
                )
            ).mappings().all()
            for row in rows:
                request_path = settings.resolved_requests_dir / row["request_file"]
                request_dir = request_path.parent
                try:
                    request_dir.resolve().relative_to(settings.resolved_requests_dir.resolve())
                    if request_dir.exists():
                        shutil.rmtree(request_dir)
                except (ValueError, OSError):
                    pass
                await session.execute(
                    text("DELETE FROM llm_requests WHERE request_id=:rid"),
                    {"rid": row["request_id"]},
                )
                removed += 1
            await session.commit()
    finally:
        await database.dispose()
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="joiara backend CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db", help="Run migrations and seed default data")
    p_init.add_argument("--no-seed", action="store_true", help="Skip seeding")

    sub.add_parser("seed", help="Seed default config, characters, products and survey")

    p_prune = sub.add_parser(
        "prune-llm-logs", help="Delete LLM metadata rows and raw files older than N days"
    )
    p_prune.add_argument("--days", type=int, default=90)

    args = parser.parse_args()
    if args.command == "init-db":
        asyncio.run(_init_database(seed=not args.no_seed))
    elif args.command == "seed":
        asyncio.run(_init_database(seed=True))
    elif args.command == "prune-llm-logs":
        if args.days < 0:
            raise SystemExit("--days must be >= 0")
        removed = asyncio.run(prune_llm_logs(args.days))
        print(f"Removed {removed} LLM request log(s) older than {args.days} day(s).")


if __name__ == "__main__":
    main()
