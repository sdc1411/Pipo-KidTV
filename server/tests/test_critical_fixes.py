"""Regression tests for the critical findings of the December 2026 audit."""

from __future__ import annotations

import asyncio
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.services import decide_overtime_request
from app.timeutil import now_local, today_str

QUIZ_OK = [{"question_id": f"q{i}", "subject_id": "math", "is_correct": True} for i in range(5)]


def _profile(client: TestClient, child_id: str) -> dict:
    return next(p for p in client.get("/api/profiles").json()["profiles"] if p["id"] == child_id)


def _complete_quiz(client: TestClient, headers: dict[str, str], child_id: str) -> dict:
    r = client.post("/api/tv/quiz/complete", headers=headers, json={"child_id": child_id, "results": QUIZ_OK})
    assert r.status_code == 200, r.text
    return r.json()


def _report(client: TestClient, headers: dict[str, str], report_id: str, seconds: int, **extra: str) -> dict:
    body = {"report_id": report_id, "child_id": "na", "date": today_str(), "seconds": seconds, **extra}
    r = client.post("/api/tv/usage", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


class _RecordingBot:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.sent: list[str] = []

    async def send_message(self, text: str, reply_markup: dict | None = None) -> bool:
        await asyncio.sleep(self.delay)
        self.sent.append(text)
        return True

    async def notify_overtime_request(self, req: dict) -> None:
        await self.send_message(req["id"])

    async def stop(self) -> None:
        return None


# --- Overtime ---------------------------------------------------------------


def test_concurrent_approvals_grant_once(auth_client: TestClient, app_instance, tv_headers) -> None:
    rid = auth_client.post(
        "/api/tv/overtime-request", headers=tv_headers, json={"child_id": "na", "requested_minutes": 10}
    ).json()["id"]

    async def approve_twice() -> list:
        return await asyncio.gather(
            decide_overtime_request(app_instance.state, rid, "approve"),
            decide_overtime_request(app_instance.state, rid, "approve"),
            return_exceptions=True,
        )

    results = auth_client.portal.call(approve_twice)
    assert sum(isinstance(r, dict) for r in results) == 1
    assert sum(isinstance(r, ValueError) for r in results) == 1
    assert _profile(auth_client, "na")["today_bonus_min"] == 10


def test_tv_can_poll_missed_overtime_decision(auth_client: TestClient, tv_headers) -> None:
    rid = auth_client.post(
        "/api/tv/overtime-request", headers=tv_headers, json={"child_id": "na", "requested_minutes": 10}
    ).json()["id"]
    url = f"/api/tv/overtime-request/{rid}"
    assert auth_client.get(url).status_code == 401
    assert auth_client.get(url, headers=tv_headers).json()["status"] == "pending"

    auth_client.post(f"/api/overtime/{rid}/decide", json={"decision": "approve", "approved_minutes": 7})
    decided = auth_client.get(url, headers=tv_headers).json()
    assert (decided["status"], decided["approved_minutes"], decided["child_id"]) == ("approved", 7, "na")
    assert auth_client.get("/api/tv/overtime-request/nope", headers=tv_headers).status_code == 404


# --- PINs -------------------------------------------------------------------


def test_child_pin_must_be_enterable_on_tv(auth_client: TestClient) -> None:
    def patch(**body):
        return auth_client.patch("/api/profiles/na", json=body)

    for bad in ("12", "12a4", "1234567"):
        assert patch(child_pin_enabled=True, child_pin=bad).status_code in (400, 422), bad
    assert patch(child_pin_enabled=True, child_pin="123456").status_code == 200
    # PIN already enabled: changing only the PIN is checked too
    assert patch(child_pin="12").status_code == 400
    # A leftover short PIN must not block saves while the feature is off
    off = patch(child_pin_enabled=False, child_pin="12")
    assert off.status_code == 200
    assert off.json()["child_pin"] == ""


def test_tv_learns_parent_pin_length(auth_client: TestClient, app_instance, tv_headers) -> None:
    def length() -> int:
        return auth_client.get("/api/tv/bootstrap", headers=tv_headers).json()["settings"]["parent_pin_length"]

    assert length() == 4
    auth_client.patch("/api/system/settings", json={"new_parent_pin": "567890"})
    assert length() == 6

    # Database from an older version: unknown until the PIN is entered correctly once
    auth_client.portal.call(app_instance.state.db.set_setting, "parent_pin_length", "0")
    assert length() == 0
    auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "1111"})
    assert length() == 0
    auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "567890"})
    assert length() == 6


