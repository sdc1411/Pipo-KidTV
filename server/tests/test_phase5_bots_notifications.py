"""Phase 5 tests: per-family BotManager, token uniqueness, bot isolation, Web Push & daily reports."""

from __future__ import annotations

import asyncio
import time
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.db.database import Database
from app.integrations.web_push import send_web_push
from app.security import hash_secret
from app.services import notify_parents
from app.timeutil import today_str


def _seed_families(client: TestClient, specs: list[tuple[str, str, str, str, str | None]]) -> dict[str, dict]:
    """specs: [(fam_id, fam_name, username, status, expires_at), ...]"""
    db: Database = client.app.state.db

    async def seed() -> None:
        ts = "2026-12-30T10:00:00+07:00"
        for fid, fname, uname, st, exp in specs:
            await db.conn.execute(
                """
                INSERT INTO families (id, name, status, max_children, max_devices, ai_monthly_quota, expires_at, created_at)
                VALUES (?, ?, ?, 5, 5, 20, ?, ?)
                """,
                (fid, fname, st, exp, ts),
            )
            await db.conn.execute(
                """
                INSERT INTO users (id, family_id, username, display_name, avatar_emoji, role, password_hash, active, created_at)
                VALUES (?, ?, ?, ?, '👨', 'owner', ?, 1, ?)
                """,
                (f"usr_{fid}", fid, uname, f"Chủ {fname}", hash_secret(f"pw-{uname}"), ts),
            )
        await db.conn.commit()
        for fid, *_ in specs:
            await db.set_family_setting(fid, "parent_pin_hash", hash_secret("1234"))
            await db.set_family_setting(fid, "parent_pin_length", "4")

    client.portal.call(seed)

    out: dict[str, dict] = {}
    for fid, _fname, uname, _st, _exp in specs:
        tok = client.post(
            "/api/auth/login", json={"username": uname, "password": f"pw-{uname}"}
        ).json()["token"]
        client.cookies.clear()
        out[fid] = {"token": tok, "headers": {"Authorization": f"Bearer {tok}"}}
    return out


class _DummyHttp:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def post(self, url: str, json: dict | None = None) -> None:
        self.calls.append({"url": url, "json": json or {}})


def test_bot_token_global_uniqueness_and_release(client: TestClient) -> None:
    fams = _seed_families(
        client,
        [
            ("fam_a", "Nhà A", "owner_a", "active", "2027-12-30"),
            ("fam_b", "Nhà B", "owner_b", "active", "2027-12-30"),
        ],
    )
    ha, hb = fams["fam_a"]["headers"], fams["fam_b"]["headers"]

    # Family A saves both Telegram and Zalo tokens
    r_a = client.patch(
        "/api/system/settings",
        headers=ha,
        json={
            "telegram_enabled": True,
            "telegram_token": "tg-token-unique-1111",
            "telegram_chat_ids": "1001",
            "zalo_enabled": True,
            "zalo_token": "zalo-token-unique-2222",
            "zalo_chat_ids": "2001",
        },
    )
    assert r_a.status_code == 200, r_a.text

    # Family B cannot claim the same Telegram token or Zalo token
    r_b_tg = client.patch(
        "/api/system/settings",
        headers=hb,
        json={"telegram_enabled": True, "telegram_token": "tg-token-unique-1111"},
    )
    assert r_b_tg.status_code == 409

    r_b_zalo = client.patch(
        "/api/system/settings",
        headers=hb,
        json={"zalo_enabled": True, "zalo_token": "zalo-token-unique-2222"},
    )
    assert r_b_zalo.status_code == 409

    # Family A updating its own settings with the same token still returns 200
    r_a_self = client.patch(
        "/api/system/settings",
        headers=ha,
        json={"telegram_token": "tg-token-unique-1111", "telegram_chat_ids": "1001,1002"},
    )
    assert r_a_self.status_code == 200

    # Once Family A clears its tokens, Family B can claim them
    r_a_clear = client.patch(
        "/api/system/settings",
        headers=ha,
        json={"telegram_token": "", "zalo_token": "", "telegram_enabled": False, "zalo_enabled": False},
    )
    assert r_a_clear.status_code == 200

    r_b_ok = client.patch(
        "/api/system/settings",
        headers=hb,
        json={
            "telegram_enabled": True,
            "telegram_token": "tg-token-unique-1111",
            "zalo_enabled": True,
            "zalo_token": "zalo-token-unique-2222",
        },
    )
    assert r_b_ok.status_code == 200


