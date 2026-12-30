"""Regression tests for the December 2026 audit fixes."""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import zipfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.api import control_tv
from app.licensing import generate_temp_password
from app.quiz import exam_importer
from app.quiz.ai_generator import generate_questions_with_ai
from app.quiz.ai_providers import AiCallResult
from app.quiz.engine import record_quiz_completion


def _stars(client: TestClient) -> int:
    row = client.portal.call(
        client.app.state.db.fetch_one, "SELECT stars FROM child_profiles WHERE id = 'na'"
    )
    return int(row["stars"])


def test_failed_transaction_keeps_other_requests_writes(client: TestClient) -> None:
    db = client.app.state.db

    async def scenario() -> None:
        # Another request has written, but has not committed yet.
        await db.conn.execute("UPDATE child_profiles SET stars = 77 WHERE id = 'na'")
        with pytest.raises(RuntimeError):
            async with db.transaction() as tx:
                await tx.execute("UPDATE child_profiles SET streak = 99 WHERE id = 'na'")
                raise RuntimeError("boom")

    client.portal.call(scenario)
    row = client.portal.call(db.fetch_one, "SELECT stars, streak FROM child_profiles WHERE id = 'na'")
    assert row["stars"] == 77
    assert row["streak"] != 99


def test_quiz_stars_add_to_the_current_balance(client: TestClient) -> None:
    db = client.app.state.db
    client.portal.call(db.execute, "UPDATE child_profiles SET stars = 100 WHERE id = 'na'")
    real_fetch = db.fetch_one
    spent = False

    async def fetch_then_spend(sql: str, params: tuple = ()):
        nonlocal spent
        row = await real_fetch(sql, params)
        if not spent and "FROM child_profiles" in sql:
            spent = True  # A gift is redeemed right after the profile was read
            await db.execute("UPDATE child_profiles SET stars = stars - 50 WHERE id = 'na'")
        return row

    results = [
        {"question_id": f"q{i}", "subject_id": "math", "topic": "", "is_correct": True} for i in range(5)
    ]

    async def run() -> dict:
        with patch.object(db, "fetch_one", fetch_then_spend):
            return await record_quiz_completion(db, "na", results, grant_session=False, base_goal=5)

    assert client.portal.call(run)["total_stars"] == 75
    assert _stars(client) == 75


def test_star_adjust_retries_when_the_balance_changed(auth_client: TestClient) -> None:
    db = auth_client.app.state.db
    auth_client.portal.call(db.execute, "UPDATE child_profiles SET stars = 100 WHERE id = 'na'")
    real_fetch = db.fetch_one
    spent = False

    async def fetch_then_spend(sql: str, params: tuple = ()):
        nonlocal spent
        row = await real_fetch(sql, params)
        if not spent and "SELECT id, name, stars FROM child_profiles" in sql:
            spent = True
            await db.execute("UPDATE child_profiles SET stars = stars - 50 WHERE id = 'na'")
        return row

    with patch.object(db, "fetch_one", fetch_then_spend):
        resp = auth_client.post("/api/rewards/stars/adjust", json={"child_id": "na", "delta": 10})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["stars"], resp.json()["delta"]) == (60, 10)
    assert _stars(auth_client) == 60


def _restore(client: TestClient, raw: bytes):
    return client.post("/api/system/restore", files={"file": ("x.db", raw, "application/octet-stream")})


def test_restore_of_unusable_database_keeps_the_live_one(auth_client: TestClient, tmp_path) -> None:
    db = auth_client.app.state.db
    auth_client.portal.call(db.execute, "UPDATE child_profiles SET stars = 33 WHERE id = 'na'")
    # All required tables exist, but without the columns the app needs.
    broken = tmp_path / "broken.db"
    tables = [
        r["name"]
        for r in auth_client.portal.call(
            db.fetch_all,
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'",
        )
    ]
    con = sqlite3.connect(broken)
    for name in tables:
        con.execute(f"CREATE TABLE {name} (only_col TEXT)")
    con.commit()
    con.close()

    assert _restore(auth_client, broken.read_bytes()).status_code == 400
    assert _stars(auth_client) == 33


def test_restore_rolls_back_when_the_new_file_fails_to_open(auth_client: TestClient) -> None:
    db = auth_client.app.state.db
    auth_client.portal.call(db.execute, "UPDATE child_profiles SET stars = 33 WHERE id = 'na'")
    backup = auth_client.get("/api/system/backup").content
    auth_client.portal.call(db.execute, "UPDATE child_profiles SET stars = 44 WHERE id = 'na'")
    real_connect = db.connect
    calls = 0

    async def flaky_connect() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sqlite3.DatabaseError("cannot open")
        await real_connect()

    with patch.object(db, "connect", flaky_connect):
        assert _restore(auth_client, backup).status_code == 500
    assert _stars(auth_client) == 44


