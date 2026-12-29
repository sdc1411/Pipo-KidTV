"""Regression tests for the medium-severity findings of the December 2026 audit."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api import subjects_questions
from app.config import Settings
from app.db.database import Database
from app.quiz import ai_providers, exam_importer
from app.quiz.engine import generate_quiz_pack
from app.quiz.importer import parse_questions_payload
from app.security import hash_secret

CSV_HEAD = "MonHoc,Lop,CauHoi,A,B,C,D,DapAnDung\n"


def _login(client: TestClient, password: str) -> dict[str, str]:
    token = client.post("/api/auth/login", json={"password": password}).json()["token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def _question(client: TestClient, prompt: str, **extra) -> dict:
    body = {"subject_id": "geo", "grade_group": "Lớp 4", "topic": "T", "prompt": prompt, "options": list("1234")}
    r = client.post("/api/questions", json={**body, "answer_index": 0, **extra})
    assert r.status_code == 201, r.text
    return r.json()


# --- Sessions -----------------------------------------------------------------


def test_password_change_ends_other_sessions_only(client: TestClient) -> None:
    phone = _login(client, "test-password-123")
    lost_phone = _login(client, "test-password-123")
    r = client.post(
        "/api/auth/change-password",
        headers=phone,
        json={"current_password": "test-password-123", "new_password": "brand-new-password"},
    )
    assert r.status_code == 200
    client.cookies.clear()
    assert client.get("/api/profiles", headers=lost_phone).status_code == 401
    assert client.get("/api/auth/status", headers=lost_phone).json() == {"authenticated": False}
    assert client.get("/api/profiles", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_password_change_keeps_this_browser_logged_in(auth_client: TestClient) -> None:
    auth_client.post(
        "/api/auth/change-password",
        json={"current_password": "test-password-123", "new_password": "brand-new-password"},
    )
    assert auth_client.get("/api/profiles").status_code == 200


def test_open_parent_socket_closes_when_password_is_reset(auth_client: TestClient, app_instance) -> None:
    with auth_client.websocket_connect("/ws/parent") as ws:
        ws.receive_json()
        ws.send_json({"event": "ping"})
        assert ws.receive_json()["event"] == "pong"
        # What `pipo-kidtv-admin reset-password` does, from another process.
        auth_client.portal.call(app_instance.state.db.set_setting, "admin_password_hash", hash_secret("other-one"))
        ws.send_json({"event": "ping"})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401


# --- Apps ---------------------------------------------------------------------


def test_new_child_cannot_open_play_store(auth_client: TestClient, tv_headers) -> None:
    auth_client.post(
        "/api/tv/apps/sync",
        headers=tv_headers,
        json={"apps": [{"package_name": "com.android.tv.settings", "label": "Settings"}]},
    )
    apps = {a["package_name"]: a for a in auth_client.post("/api/profiles", json={"name": "Bí"}).json()["apps"]}
    assert apps["com.android.vending"]["allowed"] is False
    assert apps["com.android.tv.settings"]["is_system_locked"] is True
    assert apps["com.google.android.youtube.tv"]["allowed"] is True


# --- Requests that used to end in a 500 -----------------------------------------


def test_bad_input_is_rejected_cleanly(auth_client: TestClient) -> None:
    unknown = auth_client.post("/api/control/add-minutes", json={"child_id": "ghost", "minutes": 10})
    assert unknown.status_code == 404
    assert auth_client.put("/api/profiles/ghost/apps/com.android.vending", json={"allowed": True}).status_code == 404
    q = _question(auth_client, "Câu để sửa")
    assert auth_client.patch(f"/api/questions/{q['id']}", json={"subject_id": "ghost"}).status_code == 404


def test_null_fields_leave_values_unchanged(auth_client: TestClient) -> None:
    r = auth_client.patch("/api/profiles/na", json={"weekday_limit_min": None, "subject_weights": None, "name": "Na"})
    assert r.status_code == 200, r.text
    assert (r.json()["weekday_limit_min"], r.json()["name"]) == (60, "Na")

    schedule = r.json()["blocked_schedules"][0]
    r = auth_client.patch(f"/api/profiles/schedules/{schedule['id']}", json={"start_hhmm": None, "enabled": None})
    assert r.status_code == 200, r.text
    assert (r.json()["start_hhmm"], r.json()["enabled"]) == (schedule["start_hhmm"], True)

    assert auth_client.patch("/api/subjects/geo", json={"name": None}).json()["name"] == "Địa lý"

    q = _question(auth_client, "Câu có ảnh", image_url="/api/media/x.png")
    r = auth_client.patch(f"/api/questions/{q['id']}", json={"options": None, "prompt": None, "image_url": None})
    assert r.status_code == 200, r.text
    assert (r.json()["options"], r.json()["image_url"]) == (list("1234"), None)


# --- Question bank ----------------------------------------------------------------


def test_questions_are_paged_with_a_real_total(auth_client: TestClient) -> None:
    rows = "".join(f"geo,Lớp 4,Đảo số {i:03d}?,1,2,3,4,A\n" for i in range(230))
    assert auth_client.post("/api/questions/import", json={"content": CSV_HEAD + rows}).json()["inserted"] == 230

    seen: list[str] = []
    for offset in (0, 100, 200):
        page = auth_client.get(
            "/api/questions", params={"search": "đảo SỐ", "limit": 100, "offset": offset}
        ).json()
        assert page["total"] == 230
        seen += [q["prompt"] for q in page["questions"]]
    assert seen == [f"Đảo số {i:03d}?" for i in range(230)]
    assert auth_client.get("/api/questions", params={"search": "đảo%"}).json()["total"] == 0


def test_exam_pack_name_with_slash_can_be_deleted(auth_client: TestClient) -> None:
    _question(auth_client, "Câu trong đề", exam_pack="Đề 1/2")
    r = auth_client.delete(f"/api/questions/exam-packs/{quote('Đề 1/2', safe='')}")
    assert r.json() == {"ok": True, "deleted": 1}


def test_fallback_questions_come_from_the_nearest_grade(auth_client: TestClient, app_instance) -> None:
    db = app_instance.state.db
    auth_client.portal.call(db.execute, "DELETE FROM questions")
    for grade in (9, 5, 1, 8):
        for i in range(5):
            _question(auth_client, f"Lớp {grade} câu {i}", grade_group=f"Lớp {grade}")
    auth_client.patch("/api/profiles/na", json={"subject_weights": {"geo": 100}})

    async def pack() -> list[dict]:
        return await generate_quiz_pack(db, "na", 5)

    for _ in range(5):
        assert {q["prompt"][:5] for q in auth_client.portal.call(pack)} == {"Lớp 5"}


@pytest.mark.parametrize(
    ("answers", "expected"),
    [(["1", "4"], [0, 3]), (["0", "3"], [0, 3]), (["B", "1", "4"], [1, 0, 3]), (["1", "0"], [1, 0])],
)
def test_numeric_answers_follow_the_file(answers: list[str], expected: list[int]) -> None:
    rows = "".join(f"geo,Lớp 4,Câu số {i},w,x,y,z,{a}\n" for i, a in enumerate(answers))
    assert [q["answer_index"] for q in parse_questions_payload(CSV_HEAD + rows)] == expected


@pytest.mark.parametrize("answer", ["1", "", "5"])
def test_unclear_answers_are_refused(answer: str) -> None:
    with pytest.raises(ValueError, match="A/B/C/D"):
        parse_questions_payload(CSV_HEAD + f"geo,Lớp 4,Câu số 1,w,x,y,z,{answer}\n")


def test_answer_index_field_counts_from_zero() -> None:
    rows = [{"prompt": "Câu số 1", "options": list("wxyz"), "answer_index": 1}]
    assert parse_questions_payload(json.dumps(rows))[0]["answer_index"] == 1


# --- Exam import ------------------------------------------------------------------


def test_exam_is_read_outside_the_event_loop(auth_client: TestClient, monkeypatch) -> None:
    loop_thread = auth_client.portal.call(_current_thread)
    used: list[int] = []

    def spy(**kwargs):
        used.append(threading.get_ident())
        return exam_importer.extract_document(**kwargs)

    monkeypatch.setattr(subjects_questions, "extract_document", spy)
    text = "Câu 1: 1 + 1 = ?\nA. 1\nB. 2\nC. 3\nD. 4\n"
    r = auth_client.post("/api/questions/smart-import/analyze", data={"pasted_text": text})
    assert r.status_code == 200, r.text
    assert used and used[0] != loop_thread


async def _current_thread() -> int:
    return threading.get_ident()


def test_only_old_unused_import_pictures_are_removed(auth_client: TestClient, app_instance) -> None:
    media = app_instance.state.settings.media_dir
    names = {k: f"imp_{i:012x}.png" for i, k in enumerate(("used", "orphan", "recent"))} | {"foreign": "family.png"}
    old = time.time() - 30 * 24 * 3600
    for key, name in names.items():
        (media / name).write_bytes(b"x")
        if key != "recent":
            os.utime(media / name, (old, old))
    _question(auth_client, "Câu có hình", image_url=f"/api/media/{names['used']}", enabled=False)

    auth_client.post("/api/questions/smart-import/analyze", data={"pasted_text": "Câu 1: a?\nA. 1\nB. 2\nC. 3\nD. 4"})
    assert {p.name for p in media.iterdir()} == {names["used"], names["recent"], names["foreign"]}


def _analyze(monkeypatch, replies: list) -> tuple:
    calls = iter(replies)

    async def fake_call(**_kwargs):
        reply = next(calls)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(text=reply, input_tokens=1, output_tokens=1, cost_usd=0.0, cost_vnd=0), {"id": "c"}, []

    monkeypatch.setattr(exam_importer, "call_with_fallback", fake_call)
    monkeypatch.setattr(exam_importer, "_chunk_text", lambda *_a, **_k: ["p1", "p2", "p3"])
    return asyncio.run(
        exam_importer.analyze_with_ai(
            exam_importer.ExtractedDocument(source_type="text", text="x"),
            connections=[{"id": "c"}],
            subject_id="geo",
            subject_name="Địa lý",
            grade_group="Lớp 4",
        )
    )


def _ai_reply(prompt: str) -> str:
    return json.dumps([{"prompt": prompt, "options": list("wxyz"), "answer_index": 0}])


def test_ai_import_keeps_parts_that_worked(monkeypatch) -> None:
    items, warnings, _ = _analyze(monkeypatch, [_ai_reply("Câu số một"), RuntimeError("hết hạn mức")])
    assert [i["prompt"] for i in items] == ["Câu số một"]
    assert "phần 2/3" in warnings[-1]

    items, warnings, _ = _analyze(monkeypatch, [_ai_reply("Câu số một"), "hỏng", _ai_reply("Câu số ba")])
    assert [i["prompt"] for i in items] == ["Câu số một", "Câu số ba"]
    assert "phần 2/3" in warnings[-1]


def test_ai_import_fails_when_nothing_was_read(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match="hết hạn mức"):
        _analyze(monkeypatch, [RuntimeError("hết hạn mức")])
    with pytest.raises(ValueError, match="JSON"):
        _analyze(monkeypatch, ["hỏng", "hỏng", "hỏng"])


def test_gemini_thinking_leaves_room_for_the_answer() -> None:
    sent: list[dict] = []

    class _Client:
        async def post(self, _url, headers, json):  # noqa: ARG002
            sent.append(json["generationConfig"])
            body = {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}
            return SimpleNamespace(status_code=200, text="", json=lambda: body)

    asyncio.run(
        ai_providers._call_gemini(
            client=_Client(), api_key="k", model="gemini-2.5-flash", system_prompt="s", user_prompt="u",
            thinking_level="xhigh", media_bytes=None, media_mime=None, temperature=0.3,
        )
    )  # fmt: skip
    assert sent[0]["maxOutputTokens"] - sent[0]["thinkingConfig"]["thinkingBudget"] == 8192


# --- APK version ------------------------------------------------------------------


def test_apk_version_follows_a_redeploy(tmp_path) -> None:
    async def stored(code: int, name: str) -> tuple[str, str]:
        db = Database(Settings(db_path=tmp_path / "v.db", tv_apk_version_code=code, tv_apk_version_name=name))
        await db.connect()
        try:
            return await db.get_setting("tv_apk_version_code"), await db.get_setting("tv_apk_version_name")
        finally:
            await db.close()

    bundled = Settings.model_fields
    current = (str(bundled["tv_apk_version_code"].default), bundled["tv_apk_version_name"].default)
    assert asyncio.run(stored(900, "9.0.0")) == ("900", "9.0.0")
    # A server.env written at install time still says 1 / 1.0.0.
    assert asyncio.run(stored(1, "1.0.0")) == current
