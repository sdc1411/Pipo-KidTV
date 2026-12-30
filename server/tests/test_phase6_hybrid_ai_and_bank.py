"""Phase 6 tests: hybrid AI routing, atomic ai_usage quota, server cap, Smart Import & two-tier bank."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.database import Database
from app.quiz.ai_providers import AiCallResult, AiProviderError
from app.quiz.ai_quota import AiQuotaExceededError, run_hybrid_ai
from app.security import hash_secret

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "docs" / "import-exam-samples"


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _seed_families(client: TestClient, specs: list[tuple[str, str, str, int]]) -> dict[str, dict[str, str]]:
    """specs: [(fam_id, fam_name, username, ai_monthly_quota), ...]"""
    db: Database = client.app.state.db

    async def seed() -> None:
        ts = "2026-12-30T10:00:00+07:00"
        for fid, fname, uname, quota in specs:
            await db.conn.execute(
                """
                INSERT INTO families (id, name, status, max_children, max_devices, ai_monthly_quota, expires_at, created_at)
                VALUES (?, ?, 'active', 5, 5, ?, '2027-12-30', ?)
                """,
                (fid, fname, quota, ts),
            )
            await db.conn.execute(
                """
                INSERT INTO users (id, family_id, username, display_name, avatar_emoji, role, password_hash, active, created_at)
                VALUES (?, ?, ?, ?, '👨', 'owner', ?, 1, ?)
                """,
                (f"usr_{fid}", fid, uname, f"Chủ {fname}", hash_secret(f"pw-{uname}"), ts),
            )
        await db.conn.commit()

    client.portal.call(seed)
    cfg: Settings = client.app.state.settings
    out = {"super": _login(client, "admin", cfg.initial_admin_password)}
    for fid, _fname, uname, _quota in specs:
        out[fid] = _login(client, uname, f"pw-{uname}")
    return out


def _ai_result_json(prompt_text: str = "1 + 1 = ?") -> AiCallResult:
    return AiCallResult(
        text=json.dumps(
            [
                {
                    "topic": "Toán",
                    "prompt": prompt_text,
                    "options": ["1", "2", "3", "4"],
                    "answer_index": 1,
                    "explain": "1 + 1 = 2.",
                    "tts_text": None,
                }
            ],
            ensure_ascii=False,
        ),
        model_used="gemini-2.5-flash",
        input_tokens=100,
        output_tokens=80,
        cost_usd=0.00023,
        cost_vnd=6,
    )


def test_hybrid_ai_routing_own_first_pool_first_and_fallback(client: TestClient) -> None:
    hdrs = _seed_families(client, [("fam_a", "Nhà A", "owner_a", 2)])
    h_super, h_a = hdrs["super"], hdrs["fam_a"]

    # Non-super owner cannot create a system pool key
    bad = client.post(
        "/api/system/ai-connections",
        headers=h_a,
        json={
            "name": "Fake Pool",
            "provider": "gemini",
            "api_key": "AIzaSy-NOT-ALLOWED-POOL",
            "model": "gemini-2.5-flash",
            "is_system_pool": True,
        },
    )
    assert bad.status_code == 403

    # Super Admin creates system pool key -> invisible in Family A's own connections list
    pool_resp = client.post(
        "/api/system/ai-connections",
        headers=h_super,
        json={
            "name": "Pipo Pool Gemini",
            "provider": "gemini",
            "api_key": "AIzaSy-SYSTEM-POOL-KEY-0001",
            "model": "gemini-2.5-flash",
            "is_system_pool": True,
        },
    )
    assert pool_resp.status_code == 201, pool_resp.text
    assert pool_resp.json()["is_system_pool"] is True
    assert client.get("/api/system/ai-connections", headers=h_a).json()["connections"] == []
    assert client.get("/api/system/settings", headers=h_a).json()["ai_pool_available"] is True
    assert client.get("/api/system/settings", headers=h_a).json()["ai_api_key_set"] is True

    calls: list[str] = []

    async def fake_ok(**kwargs):
        calls.append(str(kwargs["api_key"]))
        return _ai_result_json()

    async def fake_fail(**kwargs):
        calls.append(str(kwargs["api_key"]))
        raise AiProviderError("HTTP 503 overload", status_code=503, retryable=True)

    # 1) No own key -> uses system pool, charges 1/2
    with patch("app.quiz.ai_generator.call_provider_json", new=fake_ok):
        r1 = client.post(
            "/api/questions/ai-generate",
            headers=h_a,
            json={"subject_id": "math", "grade_group": "Lớp 1", "prompt": "Cộng 1", "count": 1},
        )
    assert r1.status_code == 200, r1.text
    assert r1.json()["ai_usage"]["source"] == "pool"
    assert r1.json()["ai_usage"]["quota_charged"] is True
    assert r1.json()["ai_usage"]["quota_used"] == 1
    assert r1.json()["ai_usage"]["quota_remaining"] == 1
    assert calls[-1] == "AIzaSy-SYSTEM-POOL-KEY-0001"

    # 2) Pool call fails -> quota is refunded (still 1/2)
    with patch("app.quiz.ai_generator.call_provider_json", new=fake_fail):
        r_fail = client.post(
            "/api/questions/ai-generate",
            headers=h_a,
            json={"subject_id": "math", "grade_group": "Lớp 1", "prompt": "Cộng lỗi", "count": 1},
        )
    assert r_fail.status_code == 400
    assert client.get("/api/family/ai-usage", headers=h_a).json()["used"] == 1

    # 3) Family A adds own key -> default own_first uses own key (quota NOT charged, still 1/2)
    own_resp = client.post(
        "/api/system/ai-connections",
        headers=h_a,
        json={
            "name": "Key Riêng A",
            "provider": "openai",
            "api_key": "sk-OWN-KEY-FAMILY-A-9999",
            "model": "gpt-4o-mini",
        },
    )
    assert own_resp.status_code == 201
    with patch("app.quiz.ai_generator.call_provider_json", new=fake_ok):
        r_own = client.post(
            "/api/questions/ai-generate",
            headers=h_a,
            json={"subject_id": "math", "grade_group": "Lớp 1", "prompt": "Own first", "count": 1},
        )
    assert r_own.status_code == 200, r_own.text
    assert r_own.json()["ai_usage"]["source"] == "own"
    assert r_own.json()["ai_usage"]["quota_charged"] is False
    assert r_own.json()["ai_usage"]["quota_used"] == 1
    assert calls[-1] == "sk-OWN-KEY-FAMILY-A-9999"

    # 4) Switch to pool_first -> next call uses pool (2/2)
    sw = client.put("/api/family/ai-settings", headers=h_a, json={"ai_routing": "pool_first"})
    assert sw.status_code == 200 and sw.json()["ai_routing"] == "pool_first"
    with patch("app.quiz.ai_generator.call_provider_json", new=fake_ok):
        r_pool2 = client.post(
            "/api/questions/ai-generate",
            headers=h_a,
            json={"subject_id": "math", "grade_group": "Lớp 1", "prompt": "Pool first", "count": 1},
        )
    assert r_pool2.status_code == 200, r_pool2.text
    assert r_pool2.json()["ai_usage"]["source"] == "pool"
    assert r_pool2.json()["ai_usage"]["quota_used"] == 2
    assert r_pool2.json()["ai_usage"]["quota_remaining"] == 0
    assert calls[-1] == "AIzaSy-SYSTEM-POOL-KEY-0001"

    # 5) Pool quota exhausted -> pool_first automatically falls back to own key with fallback_notes
    with patch("app.quiz.ai_generator.call_provider_json", new=fake_ok):
        r_fb = client.post(
            "/api/questions/ai-generate",
            headers=h_a,
            json={"subject_id": "math", "grade_group": "Lớp 1", "prompt": "Fallback", "count": 1},
        )
    assert r_fb.status_code == 200, r_fb.text
    assert r_fb.json()["ai_usage"]["source"] == "own"
    assert r_fb.json()["ai_usage"]["quota_charged"] is False
    assert r_fb.json()["ai_usage"]["fallback_notes"]
    assert calls[-1] == "sk-OWN-KEY-FAMILY-A-9999"


def test_atomic_ai_quota_concurrency_server_cap_and_smart_import(client: TestClient) -> None:
    hdrs = _seed_families(
        client,
        [
            ("fam_b", "Nhà B", "owner_b", 1),
            ("fam_c", "Nhà C", "owner_c", 10),
        ],
    )
    h_super, h_b, h_c = hdrs["super"], hdrs["fam_b"], hdrs["fam_c"]

    assert client.post(
        "/api/system/ai-connections",
        headers=h_super,
        json={
            "name": "Pipo Pool",
            "provider": "gemini",
            "api_key": "AIzaSy-POOL-ATOMIC-TEST",
            "model": "gemini-2.5-flash",
            "is_system_pool": True,
        },
    ).status_code == 201

    # Concurrent calls on fam_b (quota=1): exactly 1 succeeds, 1 raises AiQuotaExceededError
    async def race() -> list:
        async def fake_run(conns: list[dict]):
            await asyncio.sleep(0.1)
            return ["ok"], {"provider": "gemini", "fallback_notes": []}

        lock = client.app.state.ai_quota_lock
        return await asyncio.gather(
            run_hybrid_ai(client.app.state.db, "fam_b", fake_run, lock=lock),
            run_hybrid_ai(client.app.state.db, "fam_b", fake_run, lock=lock),
            return_exceptions=True,
        )

    results = client.portal.call(race)
    assert sum(isinstance(r, tuple) for r in results) == 1
    assert sum(isinstance(r, AiQuotaExceededError) for r in results) == 1
    assert client.get("/api/family/ai-usage", headers=h_b).json()["used"] == 1

    # Server global monthly cap = 1 blocks fam_c even though fam_c has quota=10 & used=0
    assert client.patch("/api/admin/platform", headers=h_super, json={"server_ai_monthly_cap": 1}).status_code == 200
    with patch("app.quiz.ai_generator.call_provider_json", new=lambda **kw: _async_val(_ai_result_json())):
        r_cap = client.post(
            "/api/questions/ai-generate",
            headers=h_c,
            json={"subject_id": "math", "grade_group": "Lớp 1", "prompt": "Capped", "count": 1},
        )
    assert r_cap.status_code == 429

    # Raise server cap -> Smart Import tools mode uses 0, ai mode (multiple chunks) uses exactly 1
    assert client.patch("/api/admin/platform", headers=h_super, json={"server_ai_monthly_cap": 50}).status_code == 200
    r_tools = client.post(
        "/api/questions/smart-import/analyze",
        headers=h_c,
        data={
            "mode": "tools",
            "pasted_text": "Câu 1: 1+1=?\nA. 1\nB. 2\nC. 3\nD. 4\nĐáp án: B",
            "subject_id": "math",
            "grade_group": "Lớp 1",
        },
    )
    assert r_tools.status_code == 200
    assert client.get("/api/family/ai-usage", headers=h_c).json()["used"] == 0

    long_text = ("Câu hỏi mẫu về toán học cơ bản rất dài để tách thành nhiều phần. " * 120)
    with patch("app.quiz.ai_generator.call_provider_json", new=lambda **kw: _async_val(_ai_result_json())):
        r_ai_imp = client.post(
            "/api/questions/smart-import/analyze",
            headers=h_c,
            data={
                "mode": "ai",
                "pasted_text": long_text,
                "subject_id": "math",
                "grade_group": "Lớp 3",
                "max_questions": "5",
            },
        )
    assert r_ai_imp.status_code == 200, r_ai_imp.text
    assert r_ai_imp.json()["ai_usage"]["source"] == "pool"
    assert client.get("/api/family/ai-usage", headers=h_c).json()["used"] == 1


async def _async_val(val):
    return val


def test_family_ai_settings_and_usage_rbac(client: TestClient) -> None:
    hdrs = _seed_families(client, [("fam_a", "Nhà A", "owner_a", 10)])
    h_a = hdrs["fam_a"]

    mem = client.post(
        "/api/family/members",
        headers=h_a,
        json={"username": "me.lan", "display_name": "Mẹ Lan", "password": "lan-password-1"},
    )
    assert mem.status_code == 201
    h_mem = _login(client, "me.lan", "lan-password-1")

    # Member can read AI settings & usage, cannot modify routing
    assert client.get("/api/family/ai-settings", headers=h_mem).status_code == 200
    assert client.get("/api/family/ai-usage", headers=h_mem).status_code == 200
    assert client.put("/api/family/ai-settings", headers=h_mem, json={"ai_routing": "pool_first"}).status_code == 403

    # Owner can update routing and audit log records it
    upd = client.put("/api/family/ai-settings", headers=h_a, json={"ai_routing": "pool_first"})
    assert upd.status_code == 200 and upd.json()["ai_routing"] == "pool_first"
    aud = client.get("/api/family/audit", headers=h_a, params={"category": "settings"}).json()["items"]
    assert any(i["action"] == "ai_routing" for i in aud)


def test_two_tier_question_bank_scopes_and_smart_import_media_isolation(client: TestClient) -> None:
    hdrs = _seed_families(
        client,
        [
            ("fam_a", "Nhà A", "owner_a", 10),
            ("fam_b", "Nhà B", "owner_b", 10),
        ],
    )
    h_a, h_b = hdrs["fam_a"], hdrs["fam_b"]

    # Family A creates a private question and exam pack
    q_priv = client.post(
        "/api/questions",
        headers=h_a,
        json={
            "subject_id": "math",
            "grade_group": "Lớp 4",
            "topic": "Riêng A",
            "prompt": "Câu hỏi riêng của gia đình A?",
            "options": ["1", "2", "3", "4"],
            "answer_index": 0,
            "exam_pack": "Bộ đề riêng A",
        },
    ).json()
    assert q_priv["is_shared"] is False
    assert q_priv["family_id"] == "fam_a"

    all_a = client.get("/api/questions", headers=h_a, params={"scope": "all", "limit": 50}).json()
    shared_a = client.get("/api/questions", headers=h_a, params={"scope": "shared", "limit": 50}).json()
    priv_a = client.get("/api/questions", headers=h_a, params={"scope": "private", "limit": 50}).json()
    assert shared_a["total"] == all_a["shared_total"]
    assert priv_a["total"] == all_a["private_total"] == 1
    assert all_a["total"] == all_a["shared_total"] + 1
    assert all(q["is_shared"] is True for q in shared_a["questions"])
    assert [q["id"] for q in priv_a["questions"]] == [q_priv["id"]]

    # Exam packs tag & isolation
    packs_a = client.get("/api/questions/exam-packs", headers=h_a).json()["exam_packs"]
    pack_a = next(p for p in packs_a if p["exam_pack"] == "Bộ đề riêng A")
    assert pack_a["is_shared"] is False
    packs_b = client.get("/api/questions/exam-packs", headers=h_b).json()["exam_packs"]
    assert not any(p["exam_pack"] == "Bộ đề riêng A" for p in packs_b)

    # Smart Import DOCX media ownership check (verifies extracted.images.values() fix)
    sample = SAMPLES_DIR / "ĐỀ CƯƠNG ÔN TẬP TIN HỌC 3 gui Gv co 3 muc.docx"
    if sample.is_file():
        imp = client.post(
            "/api/questions/smart-import/analyze",
            headers=h_a,
            files={
                "file": (
                    sample.name,
                    sample.read_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"mode": "tools", "max_questions": "5"},
        )
        assert imp.status_code == 200, imp.text
        images = imp.json()["extracted_images"]
        assert images, "Expected DOCX sample to contain at least one extracted image"
        sample_url = next(iter(images.values()))
        assert client.get(sample_url, headers=h_a).status_code == 200
        assert client.get(sample_url, headers=h_b).status_code == 404
