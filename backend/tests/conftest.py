from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "env": "test",
        "debug": True,
        "data_dir": tmp_path / "data",
        "database_path": tmp_path / "data" / "test.db",
        "uploads_dir": tmp_path / "data" / "uploads",
        "requests_dir": tmp_path / "data" / "requests",
        "dev_show_otp": True,
        "otp_resend_cooldown_seconds": 0,
        "trust_proxy_mode": "none",
        "google_client_id": "",
        "google_client_secret": "",
        "apple_client_id": "",
        "apple_team_id": "",
        "apple_key_id": "",
        "apple_private_key": "",
        "apple_private_key_path": "",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
async def app(settings: Settings):
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