# --- Unlock mode and quota --------------------------------------------------


def test_daily_mode_needs_only_one_quiz_per_day(auth_client: TestClient, app_instance, tv_headers) -> None:
    def unlock(child: str):
        return auth_client.post("/api/tv/unlock-direct", headers=tv_headers, json={"child_id": child})

    assert unlock("minh").status_code == 400
    _complete_quiz(auth_client, tv_headers, "minh")
    again = unlock("minh")
    assert again.status_code == 200
    assert again.json()["granted_seconds"] > 0

    # Session mode still asks for a quiz every time
    _complete_quiz(auth_client, tv_headers, "na")
    assert unlock("na").status_code == 400

    # Yesterday's quiz does not count
    yesterday = (now_local() - timedelta(days=1)).isoformat(timespec="seconds")
    auth_client.portal.call(app_instance.state.db.execute, "UPDATE quiz_attempts SET created_at = ?", (yesterday,))
    assert unlock("minh").status_code == 400


def test_quiz_after_quota_is_not_an_unlock(auth_client: TestClient, app_instance, tv_headers) -> None:
    bot = _RecordingBot()
    app_instance.state.telegram = bot
    _report(auth_client, tv_headers, "report-all-used", 86400)

    done = _complete_quiz(auth_client, tv_headers, "na")
    assert done["granted_seconds"] == 0
    assert done["out_of_quota"] is True
    assert done["stars_earned"] == 25
    assert auth_client.get("/api/control/live").json()["mode"] == "timeout"
    assert bot.sent == []


def test_stopping_early_saves_minutes_but_needs_a_new_quiz(auth_client: TestClient, tv_headers) -> None:
    """60 min/day, 30 min/session: stop after 15, then a full session, then the last 15."""
    auth_client.patch(
        "/api/profiles/na",
        json={"weekday_limit_min": 60, "weekend_limit_min": 60, "session_duration_min": 30},
    )
    assert _complete_quiz(auth_client, tv_headers, "na")["granted_seconds"] == 1800
    assert _report(auth_client, tv_headers, "stop-early-1", 900)["remaining_daily_sec"] == 2700
    again = auth_client.post("/api/tv/unlock-direct", headers=tv_headers, json={"child_id": "na"})
    assert again.status_code == 400
    assert _complete_quiz(auth_client, tv_headers, "na")["granted_seconds"] == 1800
    _report(auth_client, tv_headers, "stop-early-2", 1800)
    assert _complete_quiz(auth_client, tv_headers, "na")["granted_seconds"] == 900


def test_usage_report_is_idempotent_and_dated(auth_client: TestClient, tv_headers) -> None:
    first = _report(auth_client, tv_headers, "report-0001", 600)
    assert _report(auth_client, tv_headers, "report-0001", 600) == first
    assert _profile(auth_client, "na")["today_used_seconds"] == 600

    # Time watched offline yesterday is billed to yesterday...
    yesterday = (now_local() - timedelta(days=1)).strftime("%Y-%m-%d")
    _report(auth_client, tv_headers, "report-0002", 300, date=yesterday)
    assert _profile(auth_client, "na")["today_used_seconds"] == 600
    # ...but a wrong TV clock cannot hide time
    _report(auth_client, tv_headers, "report-0003", 60, date="1970-01-01")
    _report(auth_client, tv_headers, "report-0004", 60, date="2999-01-01")
    assert _profile(auth_client, "na")["today_used_seconds"] == 720

    assert _report(auth_client, tv_headers, "report-0005", 60, child_id="ghost")["ok"] is True


