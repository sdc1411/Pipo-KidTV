from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.quiz.ai_providers import AiCallResult, AiProviderError, estimate_cost


def test_estimate_cost_normalizes_model_suffix() -> None:
    usd, vnd = estimate_cost("models/gemini-2.5-flash-latest", 1_000_000, 1_000_000)
    assert usd == 2.8
    assert vnd == round(2.8 * 25_500)

    usd_unknown, vnd_unknown = estimate_cost("unknown-custom-model", 1000, 500)
    assert usd_unknown is None
    assert vnd_unknown is None


def test_ai_connections_crud_reorder_and_secret_masking(auth_client: TestClient) -> None:
    # Catalog returns 3 API providers
    initial = auth_client.get("/api/system/ai-connections")
    assert initial.status_code == 200
    data = initial.json()
    assert set(data["catalog"].keys()) == {"gemini", "openai", "claude"}
    assert data["connections"] == []

    # Invalid thinking level for Gemini ("max" is Claude-only)
    bad = auth_client.post(
        "/api/system/ai-connections",
        json={
            "name": "Bad Gemini",
            "provider": "gemini",
            "api_key": "AIzaSy-secret-key-9999",
            "model": "gemini-2.5-flash",
            "thinking_level": "max",
        },
    )
    assert bad.status_code == 400

    # Create Gemini & Claude connections
    r1 = auth_client.post(
        "/api/system/ai-connections",
        json={
            "name": "Gemini Nhà",
            "provider": "gemini",
            "api_key": "AIzaSy-SUPER-SECRET-1234",
            "model": "gemini-2.5-flash",
            "thinking_level": "medium",
        },
    )
    assert r1.status_code == 201, r1.text
    c1 = r1.json()
    assert "api_key" not in c1
    assert "SUPER-SECRET" not in json.dumps(c1)
    assert c1["key_masked"] == "••••1234"
    assert c1["priority"] == 1

    r2 = auth_client.post(
        "/api/system/ai-connections",
        json={
            "name": "Claude Dự Phòng",
            "provider": "claude",
            "api_key": "sk-ant-SECRET-5678",
            "model": "claude-sonnet-4-6",
            "thinking_level": "high",
        },
    )
    assert r2.status_code == 201, r2.text
    c2 = r2.json()
    assert c2["priority"] == 2

    # Settings reflects enabled connections
    st = auth_client.get("/api/system/settings").json()
    assert st["ai_api_key_set"] is True
    assert st["ai_connections_count"] == 2

    # Reorder priority
    reord = auth_client.post(
        "/api/system/ai-connections/reorder",
        json={"ordered_ids": [c2["id"], c1["id"]]},
    )
    assert reord.status_code == 200
    assert [c["id"] for c in reord.json()["connections"]] == [c2["id"], c1["id"]]

    # Test mocked connection endpoint updates status
    mock_test = {"ok": True, "status": "ok", "models": ["claude-sonnet-4-6"], "detail": "OK"}
    with patch("app.api.analytics_system.test_and_list_models", new=AsyncMock(return_value=mock_test)):
        t_resp = auth_client.post("/api/system/ai-connections/test", json={"connection_id": c2["id"]})
        assert t_resp.status_code == 200
        assert t_resp.json()["ok"] is True

    updated = auth_client.patch(
        f"/api/system/ai-connections/{c1['id']}",
        json={"model": "gemini-2.5-pro", "thinking_level": "high", "enabled": True},
    )
    assert updated.status_code == 200
    assert updated.json()["model"] == "gemini-2.5-pro"
    assert updated.json()["thinking_level"] == "high"

    # Delete connection
    del_resp = auth_client.delete(f"/api/system/ai-connections/{c1['id']}")
    assert del_resp.status_code == 200


def test_ai_generate_fallback_on_429_and_cost_reporting(auth_client: TestClient) -> None:
    auth_client.post(
        "/api/system/ai-connections",
        json={
            "name": "Gemini Chính",
            "provider": "gemini",
            "api_key": "AIzaSy-PRIMARY-KEY-1111",
            "model": "gemini-2.5-flash",
            "thinking_level": "low",
        },
    )
    auth_client.post(
        "/api/system/ai-connections",
        json={
            "name": "OpenAI Dự Phòng",
            "provider": "openai",
            "api_key": "sk-proj-BACKUP-KEY-2222",
            "model": "gpt-4o-mini",
            "thinking_level": "high",
        },
    )

    calls: list[dict] = []

    async def fake_call(**kwargs):
        calls.append({"provider": kwargs["provider"], "thinking_level": kwargs["thinking_level"]})
        if kwargs["provider"] == "gemini":
            raise AiProviderError("HTTP 429 quota exceeded", status_code=429, retryable=True)
        return AiCallResult(
            text=json.dumps(
                [
                    {
                        "topic": "Toán",
                        "prompt": "5 + 7 = ?",
                        "options": ["10", "11", "12", "13"],
                        "answer_index": 2,
                        "explain": "5 cộng 7 bằng 12.",
                        "tts_text": None,
                    }
                ],
                ensure_ascii=False,
            ),
            model_used="gpt-4o-mini",
            input_tokens=2000,
            output_tokens=1000,
            cost_usd=0.0009,
            cost_vnd=23,
        )

    with patch("app.quiz.ai_generator.call_provider_json", new=fake_call):
        resp = auth_client.post(
            "/api/questions/ai-generate",
            json={
                "subject_id": "math",
                "grade_group": "Lớp 3",
                "prompt": "1 câu cộng đơn giản",
                "count": 1,
                "save": False,
                "thinking_level": "medium",
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["generated"]) == 1
    assert [c["provider"] for c in calls] == ["gemini", "openai"]
    assert all(c["thinking_level"] == "medium" for c in calls)
    assert body["ai_usage"]["provider"] == "openai"
    assert body["ai_usage"]["connection_name"] == "OpenAI Dự Phòng"
    assert body["ai_usage"]["cost_usd"] == 0.0009
    assert body["ai_usage"]["cost_vnd"] == 23
    assert len(body["ai_usage"]["fallback_notes"]) == 1