def test_parallel_family_bots_strict_isolation_and_audit(client: TestClient) -> None:
    fams = _seed_families(
        client,
        [
            ("fam_a", "Nhà A", "owner_a", "active", "2027-12-30"),
            ("fam_b", "Nhà B", "owner_b", "active", "2027-12-30"),
        ],
    )
    ha, hb = fams["fam_a"]["headers"], fams["fam_b"]["headers"]
    app_state = client.app.state
    bm = app_state.bot_manager

    child_a = client.post("/api/profiles", headers=ha, json={"name": "Bé Bông"}).json()
    dev_a = client.post("/api/devices", headers=ha, json={"name": "TV Phòng A", "device_type": "tv"}).json()
    tv_ha = {"X-TV-Token": dev_a["device_token"]}
    rw_a = client.post(
        "/api/rewards/items",
        headers=ha,
        json={"title": "Kem A", "icon": "🍦", "star_cost": 10, "reward_type": "physical"},
    ).json()
    client.post(
        "/api/rewards/stars/adjust",
        headers=ha,
        json={"child_id": child_a["id"], "delta": 50, "reason": "Thưởng"},
    )
    rd_a = client.post(
        "/api/tv/rewards/redeem", headers=tv_ha, json={"child_id": child_a["id"], "reward_id": rw_a["id"]}
    ).json()
    ot_a = client.post(
        "/api/tv/overtime-request", headers=tv_ha, json={"child_id": child_a["id"], "requested_minutes": 10}
    ).json()

    child_b = client.post("/api/profiles", headers=hb, json={"name": "Bé Bắp"}).json()
    dev_b = client.post("/api/devices", headers=hb, json={"name": "TV Phòng B", "device_type": "tv"}).json()
    tv_hb = {"X-TV-Token": dev_b["device_token"]}
    rw_b = client.post(
        "/api/rewards/items",
        headers=hb,
        json={"title": "Truyện B", "icon": "📖", "star_cost": 10, "reward_type": "physical"},
    ).json()
    client.post(
        "/api/rewards/stars/adjust",
        headers=hb,
        json={"child_id": child_b["id"], "delta": 50, "reason": "Thưởng"},
    )

    tg_a = bm.get_telegram_worker("fam_a")
    tg_b = bm.get_telegram_worker("fam_b")
    zl_a = bm.get_zalo_worker("fam_a")
    zl_b = bm.get_zalo_worker("fam_b")
    assert tg_a is not tg_b
    assert zl_a is not zl_b

    sent_a: list[str] = []
    sent_b: list[str] = []

    async def cap_a(text: str, reply_markup: dict | None = None) -> bool:
        sent_a.append(text)
        return True

    async def cap_b(text: str, reply_markup: dict | None = None) -> bool:
        sent_b.append(text)
        return True

    tg_a.send_message = cap_a  # type: ignore[method-assign]
    tg_b.send_message = cap_b  # type: ignore[method-assign]

    # TV B requests overtime and redeems reward -> ONLY Family B bots notified
    ot_b_mock = AsyncMock()
    rw_b_mock = AsyncMock()
    ot_a_mock = AsyncMock()
    rw_a_mock = AsyncMock()
    with (
        patch.object(tg_a, "notify_overtime_request", new=ot_a_mock),
        patch.object(tg_b, "notify_overtime_request", new=ot_b_mock),
        patch.object(tg_a, "notify_reward_redemption", new=rw_a_mock),
        patch.object(tg_b, "notify_reward_redemption", new=rw_b_mock),
    ):
        ot_b = client.post(
            "/api/tv/overtime-request", headers=tv_hb, json={"child_id": child_b["id"], "requested_minutes": 15}
        ).json()
        rd_b = client.post(
            "/api/tv/rewards/redeem", headers=tv_hb, json={"child_id": child_b["id"], "reward_id": rw_b["id"]}
        ).json()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and (ot_b_mock.await_count == 0 or rw_b_mock.await_count == 0):
            time.sleep(0.05)

    ot_b_mock.assert_awaited_once()
    rw_b_mock.assert_awaited_once()
    ot_a_mock.assert_not_awaited()
    rw_a_mock.assert_not_awaited()

    dummy = _DummyHttp()
    # Family A bot tries to approve/fulfill Family B's IDs -> rejected, Family B stays pending
    client.portal.call(
        tg_a._handle_update,
        {"update_id": 1, "message": {"chat": {"id": "1"}, "text": f"/duyet {ot_b['id']} 5"}},
        {"1"},
        dummy,
        "tok_a",
    )
    assert "Không duyệt được" in sent_a[-1]
    client.portal.call(
        tg_a._handle_update,
        {"update_id": 2, "message": {"chat": {"id": "1"}, "text": f"/trao {rd_b['id']}"}},
        {"1"},
        dummy,
        "tok_a",
    )
    assert "Không xác nhận được" in sent_a[-1]
    assert client.get("/api/overtime", headers=hb).json()["requests"][0]["status"] == "pending"
    assert client.get("/api/rewards/overview", headers=hb).json()["redemptions"][0]["status"] == "pending"

    # Family A bot runs full set of commands against Family A -> succeeds & records bot audit
    for idx, text in enumerate(
        [
            "/status",
            f"/duyet {ot_a['id']} 7",
            f"/trao {rd_a['id']}",
            "/nhan Ăn cơm nhé",
            "/khoa",
            '/them "Bé Bông" 10',
        ],
        start=10,
    ):
        client.portal.call(
            tg_a._handle_update,
            {"update_id": idx, "message": {"chat": {"id": "1"}, "text": text}},
            {"1"},
            dummy,
            "tok_a",
        )

    assert "TV Phòng A" in sent_a[2]
    assert "Đã duyệt +7 phút" in sent_a[3]
    assert "Đã trao" in sent_a[4]
    assert "Ăn cơm nhé" in sent_a[5]
    assert "khóa TV" in sent_a[6]
    assert "Đã cộng +10 phút cho Bé Bông" in sent_a[7]

    # Verify audit_log for Family A has actor_kind='bot' entries
    aud_a = client.get("/api/family/audit", headers=ha).json()["items"]
    bot_entries = [i for i in aud_a if i["actor_kind"] == "bot"]
    assert len(bot_entries) >= 5
    # Verify Family B audit_log has zero bot entries
    aud_b = client.get("/api/family/audit", headers=hb).json()["items"]
    assert [i for i in aud_b if i["actor_kind"] == "bot"] == []

    # Zalo bugfix check: /tuchoi rd_xxx rejects and refunds cleanly without TypeError
    zl_http = _DummyHttp()
    client.portal.call(
        zl_b._handle_update,
        {
            "message": {
                "message_id": "zm1",
                "chat": {"id": "z1", "chat_type": "PRIVATE"},
                "from": {"display_name": "Mẹ B"},
                "text": f"/tuchoi {rd_b['id']}",
            }
        },
        {"z1"},
        zl_http,
        "ztok_b",
    )
    assert "hủy đổi Truyện B" in zl_http.calls[-1]["json"]["text"]
    rd_b_after = client.get("/api/rewards/overview", headers=hb).json()["redemptions"][0]
    assert rd_b_after["status"] == "rejected"
    assert rd_b_after["decided_by"] == "zalo"


