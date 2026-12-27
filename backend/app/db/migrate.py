from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import Settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def run_migrations_sqlite(
    db_path: Path,
    schema_path: Path = SCHEMA_PATH,
    migrations_dir: Path = MIGRATIONS_DIR,
) -> list[str]:
    """Apply baseline schema.sql and then any db/migrations/*.sql not yet applied.

    SQLite-only for now. When the project moves to PostgreSQL this function is
    the single place the migration strategy needs to change.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    applied: list[str] = []

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        existing = {
            row[0]
            for row in conn.execute("SELECT name FROM schema_migrations").fetchall()
        }

        files: list[tuple[str, Path]] = [("0001_schema.sql", schema_path)]
        if migrations_dir.is_dir():
            for path in sorted(migrations_dir.glob("*.sql")):
                files.append((path.name, path))

        for name, path in files:
            if name in existing:
                continue
            sql = path.read_text(encoding="utf-8")
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(name, applied_at) VALUES (?, ?)",
                (name, _utcnow_iso()),
            )
            conn.commit()
            applied.append(name)
    finally:
        conn.close()
    return applied


async def run_migrations(settings: Settings) -> list[str]:
    return await asyncio.to_thread(
        run_migrations_sqlite,
        settings.resolved_database_path,
        SCHEMA_PATH,
        MIGRATIONS_DIR,
    )