def test_temp_password_is_not_guessable() -> None:
    made = {generate_temp_password() for _ in range(200)}
    assert len(made) == 200
    assert all(len(p) == 13 for p in made)


def test_app_version_needs_a_token_and_hashes_once(
    client: TestClient, tv_headers: dict[str, str]
) -> None:
    apk = client.app.state.settings.apk_dir / "pipo-kidtv-tv.apk"
    apk.parent.mkdir(parents=True, exist_ok=True)
    apk.write_bytes(b"first")
    assert client.get("/api/tv/app-version").status_code == 401
    first = client.get("/api/tv/app-version", headers=tv_headers).json()["apk_sha256"]
    with patch.object(control_tv.asyncio, "to_thread", side_effect=AssertionError("hashed again")):
        assert client.get("/api/tv/app-version", headers=tv_headers).json()["apk_sha256"] == first
    apk.write_bytes(b"second version")
    assert client.get("/api/tv/app-version", headers=tv_headers).json()["apk_sha256"] != first


def test_docx_that_unpacks_too_big_is_rejected(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(exam_importer, "MAX_DOCX_UNPACKED_BYTES", 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", " " * 5000)
    with pytest.raises(ValueError, match="quá lớn"):
        exam_importer.extract_docx_content(buf.getvalue(), tmp_path)


def test_ai_questions_without_a_valid_answer_are_dropped() -> None:
    base = {"topic": "t", "options": ["a", "b", "c", "d"], "explain": ""}
    items = [
        {**base, "prompt": "good", "answer_index": 3},
        {**base, "prompt": "text index", "answer_index": "2"},
        {**base, "prompt": "missing"},
        {**base, "prompt": "out of range", "answer_index": 4},
        {**base, "prompt": "not a number", "answer_index": "D"},
        {**base, "prompt": "blank option", "answer_index": 0, "options": ["a", "", "c", "d"]},
    ]
    reply = AiCallResult(
        text=json.dumps(items), model_used="m", input_tokens=1, output_tokens=1, cost_usd=0, cost_vnd=0
    )

    async def fake_call(**_kw):
        return reply, {}, []

    with patch("app.quiz.ai_generator.call_with_fallback", fake_call):
        out, _ = asyncio.run(
            generate_questions_with_ai(subject_name="Toán", grade_group="Lớp 4", prompt_text="x", api_key="k")
        )
    assert [(q["prompt"], q["answer_index"]) for q in out] == [("good", 3), ("text index", 2)]


def test_saving_reviewed_ai_questions_does_not_call_ai(auth_client: TestClient) -> None:
    question = {
        "topic": "Cộng", "prompt": "Câu đã duyệt?", "options": ["1", "2", "3", "4"],
        "answer_index": 2, "explain": "", "tts_text": None,
    }
    with patch(
        "app.api.subjects_questions.run_hybrid_ai", side_effect=AssertionError("AI was called")
    ):
        resp = auth_client.post(
            "/api/questions/ai-generate",
            json={"subject_id": "math", "grade_group": "Lớp 4", "prompt": "phép cộng", "save": True,
                  "questions": [question]},
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["saved_count"] == 1
    found = auth_client.get("/api/questions", params={"search": "Câu đã duyệt"}).json()["questions"]
    assert [q["answer_index"] for q in found] == [2]


@pytest.mark.parametrize(
    ("endpoint", "ok"),
    [
        ("https://fcm.googleapis.com/fcm/send/abc", True),
        ("https://web.push.apple.com/abc", True),
        ("https://updates.push.services.mozilla.com/wpush/v2/abc", True),
        ("https://wns2-sg2p.notify.windows.com/w/?token=abc", True),
        ("http://fcm.googleapis.com/abc", False),
        ("https://192.168.1.1/admin", False),
        ("https://fcm.googleapis.com.evil.com/abc", False),
        ("https://192.168.1.1/.googleapis.com", False),
    ],
)
def test_push_only_accepts_known_services(auth_client: TestClient, endpoint: str, ok: bool) -> None:
    resp = auth_client.post("/api/system/push/subscribe", json={"endpoint": endpoint})
    assert resp.status_code == (200 if ok else 422)
