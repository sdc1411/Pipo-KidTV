"""Regression tests for Wave 3 upgrades: Spaced Repetition, per-child & app analytics, daily report, and bot parity."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.quiz.engine import generate_quiz_pack
from app.timeutil import now_local, today_str


class _DummyBot:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_message(self, text: str, reply_markup: dict | None = None) -> bool:
        self.sent.append(text)
        return True

    async def stop(self) -> None:
        return None


class _DummyHttp:
    async def post(self, url: str, json: dict) -> None:
        return None


def test_spaced_repetition_prioritizes_recently_wrong_questions(
    auth_client: TestClient, app_instance
) -> None:
    db = app_instance.state.db
    auth_client.portal.call(db.execute, "DELETE FROM questions")
    q_ids: list[str] = []
    for i in range(10):
        r = auth_client.post(
            "/api/questions",
            json={
                "subject_id": "geo",
                "grade_group": "Lớp 4",
                "topic": f"Chủ đề {i}",
                "prompt": f"Câu hỏi địa lý số {i}?",
                "options": ["A", "B", "C", "D"],
                "answer_index": 0,
                "explain": "Giải thích.",
            },
        )
        assert r.status_code == 201
        q_ids.append(r.json()["id"])

    target_wrong = q_ids[7]
    ts = now_local().isoformat(timespec="seconds")
    auth_client.portal.call(
        db.execute,
        """
        INSERT INTO quiz_attempts (id, child_id, subject_id, topic, question_id, is_correct, created_at)
        VALUES ('att_sr_1', 'na', 'geo', 'Chủ đề 7', ?, 0, ?)
        """,
        (target_wrong, ts),
    )
    auth_client.patch("/api/profiles/na", json={"subject_weights": {"geo": 100}})

    async def pick_one() -> list[dict]:
        return await generate_quiz_pack(db, "na", count=1)

    for _ in range(5):
        pack = auth_client.portal.call(pick_one)
        assert pack[0]["id"] == target_wrong


def test_per_child_analytics_and_app_usage_tracking(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    # Send heartbeats with per-app watch deltas for Bé Na and Anh Minh
    auth_client.post(
        "/api/tv/heartbeat",
        headers=tv_headers,
        json={
            "mode": "watch",
            "active_child_id": "na",
            "active_app_package": "com.google.android.youtube.tv",
            "active_app_label": "YouTube",
            "used_delta_sec": 300,
            "app_delta_sec": 300,
            "session_remaining_sec": 900,
        },
    )
    auth_client.post(
        "/api/tv/heartbeat",
        headers=tv_headers,
        json={
            "mode": "watch",
            "active_child_id": "minh",
            "active_app_package": "com.fptplay.activity",
            "active_app_label": "FPT Play",
            "used_delta_sec": 180,
            "app_delta_sec": 180,
            "session_remaining_sec": 900,
        },
    )

    auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={
            "child_id": "na",
            "results": [
                {"question_id": "q1", "subject_id": "math", "topic": "Phân số", "is_correct": False},
                {"question_id": "q2", "subject_id": "math", "topic": "Cộng", "is_correct": True},
            ],
        },
    )
    auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={
            "child_id": "minh",
            "results": [
                {"question_id": "q3", "subject_id": "eng", "topic": "Passive", "is_correct": False},
            ],
        },
    )

    all_sum = auth_client.get("/api/analytics/summary?days=7").json()
    assert all_sum["total_attempts"] == 3
    assert len(all_sum["by_child_quiz"]) == 2
    assert {a["app_label"] for a in all_sum["app_usage"]} == {"YouTube", "FPT Play"}

    na_sum = auth_client.get("/api/analytics/summary?days=14&child_id=na").json()
    assert na_sum["days"] == 14
    assert na_sum["child_id"] == "na"
    assert na_sum["total_attempts"] == 2
    assert na_sum["total_correct"] == 1
    assert [t["topic"] for t in na_sum["weakest_topics"]] == ["Phân số"]
    assert [a["app_label"] for a in na_sum["app_usage"]] == ["YouTube"]
    assert na_sum["app_usage"][0]["used_minutes"] == 5


def test_daily_report_endpoint_and_worker_runs_once(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    bot = _DummyBot()
    app_instance.state.telegram = bot

    # Settings validation & persistence
    bad = auth_client.patch("/api/system/settings", json={"daily_report_time": "99:99"})
    assert bad.status_code == 400
    ok = auth_client.patch(
        "/api/system/settings",
        json={"daily_report_enabled": True, "daily_report_time": "00:00", "tts_read_explain": False},
    )
    assert ok.status_code == 200
    assert ok.json()["daily_report_enabled"] is True
    assert ok.json()["daily_report_time"] == "00:00"
    assert ok.json()["tts_read_explain"] is False

    boot = auth_client.get("/api/tv/bootstrap", headers=tv_headers).json()
    assert boot["settings"]["tts_read_explain"] is False

    # Worker sends once today and skips repeat checks
    sent1 = auth_client.portal.call(app_instance.state.daily_report._check_once)
    sent2 = auth_client.portal.call(app_instance.state.daily_report._check_once)
    assert sent1 is True
    assert sent2 is False

    # Manual trigger always sends
    manual = auth_client.post("/api/analytics/send-daily-report")
    assert manual.status_code == 200
    assert f"TỔNG KẾT PIPO KIDTV ({today_str()})" in manual.json()["report"]
    assert "Bé Na" in manual.json()["report"]


def test_telegram_and_zalo_bot_parity_commands(
    auth_client: TestClient, app_instance, tv_headers: dict[str, str]
) -> None:
    tg = app_instance.state.telegram
    tg_bot = _DummyBot()
    tg.send_message = tg_bot.send_message  # type: ignore[method-assign]
    dummy = _DummyHttp()

    auth_client.portal.call(
        tg._handle_update,
        {"update_id": 1, "message": {"chat": {"id": "1"}, "text": "/help"}},
        {"1"},
        dummy,
        "tok",
    )
    assert "/baocao" in tg_bot.sent[-1]

    auth_client.portal.call(
        tg._handle_update,
        {"update_id": 2, "message": {"chat": {"id": "1"}, "text": "/report"}},
        {"1"},
        dummy,
        "tok",
    )
    assert "TỔNG KẾT PIPO KIDTV" in tg_bot.sent[-1]

    # Add bonus minutes via /them
    auth_client.portal.call(
        tg._handle_update,
        {"update_id": 3, "message": {"chat": {"id": "1"}, "text": '/them "Bé Na" 10'}},
        {"1"},
        dummy,
        "tok",
    )
    assert "Đã cộng +10 phút cho Bé Na" in tg_bot.sent[-1]

    # Approve without explicit minutes uses requested_minutes
    rid = auth_client.post(
        "/api/tv/overtime-request",
        headers=tv_headers,
        json={"child_id": "na", "requested_minutes": 12, "reason": "Xem nốt"},
    ).json()["id"]
    auth_client.portal.call(
        tg._handle_update,
        {"update_id": 4, "message": {"chat": {"id": "1"}, "text": f"/duyet {rid}"}},
        {"1"},
        dummy,
        "tok",
    )
    assert "Đã duyệt +12 phút" in tg_bot.sent[-1]

    # Deny via /tuchoi
    rid2 = auth_client.post(
        "/api/tv/overtime-request",
        headers=tv_headers,
        json={"child_id": "na", "requested_minutes": 10, "reason": "Xin thêm"},
    ).json()["id"]
    auth_client.portal.call(
        tg._handle_update,
        {"update_id": 5, "message": {"chat": {"id": "1"}, "text": f"/tuchoi {rid2}"}},
        {"1"},
        dummy,
        "tok",
    )
    assert "Đã từ chối yêu cầu" in tg_bot.sent[-1]

    # Zalo /baocao
    zalo = app_instance.state.zalo
    zalo_replies: list[str] = []

    class _CapHttp:
        async def post(self, url: str, json: dict) -> None:
            zalo_replies.append(str(json.get("text", "")))

    asyncio.run(
        zalo._handle_update(
            {"message": {"message_id": "zr1", "chat": {"id": "2"}, "text": "/baocao"}},
            {"2"},
            _CapHttp(),  # type: ignore[arg-type]
            "tok",
        )
    )
    assert "TỔNG KẾT PIPO KIDTV" in zalo_replies[-1]
