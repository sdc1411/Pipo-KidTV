"""The TV token travels in a header only and can be replaced from the CLI."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.cli import _run
from app.config import Settings
from app.db.database import Database


def test_token_in_the_url_is_refused(client: TestClient, tv_headers: dict[str, str]) -> None:
    token = tv_headers["X-TV-Token"]
    assert client.get("/api/tv/bootstrap", headers=tv_headers).status_code == 200
    assert client.get(f"/api/tv/bootstrap?token={token}").status_code == 401
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"/ws/tv?token={token}"):
        pass
    with client.websocket_connect("/ws/tv", headers=tv_headers) as ws:
        ws.send_json({"event": "ping"})
        assert ws.receive_json()["event"] == "pong"


def test_rotate_replaces_the_token_without_printing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PIPO_KIDTV_DB_PATH", str(tmp_path / "kid.db"))
    monkeypatch.setenv("PIPO_KIDTV_TV_TOKEN", "")

    async def read_token() -> str:
        db = Database(Settings())
        await db.connect()
        token = await db.get_setting("tv_token")
        await db.close()
        return token

    before = asyncio.run(read_token())
    assert asyncio.run(_run(argparse.Namespace(command="rotate-tv-token"))) == 0
    after = asyncio.run(read_token())
    assert len(after) == 48 and after != before
    assert after not in capsys.readouterr().out
