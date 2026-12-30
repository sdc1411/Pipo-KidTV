"""Phase 1 tests: multi-family schema, legacy DB migration, users/families, and Principal auth."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.db.database import OWNER_FAMILY_ID, OWNER_USER_ID, Database
from app.main import create_app
from app.security import (
    Principal,
    hash_device_token,
    hash_secret,
    require_active_family,
    require_owner,
    require_super,
)


def _create_legacy_db(db_path: Path, admin_pw: str, tv_token: str) -> None:
    """Create a realistic pre-multifamily SQLite database matching the old schema."""
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(
            """
            CREATE TABLE system_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE child_profiles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                grade TEXT NOT NULL,
                grade_group TEXT NOT NULL,
                quiz_grades_json TEXT NOT NULL DEFAULT '[]',
                avatar TEXT NOT NULL DEFAULT '👧',
                avatar_url TEXT NOT NULL DEFAULT '',
                color TEXT NOT NULL DEFAULT '#E41E66',
                bg_soft TEXT NOT NULL DEFAULT '#FCE7F3',
                stars INTEGER NOT NULL DEFAULT 0,
                streak INTEGER NOT NULL DEFAULT 0,
                last_active_date TEXT,
                unlock_mode TEXT NOT NULL DEFAULT 'session',
                require_quiz_to_unlock INTEGER NOT NULL DEFAULT 1,
                questions_to_unlock INTEGER NOT NULL DEFAULT 5,
                session_duration_min INTEGER NOT NULL DEFAULT 30,
                wrong_penalty_extra_q INTEGER NOT NULL DEFAULT 1,
                wrong_lock_sec INTEGER NOT NULL DEFAULT 2,
                weekday_limit_min INTEGER NOT NULL DEFAULT 60,
                weekend_limit_min INTEGER NOT NULL DEFAULT 120,
                max_overtime_per_day INTEGER NOT NULL DEFAULT 2,
                allow_earn_by_quiz INTEGER NOT NULL DEFAULT 1,
                child_pin_enabled INTEGER NOT NULL DEFAULT 0,
                child_pin TEXT NOT NULL DEFAULT '',
                child_pin_length INTEGER NOT NULL DEFAULT 0,
                notify_on_unlock INTEGER NOT NULL DEFAULT 1,
                star_reward_target INTEGER NOT NULL DEFAULT 50,
                star_reward_min INTEGER NOT NULL DEFAULT 15,
                subject_weights_json TEXT NOT NULL DEFAULT '{}',
                pinned_exam_packs_json TEXT NOT NULL DEFAULT '[]',
                sort_order INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE blocked_schedules (
                id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                label TEXT NOT NULL,
                start_hhmm TEXT NOT NULL,
                end_hhmm TEXT NOT NULL,
                days_mask INTEGER NOT NULL DEFAULT 127,
                enabled INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE tv_apps (
                package_name TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                is_system_locked INTEGER NOT NULL DEFAULT 0,
                last_seen_at TEXT NOT NULL
            );
            CREATE TABLE child_app_rules (
                child_id TEXT NOT NULL,
                package_name TEXT NOT NULL,
                allowed INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (child_id, package_name),
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE,
                FOREIGN KEY (package_name) REFERENCES tv_apps(package_name) ON DELETE CASCADE
            );
            CREATE TABLE subjects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT '📘',
                color TEXT NOT NULL DEFAULT '#E41E66',
                bg TEXT NOT NULL DEFAULT '#FCE7F3',
                tts_enabled INTEGER NOT NULL DEFAULT 0,
                is_builtin INTEGER NOT NULL DEFAULT 0,
                has_generator INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE questions (
                id TEXT PRIMARY KEY,
                subject_id TEXT NOT NULL,
                grade_group TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT 'Tổng hợp',
                prompt TEXT NOT NULL,
                options_json TEXT NOT NULL,
                answer_index INTEGER NOT NULL,
                explain TEXT NOT NULL DEFAULT '',
                tts_text TEXT,
                image_url TEXT,
                exam_pack TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'manual',
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );
            CREATE TABLE daily_usage (
                date_str TEXT NOT NULL,
                child_id TEXT NOT NULL,
                used_seconds INTEGER NOT NULL DEFAULT 0,
                sessions_unlocked INTEGER NOT NULL DEFAULT 0,
                overtime_requests_count INTEGER NOT NULL DEFAULT 0,
                bonus_minutes_granted INTEGER NOT NULL DEFAULT 0,
                session_expires_at TEXT,
                PRIMARY KEY (date_str, child_id),
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE overtime_requests (
                id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                device_id TEXT NOT NULL DEFAULT '',
                requested_minutes INTEGER NOT NULL,
                approved_minutes INTEGER,
                reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                decided_by TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE tv_messages (
                id TEXT PRIMARY KEY,
                sender TEXT NOT NULL DEFAULT 'Bố Mẹ',
                device_id TEXT NOT NULL DEFAULT '',
                text TEXT NOT NULL,
                display_type TEXT NOT NULL DEFAULT 'banner',
                tts INTEGER NOT NULL DEFAULT 0,
                duration_sec INTEGER NOT NULL DEFAULT 20,
                status TEXT NOT NULL DEFAULT 'sent',
                acked_by TEXT,
                created_at TEXT NOT NULL,
                acked_at TEXT
            );
            CREATE TABLE message_templates (
                id TEXT PRIMARY KEY,
                emoji TEXT NOT NULL DEFAULT '💬',
                text TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE quiz_attempts (
                id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                subject_id TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT '',
                question_id TEXT NOT NULL,
                is_correct INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE push_subscriptions (
                id TEXT PRIMARY KEY,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                user_agent TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE ai_connections (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                provider TEXT NOT NULL CHECK (provider IN ('gemini', 'openai', 'claude')),
                api_key TEXT NOT NULL,
                key_tail TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL,
                thinking_level TEXT NOT NULL DEFAULT '',
                priority INTEGER NOT NULL DEFAULT 1,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_test_status TEXT,
                last_tested_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE seen_usage_reports (
                report_id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                date_str TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE daily_app_usage (
                date_str TEXT NOT NULL,
                child_id TEXT NOT NULL,
                package_name TEXT NOT NULL,
                app_label TEXT NOT NULL DEFAULT '',
                used_seconds INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (date_str, child_id, package_name),
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE devices (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                device_type TEXT NOT NULL DEFAULT 'tv' CHECK (device_type IN ('tv', 'phone', 'tablet')),
                token_hash TEXT NOT NULL,
                token_enc TEXT NOT NULL DEFAULT '',
                ip_address TEXT NOT NULL DEFAULT '',
                apk_version TEXT,
                is_default INTEGER NOT NULL DEFAULT 0,
                last_seen_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE reward_items (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT '🎁',
                description TEXT NOT NULL DEFAULT '',
                star_cost INTEGER NOT NULL CHECK (star_cost >= 1),
                reward_type TEXT NOT NULL DEFAULT 'physical' CHECK (reward_type IN ('physical', 'tv_minutes')),
                minutes_value INTEGER NOT NULL DEFAULT 0,
                child_id TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE reward_redemptions (
                id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                reward_id TEXT NOT NULL DEFAULT '',
                device_id TEXT NOT NULL DEFAULT '',
                reward_title TEXT NOT NULL,
                reward_icon TEXT NOT NULL DEFAULT '🎁',
                reward_type TEXT NOT NULL DEFAULT 'physical',
                star_cost INTEGER NOT NULL,
                minutes_value INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'fulfilled', 'rejected')),
                decided_by TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE star_transactions (
                id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                delta INTEGER NOT NULL,
                balance_after INTEGER NOT NULL,
                source TEXT NOT NULL DEFAULT 'manual',
                reason TEXT NOT NULL DEFAULT '',
                ref_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            );
            CREATE TABLE device_pairing_codes (
                code_hash TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            );
            CREATE TABLE seen_quiz_submissions (
                submission_id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        ts = "2026-12-01T10:00:00+07:00"
        con.executemany(
            "INSERT INTO system_settings (key, value, updated_at) VALUES (?, ?, ?)",
            [
                ("secret_key", "legacy-secret-key-for-test-12345", ts),
                ("tv_token", tv_token, ts),
                ("admin_password_hash", hash_secret(admin_pw), ts),
                ("parent_pin_hash", hash_secret("2468"), ts),
                ("parent_pin_length", "4", ts),
                ("warn1_min", "7", ts),
                ("telegram_token", "legacy-plain-tg-token", ts),
            ],
        )
        con.execute(
            """
            INSERT INTO child_profiles (id, name, grade, grade_group, stars, created_at)
            VALUES ('kid_legacy', 'Bé Cũ', 'Lớp 3', 'Lớp 3', 42, ?)
            """,
            (ts,),
        )
        con.execute(
            "INSERT INTO tv_apps (package_name, label, is_system_locked, last_seen_at) VALUES ('com.fptplay.activity', 'FPT Play', 0, ?)",
            (ts,),
        )
        con.execute(
            "INSERT INTO child_app_rules (child_id, package_name, allowed) VALUES ('kid_legacy', 'com.fptplay.activity', 1)"
        )
        con.execute(
            "INSERT INTO devices (id, name, device_type, token_hash, is_default, created_at) VALUES ('dev_default', 'FPT Play 650', 'tv', ?, 1, ?)",
            (hash_device_token(tv_token), ts),
        )
        con.execute(
            "INSERT INTO subjects (id, name, created_at) VALUES ('math', 'Toán', ?)",
            (ts,),
        )
        con.execute(
            """
            INSERT INTO questions (id, subject_id, grade_group, topic, prompt, options_json, answer_index, created_at)
            VALUES ('q_leg', 'math', 'Lớp 3', 'Cộng', '1+1=?', '["1","2","3","4"]', 1, ?)
            """,
            (ts,),
        )
        con.execute(
            "INSERT INTO reward_items (id, title, star_cost, created_at) VALUES ('rw_leg', 'Kem', 20, ?)",
            (ts,),
        )
        con.commit()
    finally:
        con.close()


def test_fresh_db_creates_multifamily_schema(auth_client: TestClient, app_instance) -> None:
    db: Database = app_instance.state.db

    async def inspect() -> dict:
        fam = await db.fetch_one("SELECT * FROM families WHERE id = ?", (OWNER_FAMILY_ID,))
        usr = await db.fetch_one("SELECT * FROM users WHERE id = ?", (OWNER_USER_ID,))
        mig = await db.fetch_one("SELECT version FROM schema_migrations WHERE version = 1")
        fset = await db.get_all_family_settings(OWNER_FAMILY_ID)
        tv_pk = await db.fetch_all("PRAGMA table_info(tv_apps)")
        fk = await db.fetch_all("PRAGMA foreign_key_check")
        return {
            "fam": fam,
            "usr": usr,
            "mig": mig,
            "fset": fset,
            "tv_pk": [c["name"] for c in sorted(tv_pk, key=lambda x: x["pk"]) if c["pk"] > 0],
            "fk": fk,
        }

    info = auth_client.portal.call(inspect)
    assert info["fam"]["id"] == OWNER_FAMILY_ID
    assert info["fam"]["status"] == "active"
    assert info["usr"]["username"] == "admin"
    assert info["usr"]["role"] == "super_admin"
    assert info["mig"]["version"] == 1
    assert "parent_pin_hash" in info["fset"]
    assert info["fset"]["ai_routing"] == "own_first"
    assert info["tv_pk"] == ["family_id", "package_name"]
    assert info["fk"] == []


def test_legacy_db_migration_backup_and_compatibility(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_prod.db"
    _create_legacy_db(db_path, admin_pw="old-admin-pass", tv_token="old-tv-tok-999")

    cfg = Settings(
        db_path=db_path,
        media_dir=tmp_path / "media",
        static_dir=tmp_path / "no_static",
        apk_dir=tmp_path / "releases",
        enable_background_workers=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        # 1. Automatic pre-migration backup created
        bak = tmp_path / "legacy_prod.db.pre-multifamily.bak"
        assert bak.is_file()

        # 2. Existing admin password still works via login (explicit & default username)
        r_login = client.post("/api/auth/login", json={"username": "ADMIN", "password": "old-admin-pass"})
        assert r_login.status_code == 200
        assert r_login.json()["user"]["role"] == "super_admin"

        # 3. Legacy TV token still works on bootstrap
        r_boot = client.get("/api/tv/bootstrap", headers={"X-TV-Token": "old-tv-tok-999"})
        assert r_boot.status_code == 200
        assert any(p["id"] == "kid_legacy" for p in r_boot.json()["profiles"])

        # 4. Verify migrated data, composite PK, encrypted family_settings & FK integrity
        db: Database = app.state.db

        async def check_migrated() -> None:
            child = await db.fetch_one("SELECT family_id, stars FROM child_profiles WHERE id = 'kid_legacy'")
            assert child == {"family_id": OWNER_FAMILY_ID, "stars": 42}
            app_row = await db.fetch_one("SELECT family_id, package_name FROM tv_apps")
            assert app_row == {"family_id": OWNER_FAMILY_ID, "package_name": "com.fptplay.activity"}
            rule_row = await db.fetch_one("SELECT family_id, child_id, allowed FROM child_app_rules")
            assert rule_row == {"family_id": OWNER_FAMILY_ID, "child_id": "kid_legacy", "allowed": 1}
            assert await db.get_family_setting(OWNER_FAMILY_ID, "warn1_min") == "7"
            assert await db.get_family_setting(OWNER_FAMILY_ID, "telegram_token") == "legacy-plain-tg-token"
            raw_tg = await db.fetch_one(
                "SELECT value FROM family_settings WHERE family_id = ? AND key = 'telegram_token'",
                (OWNER_FAMILY_ID,),
            )
            assert raw_tg and raw_tg["value"].startswith("enc:v1:")
            assert await db.fetch_all("PRAGMA foreign_key_check") == []

            # Re-running init_db must be idempotent
            await db.init_db()
            assert await db.fetch_all("PRAGMA foreign_key_check") == []
            cnt = await db.fetch_one("SELECT COUNT(*) AS c FROM tv_apps WHERE family_id = ?", (OWNER_FAMILY_ID,))
            assert int(cnt["c"]) == 1

        client.portal.call(check_migrated)


def test_users_roles_me_and_scoped_session_revocation(tmp_path: Path) -> None:
    cfg = Settings(
        db_path=tmp_path / "roles.db",
        media_dir=tmp_path / "media",
        static_dir=tmp_path / "no_static",
        apk_dir=tmp_path / "releases",
        initial_admin_password="super-password-1",
        enable_background_workers=False,
    )
    app = create_app(cfg)

    # Register temporary probe routes to verify role/status dependencies directly
    probe = APIRouter(prefix="/api/_probe")

    @probe.get("/owner")
    async def _owner_only(_p: Principal = Depends(require_owner)) -> dict:
        return {"ok": True}

    @probe.get("/super")
    async def _super_only(_p: Principal = Depends(require_super)) -> dict:
        return {"ok": True}

    @probe.get("/active")
    async def _active_only(_p: Principal = Depends(require_active_family)) -> dict:
        return {"ok": True}

    app.include_router(probe)

    with TestClient(app) as client:
        db: Database = app.state.db

        async def seed_family_b() -> None:
            ts = "2026-12-30T10:00:00+07:00"
            await db.conn.execute(
                """
                INSERT INTO families (id, name, status, max_children, max_devices, ai_monthly_quota, expires_at, created_at)
                VALUES ('fam_b', 'Nhà anh Minh', 'active', 3, 4, 10, '2027-12-30', ?)
                """,
                (ts,),
            )
            await db.conn.execute(
                """
                INSERT INTO users (id, family_id, username, display_name, avatar_emoji, role, password_hash, active, created_at)
                VALUES
                    ('usr_owner_b', 'fam_b', 'bo.minh', 'Bố Minh', '👨', 'owner', ?, 1, ?),
                    ('usr_mem_b', 'fam_b', 'me.lan', 'Mẹ Lan', '👩', 'member', ?, 1, ?),
                    ('usr_disabled', 'fam_b', 'ba.ngoai', 'Bà Ngoại', '👵', 'member', ?, 0, ?)
                """,
                (hash_secret("pass-owner"), ts, hash_secret("pass-member"), ts, hash_secret("pass-disabled"), ts),
            )
            await db.conn.commit()

        client.portal.call(seed_family_b)

        # Disabled user cannot log in
        assert client.post("/api/auth/login", json={"username": "ba.ngoai", "password": "pass-disabled"}).status_code == 403

        # Login as owner B and member B
        r_owner = client.post("/api/auth/login", json={"username": "Bo.Minh", "password": "pass-owner"})
        assert r_owner.status_code == 200
        tok_owner = r_owner.json()["token"]
        h_owner = {"Authorization": f"Bearer {tok_owner}"}

        r_mem1 = client.post("/api/auth/login", json={"username": "me.lan", "password": "pass-member"})
        assert r_mem1.status_code == 200
        tok_mem1 = r_mem1.json()["token"]
        h_mem1 = {"Authorization": f"Bearer {tok_mem1}"}

        r_mem2 = client.post("/api/auth/login", json={"username": "me.lan", "password": "pass-member"})
        tok_mem2 = r_mem2.json()["token"]
        h_mem2 = {"Authorization": f"Bearer {tok_mem2}"}
        client.cookies.clear()

        # Verify /api/auth/me shape & permissions
        me_owner = client.get("/api/auth/me", headers=h_owner).json()
        assert me_owner["family"]["name"] == "Nhà anh Minh"
        assert me_owner["family"]["limits"] == {"max_children": 3, "max_devices": 4, "ai_monthly_quota": 10}
        assert me_owner["permissions"]["manage_members"] is True
        assert me_owner["permissions"]["manage_platform"] is False

        me_mem = client.get("/api/auth/me", headers=h_mem1).json()
        assert me_mem["permissions"]["manage_members"] is False
        assert me_mem["permissions"]["manage_family_settings"] is False
        assert me_mem["permissions"]["operate_daily"] is True

        # PATCH /api/auth/me updates display name & emoji
        patched = client.patch(
            "/api/auth/me",
            headers=h_mem1,
            json={"display_name": "Mẹ Lan Yêu", "avatar_emoji": "🌸"},
        )
        assert patched.status_code == 200
        assert patched.json()["user"]["display_name"] == "Mẹ Lan Yêu"
        assert patched.json()["user"]["avatar_emoji"] == "🌸"

        # Role probes
        assert client.get("/api/_probe/owner", headers=h_mem1).status_code == 403
        assert client.get("/api/_probe/owner", headers=h_owner).status_code == 200
        assert client.get("/api/_probe/super", headers=h_owner).status_code == 403
        assert client.get("/api/_probe/active", headers=h_owner).status_code == 200

        # Suspended family fails active guard
        client.portal.call(db.execute, "UPDATE families SET status = 'suspended' WHERE id = 'fam_b'")
        assert client.get("/api/_probe/active", headers=h_owner).status_code == 403
        client.portal.call(db.execute, "UPDATE families SET status = 'active' WHERE id = 'fam_b'")

        # Open WS for owner and member's other tab; changing member's password closes ONLY member's old WS/session
        with (
            client.websocket_connect(f"/ws/parent?token={tok_owner}") as ws_owner,
            client.websocket_connect(f"/ws/parent?token={tok_mem2}") as ws_mem2,
        ):
            ws_owner.receive_json()
            ws_mem2.receive_json()

            ch = client.post(
                "/api/auth/change-password",
                headers=h_mem1,
                json={"current_password": "pass-member", "new_password": "new-member-password"},
            )
            assert ch.status_code == 200
            client.cookies.clear()

            # Owner socket & token remain alive
            ws_owner.send_json({"event": "ping"})
            assert ws_owner.receive_json()["event"] == "pong"
            assert client.get("/api/auth/me", headers=h_owner).status_code == 200

            # Member's old socket and old session are revoked
            with pytest.raises(WebSocketDisconnect) as closed:
                ws_mem2.receive_json()
            assert closed.value.code == 4401
            assert client.get("/api/auth/me", headers=h_mem2).status_code == 401

        # Disabling active user immediately revokes existing session
        new_tok_mem = ch.json()["token"]
        client.portal.call(db.execute, "UPDATE users SET active = 0 WHERE id = 'usr_mem_b'")
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_tok_mem}"}).status_code == 401
