from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.integrations.zalo_bot import ZaloBotWorker


def test_zalo_settings_mask_token(auth_client: TestClient) -> None:
    patch_resp = auth_client.patch(
        "/api/system/settings",
        json={
            "zalo_enabled": True,
            "zalo_token": "zalo-secret-token-9876",
            "zalo_chat_ids": "111222, 333444",
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    st = patch_resp.json()
    assert st["zalo_enabled"] is True
    assert st["zalo_token_set"] is True
    assert "zalo-secret-token-9876" not in str(st)
    assert st["zalo_token_masked"].endswith("9876")
    assert st["zalo_chat_ids"] == "111222, 333444"


def test_zalo_discover_chats_and_test_endpoints(auth_client: TestClient) -> None:
    # Mock both dict and list shapes returned by Zalo Bot API getUpdates
    class FakeResp:
        status_code = 200

        def __init__(self, payload: dict):
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    dict_payload = {
        "ok": True,
        "result": {
            "message": {
                "chat": {"id": "cid_mom", "chat_type": "PRIVATE"},
                "from": {"display_name": "Mẹ Bông"},
            }
        },
    }
    list_payload = {
        "ok": True,
        "result": [
            {
                "message": {
                    "chat": {"id": "cid_dad", "chat_type": "PRIVATE"},
                    "from": {"display_name": "Bố Bông"},
                }
            }
        ],
    }

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=FakeResp(dict_payload))):
        r1 = auth_client.post("/api/system/zalo/discover-chats", json={"token": "tok_abc"})
    assert r1.status_code == 200
    assert r1.json()["ok"] is True
    assert r1.json()["chats"] == [
        {"chat_id": "cid_mom", "display_name": "Mẹ Bông", "chat_type": "PRIVATE"}
    ]

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=FakeResp(list_payload))):
        r2 = auth_client.post("/api/system/zalo/discover-chats", json={"token": "tok_abc"})
    assert r2.status_code == 200
    assert r2.json()["chats"][0]["chat_id"] == "cid_dad"

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=FakeResp({"ok": True}))):
        rt = auth_client.post(
            "/api/system/zalo/test", json={"token": "tok_abc", "chat_ids": "cid_mom,cid_dad"}
        )
    assert rt.status_code == 200
    assert rt.json()["ok"] is True
    assert rt.json()["sent"] == 2

    # Zalo returns error_code 408 when long-poll expires with no new messages
    async def mock_408(self, url: str, json: dict):
        if url.endswith("/getMe"):
            return FakeResp({"ok": True, "result": {"display_name": "Pipo KidTV Bot"}})
        return FakeResp({"ok": False, "error_code": 408})

    with patch("httpx.AsyncClient.post", new=mock_408):
        r408 = auth_client.post("/api/system/zalo/discover-chats", json={"token": "tok_abc"})
    assert r408.status_code == 200
    assert r408.json()["ok"] is False
    assert "Pipo KidTV Bot" in r408.json()["detail"]
    assert "chưa nhận được tin nhắn mới" in r408.json()["detail"]
    assert "không hợp lệ" not in r408.json()["detail"].lower()

    # Group chat discovery is also supported
    group_payload = {
        "ok": True,
        "result": {
            "message": {
                "chat": {"id": "grp_parents", "chat_type": "GROUP", "title": "Bố Mẹ Pipo"},
                "from": {"display_name": "Bố"},
            }
        },
    }
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=FakeResp(group_payload))):
        rg = auth_client.post("/api/system/zalo/discover-chats", json={"token": "tok_abc"})
    assert rg.status_code == 200
    assert rg.json()["ok"] is True
    assert rg.json()["chats"] == [
        {"chat_id": "grp_parents", "display_name": "[Nhóm] Bố Mẹ Pipo", "chat_type": "GROUP"}
    ]