def test_bot_manager_lifecycle_reload_stop_and_cap(client: TestClient) -> None:
    fams = _seed_families(
        client,
        [
            ("fam_1", "Nhà 1", "owner_1", "active", "2027-12-30"),
            ("fam_2", "Nhà 2", "owner_2", "active", "2027-12-30"),
            ("fam_3", "Nhà 3", "owner_3", "active", "2027-12-30"),
        ],
    )
    bm = client.app.state.bot_manager
    orig_cap = client.app.state.db.settings.max_active_bots
    client.app.state.db.settings.max_active_bots = 2

    async def idle_loop(self) -> None:
        await self._stop_event.wait()

    try:
        for idx, fid in enumerate(("fam_1", "fam_2", "fam_3"), start=1):
            resp = client.patch(
                "/api/system/settings",
                headers=fams[fid]["headers"],
                json={"telegram_enabled": True, "telegram_token": f"tg-cap-token-{idx}"},
            )
            assert resp.status_code == 200

        async def run_lifecycle() -> None:
            with (
                patch("app.integrations.telegram_bot.TelegramBotWorker._run_loop", new=idle_loop),
                patch("app.integrations.zalo_bot.ZaloBotWorker._run_loop", new=idle_loop),
            ):
                await bm.start()
                counts = bm.active_counts()
                assert counts["total"] == 2
                assert counts["telegram"] == 2

                # Reload fam_1 replaces its task object with a new running task
                old_task = bm.get_telegram_worker("fam_1")._task
                await bm.reload_family("fam_1")
                new_task = bm.get_telegram_worker("fam_1")._task
                assert old_task is not None and old_task.cancelled()
                assert new_task is not None and not new_task.done()

                # Stop fam_1 frees one slot -> sync_all starts fam_3
                await bm.stop_family("fam_1")
                assert "fam_1" not in bm.telegram_workers
                await bm.sync_all()
                assert bm.active_counts()["total"] == 2
                assert "fam_3" in bm.telegram_workers

                await bm.stop()
                assert bm.active_counts()["total"] == 0

        client.portal.call(run_lifecycle)
    finally:
        client.app.state.db.settings.max_active_bots = orig_cap


