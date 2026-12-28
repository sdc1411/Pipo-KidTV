from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def app_instance(tmp_path: Path):
    cfg = Settings(
        db_path=tmp_path / "test_kidtv.db",
        media_dir=tmp_path / "media",
        static_dir=tmp_path / "no_static",
        apk_dir=tmp_path / "releases",
        initial_admin_password="test-password-123",
        initial_parent_pin="1234",
        tv_token="test-tv-token-xyz",
        enable_background_workers=False,
    )
    return create_app(cfg)


@pytest.fixture()
def client(app_instance):
    with TestClient(app_instance) as c:
        yield c


@pytest.fixture()
def auth_client(client: TestClient):
    resp = client.post("/api/auth/login", json={"password": "test-password-123"})
    assert resp.status_code == 200, resp.text
    return client


@pytest.fixture()
def tv_headers() -> dict[str, str]:
    return {"X-TV-Token": "test-tv-token-xyz"}