@pytest.mark.asyncio
async def test_zalo_bot_commands(app_instance, tv_headers: dict[str, str]) -> None:
    with TestClient(app_instance) as client:
        worker: ZaloBotWorker = app_instance.state.zalo
        replies: list[str] = []

        class DummyClient:
            async def post(self, url: str, json: dict):
                replies.append(str(json.get("text", "")))

        # Create a pending overtime request
        ot_resp = client.post(
            "/api/tv/overtime-request",
            json={"child_id": "na", "requested_minutes": 10, "reason": "Xem thêm chút"},
            headers=tv_headers,
        )
        assert ot_resp.status_code == 201
        req_id = ot_resp.json()["id"]

        allowed = {"cid_dad"}
        dummy = DummyClient()

        await worker._handle_update(
            {"message": {"message_id": "m1", "chat": {"id": "cid_dad"}, "text": "/status"}},
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Trạng thái TV FPT Play 650" in replies[-1]

        await worker._handle_update(
            {"message": {"message_id": "m2", "chat": {"id": "cid_dad"}, "text": "/nhan Con đi tắm nhé"}},
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Con đi tắm nhé" in replies[-1]

        await worker._handle_update(
            {"message": {"message_id": "m3", "chat": {"id": "cid_dad"}, "text": f"/duyet {req_id} 5"}},
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Đã duyệt +5 phút" in replies[-1]

        # Duplicate message_id should be ignored
        count_before = len(replies)
        await worker._handle_update(
            {"message": {"message_id": "m3", "chat": {"id": "cid_dad"}, "text": f"/duyet {req_id} 5"}},
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert len(replies) == count_before

        await worker._handle_update(
            {"message": {"message_id": "m4", "chat": {"id": "cid_dad"}, "text": '/them "Bé Na" 10'}},
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Đã cộng +10 phút cho Bé Na" in replies[-1]

        await worker._handle_update(
            {"message": {"message_id": "m5", "chat": {"id": "cid_dad"}, "text": "/khoa"}},
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "khóa TV" in replies[-1]


@pytest.mark.asyncio
async def test_zalo_bot_group_mention_commands(app_instance, tv_headers: dict[str, str]) -> None:
    with TestClient(app_instance) as client:
        worker: ZaloBotWorker = app_instance.state.zalo
        replies: list[str] = []

        class DummyClient:
            async def post(self, url: str, json: dict):
                replies.append(str(json.get("text", "")))

        ot_resp = client.post(
            "/api/tv/overtime-request",
            json={"child_id": "na", "requested_minutes": 10, "reason": "Xem nốt tập phim"},
            headers=tv_headers,
        )
        assert ot_resp.status_code == 201
        req_id = ot_resp.json()["id"]

        allowed = {"grp_parents"}
        dummy = DummyClient()
        group_chat = {"id": "grp_parents", "chat_type": "GROUP", "title": "Gia đình Pipo"}

        # Plain @mention chat without command should be ignored
        await worker._handle_update(
            {
                "message": {
                    "message_id": "gm0",
                    "chat": group_chat,
                    "from": {"display_name": "Mẹ Bông"},
                    "text": "@PipoKidTV hi",
                }
            },
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert replies == []

        # @mention with spaces before /status should work
        await worker._handle_update(
            {
                "message": {
                    "message_id": "gm1",
                    "chat": group_chat,
                    "from": {"display_name": "Bố"},
                    "text": "@Pipo KidTV /status",
                }
            },
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Trạng thái TV FPT Play 650" in replies[-1]

        # @mention banner message attributes sender in reply and DB
        await worker._handle_update(
            {
                "message": {
                    "message_id": "gm2",
                    "chat": group_chat,
                    "from": {"display_name": "Mẹ Bông"},
                    "text": "@PipoKidTV /nhan Con đi ngủ nhé",
                }
            },
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Mẹ Bông đã gửi banner lên TV: Con đi ngủ nhé" in replies[-1]
        saved_msg = await app_instance.state.db.fetch_one(
            "SELECT sender, text FROM tv_messages WHERE text = ?", ("Con đi ngủ nhé",)
        )
        assert saved_msg is not None
        assert saved_msg["sender"] == "Mẹ Bông (Zalo)"

        # @mention approve attributes sender
        await worker._handle_update(
            {
                "message": {
                    "message_id": "gm3",
                    "chat": group_chat,
                    "from": {"display_name": "Mẹ Bông"},
                    "text": f"@PipoKidTV /duyet {req_id} 5",
                }
            },
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Mẹ Bông đã duyệt +5 phút" in replies[-1]

        # @mention lock attributes sender
        await worker._handle_update(
            {
                "message": {
                    "message_id": "gm4",
                    "chat": group_chat,
                    "from": {"display_name": "Bố"},
                    "text": "@PipoKidTV /khoa",
                }
            },
            allowed,
            dummy,  # type: ignore[arg-type]
            "tok",
        )
        assert "Bố đã gửi lệnh khóa TV!" in replies[-1]


@pytest.mark.asyncio
async def test_zalo_reward_redemption_private_and_group(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    app_instance = auth_client.app
    worker = ZaloBotWorker(app_instance.state)
    replies: list[str] = []

    class DummyClient:
        async def post(self, url: str, json: dict):
            replies.append(str(json.get("text", "")))
            return None

    sent_notices: list[str] = []

    async def fake_send(text: str) -> bool:
        sent_notices.append(text)
        return True

    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 100, "reason": "Thưởng"},
    )
    gift = auth_client.post(
        "/api/rewards/items",
        json={
            "title": "Bút màu xịn",
            "icon": "🖍️",
            "star_cost": 40,
            "reward_type": "physical",
            "enabled": True,
        },
    ).json()

    rd1 = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()
    rd1_id = rd1["id"]

    with patch.object(worker, "send_message", new=fake_send):
        await worker.notify_reward_redemption(rd1)
    assert sent_notices
    assert f"/trao {rd1_id}" in sent_notices[0]
    assert f"/huyqua {rd1_id}" in sent_notices[0]

    dummy = DummyClient()
    # Private chat /trao
    await worker._handle_update(
        {
            "message": {
                "message_id": "rwm1",
                "chat": {"id": "cid_mom", "chat_type": "PRIVATE"},
                "from": {"display_name": "Mẹ"},
                "text": f"/trao {rd1_id}",
            }
        },
        {"cid_mom"},
        dummy,  # type: ignore[arg-type]
        "tok",
    )
    assert "Đã trao 🖍️ Bút màu xịn" in replies[-1]
    r1_db = await app_instance.state.db.fetch_one(
        "SELECT status, decided_by FROM reward_redemptions WHERE id = ?", (rd1_id,)
    )
    assert r1_db is not None
    assert r1_db["status"] == "fulfilled"
    assert r1_db["decided_by"] == "zalo"

    # Group @mention /huyqua refunds stars & records actor
    rd2 = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()
    rd2_id = rd2["id"]
    await worker._handle_update(
        {
            "message": {
                "message_id": "rwm2",
                "chat": {"id": "grp_parents", "chat_type": "GROUP", "title": "Gia đình Pipo"},
                "from": {"display_name": "Bố"},
                "text": f"@PipoBot /huyqua {rd2_id}",
            }
        },
        {"grp_parents"},
        dummy,  # type: ignore[arg-type]
        "tok",
    )
    assert "Bố đã hủy đổi Bút màu xịn và hoàn 40 ⭐" in replies[-1]
    r2_db = await app_instance.state.db.fetch_one(
        "SELECT status, decided_by FROM reward_redemptions WHERE id = ?", (rd2_id,)
    )
    assert r2_db is not None
    assert r2_db["status"] == "rejected"
    assert r2_db["decided_by"] == "zalo:Bố"
    na_row = await app_instance.state.db.fetch_one(
        "SELECT stars FROM child_profiles WHERE id = 'na'"
    )
    assert int(na_row["stars"]) == 60

    # Two pending items -> /qua lists both; /trao 1 and /huyqua 1 (remaining becomes #1)
    rd3 = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()["id"]
    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 40, "reason": "Bù"},
    )
    rd4 = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()["id"]

    await worker._handle_update(
        {
            "message": {
                "message_id": "rwm3",
                "chat": {"id": "grp_parents", "chat_type": "GROUP", "title": "Gia đình Pipo"},
                "from": {"display_name": "Mẹ"},
                "text": "@PipoBot /qua",
            }
        },
        {"grp_parents"},
        dummy,  # type: ignore[arg-type]
        "tok",
    )
    assert "1. Bé Na" in replies[-1] and rd3 in replies[-1] and rd4 in replies[-1]

    await worker._handle_update(
        {
            "message": {
                "message_id": "rwm4",
                "chat": {"id": "grp_parents", "chat_type": "GROUP", "title": "Gia đình Pipo"},
                "from": {"display_name": "Mẹ"},
                "text": "@PipoBot /trao 1",
            }
        },
        {"grp_parents"},
        dummy,  # type: ignore[arg-type]
        "tok",
    )
    assert "Mẹ đã trao" in replies[-1]
    assert (await app_instance.state.db.fetch_one("SELECT status FROM reward_redemptions WHERE id = ?", (rd3,)))["status"] == "fulfilled"

    # Now only rd4 left -> bare /huyqua works without code or number
    await worker._handle_update(
        {
            "message": {
                "message_id": "rwm5",
                "chat": {"id": "grp_parents", "chat_type": "GROUP", "title": "Gia đình Pipo"},
                "from": {"display_name": "Bố"},
                "text": "@PipoBot /huyqua",
            }
        },
        {"grp_parents"},
        dummy,  # type: ignore[arg-type]
        "tok",
    )
    assert "Bố đã hủy đổi" in replies[-1]
    assert (await app_instance.state.db.fetch_one("SELECT status FROM reward_redemptions WHERE id = ?", (rd4,)))["status"] == "rejected"
