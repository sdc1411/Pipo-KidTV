"""Tests for Reward Store, anti-farming star formula (+5/-1/+2), study-only quiz, and child avatar upload."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.quiz.engine import compute_quiz_stars
from app.services import redeem_reward_item

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_compute_quiz_stars_formula_and_anti_farming() -> None:
    # 5 primary right, 0 wrong -> 25
    assert compute_quiz_stars([{"is_correct": True}] * 5, base_goal=5)["stars_earned"] == 25

    # 4 primary right + 1 wrong + 1 makeup right -> 4*5 - 1 + 2 = 21
    r_21 = (
        [{"is_correct": True, "is_makeup": False}] * 4
        + [{"is_correct": False}]
        + [{"is_correct": True, "is_makeup": True}]
    )
    assert compute_quiz_stars(r_21, base_goal=5)["stars_earned"] == 21

    # 3 primary right + 2 wrong + 2 makeup right -> 3*5 - 2 + 4 = 17
    r_17 = (
        [{"is_correct": True, "is_makeup": False}] * 3
        + [{"is_correct": False}] * 2
        + [{"is_correct": True, "is_makeup": True}] * 2
    )
    assert compute_quiz_stars(r_17, base_goal=5)["stars_earned"] == 17

    # 10 wrong + 5 makeup right -> max(0, 5*2 - 10) = 0 (never negative)
    r_0 = [{"is_correct": False}] * 10 + [{"is_correct": True, "is_makeup": True}] * 5
    assert compute_quiz_stars(r_0, base_goal=5)["stars_earned"] == 0

    # Anti-farming when legacy client omits is_makeup but sends extra correct answers
    r_farm = [{"is_correct": False}] * 2 + [{"is_correct": True}] * 7
    s_farm = compute_quiz_stars(r_farm, base_goal=5)
    assert s_farm["primary_correct"] == 3
    assert s_farm["credited_makeup"] == 2
    assert s_farm["stars_earned"] == 17


def test_study_only_quiz_and_subject_filter(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    started = auth_client.post(
        "/api/tv/quiz/start",
        headers=tv_headers,
        json={"child_id": "na", "count": 5, "subject_id": "math"},
    )
    assert started.status_code == 200
    qs = started.json()["questions"]
    assert len(qs) == 5
    assert all(q["subject_id"] == "math" for q in qs)

    results = (
        [{"question_id": f"m{i}", "subject_id": "math", "topic": "Tính nhẩm", "is_correct": True} for i in range(4)]
        + [{"question_id": "w1", "subject_id": "math", "topic": "Tính nhẩm", "is_correct": False}]
        + [{"question_id": "mk1", "subject_id": "math", "topic": "Tính nhẩm", "is_correct": True, "is_makeup": True}]
    )
    done = auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={"child_id": "na", "results": results, "grant_session": False, "base_goal": 5},
    )
    assert done.status_code == 200
    data = done.json()
    assert data["stars_earned"] == 21
    assert data["total_stars"] == 21
    assert data["granted_seconds"] == 0

    live = auth_client.get("/api/control/live").json()
    assert live["mode"] == "lock"

    ov = auth_client.get("/api/rewards/overview").json()
    na_stat = next(s for s in ov["star_stats"] if s["child_id"] == "na")
    assert na_stat["stars"] == 21
    assert na_stat["total_earned"] == 21
    assert na_stat["total_spent"] == 0


def test_reward_store_crud_redeem_refund_and_tv_minutes(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    # Seeded items exist in bootstrap & overview
    boot = auth_client.get("/api/tv/bootstrap", headers=tv_headers).json()
    assert len(boot["rewards"]) >= 5
    assert any(r["reward_type"] == "tv_minutes" for r in boot["rewards"])

    # Create a custom physical gift & adjust stars
    created = auth_client.post(
        "/api/rewards/items",
        json={
            "title": "Gấu bông mini",
            "icon": "🧸",
            "description": "Quà ngoan",
            "star_cost": 30,
            "reward_type": "physical",
            "enabled": True,
        },
    )
    assert created.status_code == 201
    gift_id = created.json()["id"]

    # Toggle enabled off & back on
    patched = auth_client.patch(f"/api/rewards/items/{gift_id}", json={"enabled": False})
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    auth_client.patch(f"/api/rewards/items/{gift_id}", json={"enabled": True})

    # Grant 100 stars manually
    adj = auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 100, "reason": "Dọn phòng gọn gàng"},
    )
    assert adj.status_code == 200
    assert adj.json()["stars"] == 100

    # Redeem physical gift from TV -> pending
    rd = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift_id},
    )
    assert rd.status_code == 200
    assert rd.json()["status"] == "pending"
    assert rd.json()["remaining_stars"] == 70
    rd_id = rd.json()["id"]

    # Reject & refund -> restores 30 stars
    dec = auth_client.post(
        f"/api/rewards/redemptions/{rd_id}/decide",
        json={"decision": "reject"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "rejected"
    assert dec.json()["refunded_stars"] == 30

    # Redeem again & fulfill
    rd2 = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift_id},
    )
    assert rd2.status_code == 200
    assert rd2.json()["remaining_stars"] == 70
    fulfill = auth_client.post(
        f"/api/rewards/redemptions/{rd2.json()['id']}/decide",
        json={"decision": "fulfill"},
    )
    assert fulfill.status_code == 200
    assert fulfill.json()["status"] == "fulfilled"

    # Redeem +15 tv_minutes item -> auto fulfilled & grants bonus minutes
    rd_tv = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": "rw_tv15"},
    )
    assert rd_tv.status_code == 200
    assert rd_tv.json()["status"] == "fulfilled"
    assert rd_tv.json()["granted_seconds"] == 15 * 60
    assert rd_tv.json()["remaining_stars"] == 20

    # Check overview totals: earned 100, spent 30 (refunded 30) + 50 = 80
    ov = auth_client.get("/api/rewards/overview").json()
    na_stat = next(s for s in ov["star_stats"] if s["child_id"] == "na")
    assert na_stat["stars"] == 20
    assert na_stat["total_earned"] == 100
    assert na_stat["total_spent"] == 80
    assert na_stat["pending_count"] == 0

    # Delete custom item
    assert auth_client.delete(f"/api/rewards/items/{gift_id}").status_code == 200


def test_atomic_reward_redeem_prevents_double_spend(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    app_instance = auth_client.app
    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 50, "reason": "Thưởng"},
    )

    async def redeem_twice() -> list:
        return await asyncio.gather(
            redeem_reward_item(app_instance.state, "na", "rw_tv15"),
            redeem_reward_item(app_instance.state, "na", "rw_tv15"),
            return_exceptions=True,
        )

    results = auth_client.portal.call(redeem_twice)
    ok = [r for r in results if isinstance(r, dict)]
    errs = [r for r in results if isinstance(r, ValueError)]
    assert len(ok) == 1
    assert len(errs) == 1


def test_child_avatar_upload_and_delete(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    # Reject invalid file bytes
    bad = auth_client.post(
        "/api/profiles/na/avatar",
        files={"file": ("evil.png", b"not-a-real-image", "image/png")},
    )
    assert bad.status_code == 400

    # Upload valid PNG
    up1 = auth_client.post(
        "/api/profiles/na/avatar",
        files={"file": ("na.png", PNG_1X1, "image/png")},
    )
    assert up1.status_code == 200
    url1 = up1.json()["avatar_url"]
    assert url1.startswith("/api/media/avatar_na_")
    assert url1.endswith(".png")

    # Accessible by both parent & TV auth
    assert auth_client.get(url1).status_code == 200
    assert auth_client.get(url1, headers=tv_headers).status_code == 200

    # Re-upload replaces previous file
    up2 = auth_client.post(
        "/api/profiles/na/avatar",
        files={"file": ("na2.png", PNG_1X1, "image/png")},
    )
    assert up2.status_code == 200
    url2 = up2.json()["avatar_url"]
    assert url2 != url1
    assert auth_client.get(url1).status_code == 404
    assert auth_client.get(url2).status_code == 200

    # Delete avatar removes file & clears avatar_url
    dele = auth_client.delete("/api/profiles/na/avatar")
    assert dele.status_code == 200
    assert dele.json()["avatar_url"] == ""
    assert auth_client.get(url2).status_code == 404


def test_rewards_overview_includes_legacy_stars_in_total_earned(
    auth_client: TestClient,
) -> None:
    db = auth_client.app.state.db
    auth_client.portal.call(
        db.execute,
        "UPDATE child_profiles SET stars = 395 WHERE id = 'na'",
    )
    ov = auth_client.get("/api/rewards/overview").json()
    na_stat = next(s for s in ov["star_stats"] if s["child_id"] == "na")
    assert na_stat["stars"] == 395
    assert na_stat["total_spent"] == 0
    assert na_stat["total_earned"] == 395


def test_telegram_reward_redemption_notifications_callbacks_and_commands(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    from unittest.mock import AsyncMock, patch

    from app.integrations.telegram_bot import TelegramBotWorker

    app_instance = auth_client.app
    # Grant 200 stars to Bé Na
    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 200, "reason": "Thưởng"},
    )
    gift = auth_client.post(
        "/api/rewards/items",
        json={
            "title": "Sticker khủng long",
            "icon": "🦕",
            "star_cost": 40,
            "reward_type": "physical",
            "enabled": True,
        },
    ).json()

    # Redeem triggers both Telegram & Zalo notify_reward_redemption
    tg_notify = AsyncMock()
    zalo_notify = AsyncMock()
    with (
        patch.object(app_instance.state.telegram, "notify_reward_redemption", new=tg_notify),
        patch.object(app_instance.state.zalo, "notify_reward_redemption", new=zalo_notify),
    ):
        rd1 = auth_client.post(
            "/api/tv/rewards/redeem",
            headers=tv_headers,
            json={"child_id": "na", "reward_id": gift["id"]},
        )
    assert rd1.status_code == 200
    rd1_id = rd1.json()["id"]
    tg_notify.assert_awaited_once()
    zalo_notify.assert_awaited_once()

    # Check inline keyboard sent by notify_reward_redemption
    worker = TelegramBotWorker(app_instance.state)
    captured_markup: list[dict] = []
    sent_msgs: list[str] = []

    async def fake_send_track(text: str, reply_markup: dict | None = None) -> bool:
        sent_msgs.append(text)
        if reply_markup:
            captured_markup.append(reply_markup)
        return True

    class FakeClient:
        async def post(self, url: str, json: dict):
            return None

    # Redeem 2..5 outside portal.call (sync TestClient cannot run inside portal event loop)
    rd2_resp = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    )
    assert rd2_resp.status_code == 200
    rd2_id = rd2_resp.json()["id"]

    rd3_id = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()["id"]

    rd4_id = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()["id"]

    rd5_id = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()["id"]
    # 200 - 5*40 = 0 remaining before decisions
    assert auth_client.get("/api/rewards/overview").json()["star_stats"][0]["stars"] == 0

    async def run_telegram_checks() -> None:
        with patch.object(worker, "send_message", new=fake_send_track):
            await worker.notify_reward_redemption(rd1.json())
            assert captured_markup, "inline_keyboard missing"
            buttons = captured_markup[0]["inline_keyboard"][0]
            assert buttons[0]["callback_data"] == f"rw:fulfill:{rd1_id}"
            assert buttons[1]["callback_data"] == f"rw:reject:{rd1_id}"

            # Callback fulfill
            await worker._handle_update(
                {
                    "callback_query": {
                        "id": "cb1",
                        "message": {"chat": {"id": "123"}},
                        "data": f"rw:fulfill:{rd1_id}",
                    }
                },
                {"123"},
                FakeClient(),  # type: ignore[arg-type]
                "tok",
            )
            row1 = await app_instance.state.db.fetch_one(
                "SELECT status, decided_by FROM reward_redemptions WHERE id = ?", (rd1_id,)
            )
            assert row1 is not None
            assert row1["status"] == "fulfilled"
            assert row1["decided_by"] == "telegram"

            # Callback reject refunds 40 stars (0 -> 40)
            await worker._handle_update(
                {
                    "callback_query": {
                        "id": "cb2",
                        "message": {"chat": {"id": "123"}},
                        "data": f"rw:reject:{rd2_id}",
                    }
                },
                {"123"},
                FakeClient(),  # type: ignore[arg-type]
                "tok",
            )
            row2 = await app_instance.state.db.fetch_one(
                "SELECT status, decided_by FROM reward_redemptions WHERE id = ?", (rd2_id,)
            )
            assert row2 is not None
            assert row2["status"] == "rejected"
            na2 = await app_instance.state.db.fetch_one(
                "SELECT stars FROM child_profiles WHERE id = 'na'"
            )
            assert int(na2["stars"]) == 40

            # /trao command fulfills rd3
            await worker._handle_update(
                {"message": {"chat": {"id": "123"}, "text": f"/trao {rd3_id}"}},
                {"123"},
                FakeClient(),  # type: ignore[arg-type]
                "tok",
            )
            row3 = await app_instance.state.db.fetch_one(
                "SELECT status, decided_by FROM reward_redemptions WHERE id = ?", (rd3_id,)
            )
            assert row3 is not None and row3["status"] == "fulfilled"

            # /duyet rd_xxx routes to reward fulfillment
            await worker._handle_update(
                {"message": {"chat": {"id": "123"}, "text": f"/duyet {rd4_id}"}},
                {"123"},
                FakeClient(),  # type: ignore[arg-type]
                "tok",
            )
            row4 = await app_instance.state.db.fetch_one(
                "SELECT status FROM reward_redemptions WHERE id = ?", (rd4_id,)
            )
            assert row4 is not None and row4["status"] == "fulfilled"

            # /huyqua refunds 40 stars (40 -> 80)
            await worker._handle_update(
                {"message": {"chat": {"id": "123"}, "text": f"/huyqua {rd5_id}"}},
                {"123"},
                FakeClient(),  # type: ignore[arg-type]
                "tok",
            )
            na5 = await app_instance.state.db.fetch_one(
                "SELECT stars FROM child_profiles WHERE id = 'na'"
            )
            assert int(na5["stars"]) == 80

    auth_client.portal.call(run_telegram_checks)


def test_heartbeat_accepts_quiz_summary_and_reward_store(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    for mode in ("quiz_summary", "reward_store"):
        resp = auth_client.post(
            "/api/tv/heartbeat",
            headers=tv_headers,
            json={"mode": mode, "active_child_id": "na", "session_remaining_sec": 0},
        )
        assert resp.status_code == 200, f"{mode}: {resp.text}"


def test_badges_computed_and_newly_unlocked(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    # Before quiz: 0/8 unlocked
    ov0 = auth_client.get("/api/rewards/overview").json()
    na0 = next(s for s in ov0["star_stats"] if s["child_id"] == "na")
    assert len(na0["badges"]) == 8
    assert na0["badges_unlocked"] == 0

    # Complete a 5/5 perfect round -> unlocks first_quiz + perfect_quiz (25 stars)
    res_5 = [
        {"question_id": f"pq{i}", "subject_id": "math", "topic": "Nhẩm", "is_correct": True}
        for i in range(5)
    ]
    done = auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={"child_id": "na", "results": res_5, "grant_session": False, "base_goal": 5},
    )
    assert done.status_code == 200
    d = done.json()
    new_ids = {b["id"] for b in d["newly_unlocked_badges"]}
    assert {"first_quiz", "perfect_quiz"}.issubset(new_ids)

    # Grant 80 stars (>= 100 total earned) and redeem a gift -> stars_100 + first_gift unlock
    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 80, "reason": "Thưởng"},
    )
    auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": "rw_tv15"},
    )

    boot = auth_client.get("/api/tv/bootstrap", headers=tv_headers).json()
    na_boot = next(p for p in boot["profiles"] if p["id"] == "na")
    unlocked_ids = {b["id"] for b in na_boot["badges"] if b["unlocked"]}
    assert {"first_quiz", "perfect_quiz", "stars_100", "first_gift"}.issubset(unlocked_ids)
    assert na_boot["badges_unlocked"] == len(unlocked_ids)


def test_telegram_quick_reward_commands_without_code(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    from unittest.mock import patch

    from app.integrations.telegram_bot import TelegramBotWorker

    app_instance = auth_client.app
    auth_client.post(
        "/api/rewards/stars/adjust",
        json={"child_id": "na", "delta": 120, "reason": "Thưởng"},
    )
    gift = auth_client.post(
        "/api/rewards/items",
        json={
            "title": "Que kem dâu",
            "icon": "🍦",
            "star_cost": 40,
            "reward_type": "physical",
            "enabled": True,
        },
    ).json()
    rd1 = auth_client.post(
        "/api/tv/rewards/redeem",
        headers=tv_headers,
        json={"child_id": "na", "reward_id": gift["id"]},
    ).json()["id"]

    worker = TelegramBotWorker(app_instance.state)
    sent: list[str] = []

    async def fake_send(text: str, reply_markup: dict | None = None) -> bool:
        sent.append(text)
        return True

    async def run_checks() -> None:
        with patch.object(worker, "send_message", new=fake_send):
            await worker._handle_update(
                {"message": {"chat": {"id": "123"}, "text": "/qua"}},
                {"123"},
                None,  # type: ignore[arg-type]
                "tok",
            )
            assert "1. Bé Na" in sent[-1]
            # Bare /trao when only 1 pending
            await worker._handle_update(
                {"message": {"chat": {"id": "123"}, "text": "/trao"}},
                {"123"},
                None,  # type: ignore[arg-type]
                "tok",
            )
            assert "Đã trao" in sent[-1]
            row1 = await app_instance.state.db.fetch_one(
                "SELECT status FROM reward_redemptions WHERE id = ?", (rd1,)
            )
            assert row1 is not None and row1["status"] == "fulfilled"

    auth_client.portal.call(run_checks)