def test_per_family_daily_report_expiry_warnings_and_inactive_suppression(client: TestClient) -> None:
    today_s = today_str()
    today_d = date.fromisoformat(today_s)
    exp_past = (today_d - timedelta(days=2)).isoformat()
    exp_7d = (today_d + timedelta(days=7)).isoformat()
    exp_ok = (today_d + timedelta(days=60)).isoformat()

    fams = _seed_families(
        client,
        [
            ("fam_a", "Nhà A", "owner_a", "active", exp_ok),
            ("fam_b", "Nhà B", "owner_b", "active", exp_ok),
            ("fam_c", "Nhà C", "owner_c", "expired", exp_past),
            ("fam_d", "Nhà D", "owner_d", "active", exp_7d),
        ],
    )
    ha, hb, hd = fams["fam_a"]["headers"], fams["fam_b"]["headers"], fams["fam_d"]["headers"]

    client.post("/api/profiles", headers=ha, json={"name": "Bé An"})
    client.post("/api/profiles", headers=hb, json={"name": "Bé Bình"})
    client.post("/api/profiles", headers=hd, json={"name": "Bé Dung"})

    assert client.patch("/api/system/settings", headers=ha, json={"daily_report_enabled": True, "daily_report_time": "00:00"}).status_code == 200
    assert client.patch("/api/system/settings", headers=hb, json={"daily_report_enabled": True, "daily_report_time": "23:59"}).status_code == 200
    assert client.patch("/api/system/settings", headers=hd, json={"daily_report_enabled": False}).status_code == 200

    async def configure_c() -> None:
        db = client.app.state.db
        await db.set_family_setting("fam_c", "daily_report_enabled", "true")
        await db.set_family_setting("fam_c", "daily_report_time", "00:00")
        await db.set_family_setting("fam_c", "web_push_enabled", "true")

    client.portal.call(configure_c)

    sent_by_fam: dict[str, list[str]] = {}

    async def fake_bm_send(family_id: str, text: str, reply_markup: dict | None = None) -> None:
        sent_by_fam.setdefault(family_id, []).append(text)

    async def run_checks() -> None:
        app_state = client.app.state
        with patch.object(app_state.bot_manager, "send_message", new=fake_bm_send):
            sent1 = await app_state.daily_report._check_once()
            assert sent1 is True
            await asyncio.sleep(0.1)

            # Second run must not duplicate report for A or warning for D
            sent2 = await app_state.daily_report._check_once()
            assert sent2 is False
            await asyncio.sleep(0.1)

        # Family A got its own daily report only (containing Bé An, not Bé Bình)
        assert len(sent_by_fam.get("fam_a", [])) == 1
        assert "Bé An" in sent_by_fam["fam_a"][0]
        assert "Bé Bình" not in sent_by_fam["fam_a"][0]

        # Family B not yet due (23:59) -> nothing sent
        assert sent_by_fam.get("fam_b", []) == []

        # Family C expired -> no report sent
        assert sent_by_fam.get("fam_c", []) == []

        # Family D expires in 7 days -> got exactly one expiry warning
        assert len(sent_by_fam.get("fam_d", [])) == 1
        assert "7 ngày" in sent_by_fam["fam_d"][0]

        # Direct notify_parents & non-force Web Push for inactive family C are suppressed
        tg_c = app_state.bot_manager.get_telegram_worker("fam_c")
        tg_c_sent: list[str] = []

        async def cap_c(text: str, reply_markup: dict | None = None) -> bool:
            tg_c_sent.append(text)
            return True

        tg_c.send_message = cap_c  # type: ignore[method-assign]
        notify_parents(app_state, "Should be blocked", family_id="fam_c")
        await asyncio.sleep(0.1)
        assert tg_c_sent == []

        push_res = await send_web_push(app_state.db, "T", "B", family_id="fam_c", force=False)
        assert push_res["ok"] is False
        assert "hết hạn" in push_res["detail"] or "tạm khóa" in push_res["detail"]

        # Inactive family C bot command is refused
        await tg_c._handle_update(
            {"update_id": 99, "message": {"chat": {"id": "1"}, "text": "/lock"}},
            {"1"},
            _DummyHttp(),
            "tok_c",
        )
        assert len(tg_c_sent) == 1
        assert "hết hạn" in tg_c_sent[0] or "tạm khóa" in tg_c_sent[0]

    client.portal.call(run_checks)