# --- Slow notifications -----------------------------------------------------


def test_slow_bots_do_not_delay_the_tv(auth_client: TestClient, app_instance, tv_headers) -> None:
    telegram, zalo = _RecordingBot(0.8), _RecordingBot(0.8)
    app_instance.state.telegram, app_instance.state.zalo = telegram, zalo

    start = time.monotonic()
    _complete_quiz(auth_client, tv_headers, "na")
    r = auth_client.post(
        "/api/tv/overtime-request", headers=tv_headers, json={"child_id": "na", "requested_minutes": 10}
    )
    assert r.status_code == 201
    assert time.monotonic() - start < 0.8

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not (len(telegram.sent) == len(zalo.sent) == 2):
        time.sleep(0.05)
    assert len(telegram.sent) == len(zalo.sent) == 2


# --- Security ---------------------------------------------------------------


class _DummyHttp:
    async def post(self, url: str, json: dict) -> None:
        return None


@pytest.mark.parametrize("worker_name", ["telegram", "zalo"])
def test_bots_ignore_everyone_when_allow_list_is_empty(
    auth_client: TestClient, app_instance, tv_headers, worker_name: str
) -> None:
    worker = getattr(app_instance.state, worker_name)
    commands: list[str] = []

    async def record(event: str, payload: dict, **kwargs) -> int:
        commands.append(payload.get("command", event))
        return 1

    app_instance.state.hub.broadcast_to_tv = record
    upd = {"update_id": 1, "message": {"message_id": "m1", "chat": {"id": 666}, "text": "/adult"}}

    auth_client.portal.call(worker._handle_update, upd, set(), _DummyHttp(), "tok")
    auth_client.portal.call(worker._handle_update, upd, {"111"}, _DummyHttp(), "tok")
    assert commands == []
    auth_client.portal.call(worker._handle_update, upd, {"666"}, _DummyHttp(), "tok")
    assert commands == ["adult_mode"]


def test_telegram_buttons_ignored_when_allow_list_is_empty(
    auth_client: TestClient, app_instance, tv_headers
) -> None:
    rid = auth_client.post(
        "/api/tv/overtime-request", headers=tv_headers, json={"child_id": "na", "requested_minutes": 10}
    ).json()["id"]
    upd = {
        "callback_query": {"id": "cb", "message": {"chat": {"id": 666}}, "data": f"ot:approve:{rid}:10"}
    }
    auth_client.portal.call(app_instance.state.telegram._handle_update, upd, set(), _DummyHttp(), "tok")
    assert _profile(auth_client, "na")["today_bonus_min"] == 0


def _login_codes(client: TestClient, forwarded) -> list[int]:
    return [
        client.post(
            "/api/auth/login", json={"password": "bad"}, headers={"X-Forwarded-For": forwarded(i)}
        ).status_code
        for i in range(12)
    ]


def test_login_limit_cannot_be_bypassed_with_forwarded_header(client: TestClient) -> None:
    assert _login_codes(client, lambda i: f"10.9.8.{i}")[-2:] == [429, 429]


def test_login_limit_behind_trusted_proxy(app_instance) -> None:
    """Same setup as pipo-kidtv.service: the proxy appends the real address after a forged one."""
    proxied = ProxyHeadersMiddleware(app_instance, trusted_hosts="127.0.0.1")
    with TestClient(proxied, client=("127.0.0.1", 50000)) as c:
        assert _login_codes(c, lambda i: f"10.9.8.{i}, 203.0.113.9")[-2:] == [429, 429]
        # Another real visitor is not locked out
        assert _login_codes(c, lambda i: "203.0.113.77")[0] == 401
