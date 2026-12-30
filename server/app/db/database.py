from __future__ import annotations

import json
import secrets
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiosqlite

from app.config import Settings
from app.quiz.grades import normalize_grade
from app.quiz.seed_bank import SEED_PACKS, SEED_QUESTIONS
from app.security import (
    ENC_PREFIX,
    decrypt_at_rest,
    encrypt_at_rest,
    hash_device_token,
    hash_secret,
)
from app.timeutil import now_iso

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
OWNER_FAMILY_ID = "fam_owner"
OWNER_USER_ID = "usr_admin"
OWNER_USERNAME = "admin"
ENCRYPTED_SETTING_KEYS = frozenset(
    {"telegram_token", "zalo_token", "ai_api_key", "vapid_private_key", "google_client_secret"}
)
FAMILY_SETTING_KEYS = frozenset(
    {
        "parent_pin_hash",
        "parent_pin_length",
        "warn1_min",
        "warn2_min",
        "show_mini_timer",
        "tts_warning",
        "sfx_enabled",
        "tts_read_questions",
        "tts_read_explain",
        "daily_report_enabled",
        "daily_report_time",
        "daily_report_last_sent_date",
        "standby_sec",
        "hdmi_cec_enabled",
        "adult_auto_lock",
        "telegram_enabled",
        "telegram_token",
        "telegram_chat_ids",
        "zalo_enabled",
        "zalo_token",
        "zalo_chat_ids",
        "web_push_enabled",
        "ai_provider",
        "ai_model",
        "ai_api_key",
        "ai_routing",
    }
)

# Android TV boxes ship their settings screen under its own package name.
LOCKED_PACKAGES = frozenset(
    {
        "com.android.settings",
        "com.android.tv.settings",
        "com.google.android.packageinstaller",
        "com.android.packageinstaller",
    }
)
# Not locked, but a parent has to allow them explicitly.
DENIED_BY_DEFAULT_PACKAGES = frozenset({"com.android.vending"})


def is_allowed_by_default(package_name: str, is_system_locked: bool = False) -> bool:
    return not is_system_locked and package_name not in LOCKED_PACKAGES | DENIED_BY_DEFAULT_PACKAGES


DEFAULT_TV_APPS: list[tuple[str, str, int, int]] = [
    # (package_name, label, is_system_locked, default_allowed)
    ("com.android.settings", "Cài đặt hệ thống", 1, 0),
    ("com.google.android.packageinstaller", "Cài đặt gói APK", 1, 0),
    ("com.android.vending", "CH Play", 0, 0),
    ("com.google.android.youtube.tv", "YouTube", 0, 1),
    ("com.fptplay.activity", "FPT Play", 0, 1),
    ("com.pipo.karaoke.tv", "PipoKaraoke", 0, 1),
]

DEFAULT_REWARD_ITEMS: list[tuple[str, str, str, str, int, str, int, int]] = [
    # (id, title, icon, description, star_cost, reward_type, minutes_value, sort_order)
    ("rw_tv15", "+15 phút xem TV", "⏱️", "Tự động cộng ngay vào quỹ giờ xem hôm nay", 50, "tv_minutes", 15, 0),
    ("rw_cream", "1 cây kem mát lạnh", "🍦", "Đổi thưởng ngoài đời thực cùng Bố Mẹ", 40, "physical", 0, 1),
    ("rw_book", "1 cuốn truyện tranh", "📖", "Tự chọn 1 cuốn truyện bé thích cuối tuần", 80, "physical", 0, 2),
    ("rw_park", "Đi công viên cuối tuần", "🎡", "Cả nhà cùng đi chơi công viên", 120, "physical", 0, 3),
    ("rw_lego", "Bộ Lego mini", "🧱", "Quà lớn cho bé chăm chỉ tích sao", 200, "physical", 0, 4),
]

DEFAULT_MESSAGE_TEMPLATES: list[tuple[str, str, str, int]] = [
    ("tpl_eat", "🍚", "Đi ăn cơm thôi các con ơi!", 0),
    ("tpl_bath", "🚿", "Tắt TV đi tắm nhé!", 1),
    ("tpl_study", "📚", "Đến giờ làm bài tập rồi!", 2),
    ("tpl_sleep", "🌙", "Chuẩn bị đi ngủ thôi!", 3),
]

DEFAULT_SUBJECTS: list[tuple[str, str, str, str, str, int, int, int, int]] = [
    # (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order)
    ("math", "Toán", "📐", "#E41E66", "#FCE7F3", 0, 1, 1, 0),
    ("eng", "Tiếng Anh", "🔤", "#0284C7", "#E0F2FE", 1, 1, 0, 1),
    ("geo", "Địa lý", "🌍", "#48B158", "#DCFCE7", 0, 0, 0, 2),
    ("hist", "Lịch sử", "🏛️", "#F97316", "#FFEDD5", 0, 0, 0, 3),
    ("lit", "Văn học", "📖", "#8B5CF6", "#EDE9FE", 0, 0, 0, 4),
    ("sci", "Khoa học tự nhiên", "🔬", "#0D9488", "#CCFBF1", 0, 0, 0, 5),
    ("phys", "Vật lý", "⚡", "#2563EB", "#DBEAFE", 0, 0, 0, 6),
    ("chem", "Hóa học", "🧪", "#059669", "#D1FAE5", 0, 0, 0, 7),
    ("bio", "Sinh học", "🧬", "#16A34A", "#DCFCE7", 0, 0, 0, 8),
    ("cs", "Tin học", "💻", "#4F46E5", "#E0E7FF", 0, 0, 0, 9),
    ("tech", "Công nghệ", "⚙️", "#D97706", "#FEF3C7", 0, 0, 0, 10),
    ("ai", "Trí tuệ nhân tạo", "🤖", "#7C3AED", "#EDE9FE", 0, 0, 0, 11),
    ("music", "Âm nhạc", "🎵", "#EC4899", "#FCE7F3", 0, 0, 0, 12),
    ("life", "Kỹ năng sống", "🌱", "#65A30D", "#ECFCCB", 0, 0, 0, 13),
]

SUBJECT_NAME_ALIASES: dict[str, tuple[str, ...]] = {
    "lit": ("văn học", "ngữ văn", "môn văn"),
    "sci": ("khoa học tự nhiên", "khtn"),
    "phys": ("vật lý", "vật lí", "môn lý", "môn lí"),
    "chem": ("hóa học", "hoá học", "môn hóa", "môn hoá"),
    "bio": ("sinh học", "môn sinh"),
    "cs": ("tin học", "môn tin"),
    "tech": ("công nghệ", "môn công nghệ"),
    "ai": ("trí tuệ nhân tạo", "trí tuệ nhân tạo (ai)", "trí tuệ nhân tạo ai", "ai"),
    "music": ("âm nhạc", "môn âm nhạc"),
    "life": ("kỹ năng sống", "kĩ năng sống"),
}


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db_path = settings.db_path
        self._conn: aiosqlite.Connection | None = None
        self._secret_key: str = ""

    def encrypt_value(self, plain: str) -> str:
        return encrypt_at_rest(plain, self._secret_key)

    def decrypt_value(self, stored: str) -> str:
        return decrypt_at_rest(stored, self._secret_key)

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database has not been initialized.")
        return self._conn

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        # SQLite's own LOWER/LIKE only fold ASCII, so "Đ" would not match "đ".
        await self._conn.create_function("py_lower", 1, lambda s: str(s or "").lower(), deterministic=True)
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await self.init_db()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def backup_to_file(self, dest_path: Path) -> None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(dest_path) as target_conn:
            await self.conn.backup(target_conn)

    async def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        async with self.conn.execute(sql, params) as cur:
            row = await cur.fetchone()
            return dict(row) if row is not None else None

    async def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    async def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        await self.conn.execute(sql, params)
        await self.conn.commit()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """All-or-nothing writes on a connection of their own.

        Every request shares `conn`, so a rollback() there would also discard what other
        requests have written but not committed yet.
        """
        # Release a write lock the shared connection may still hold.
        await self.conn.commit()
        con = await aiosqlite.connect(self.db_path, isolation_level=None)
        try:
            con.row_factory = aiosqlite.Row
            await con.execute("PRAGMA foreign_keys=ON")
            await con.execute("PRAGMA busy_timeout=5000")
            await con.execute("BEGIN IMMEDIATE")
            try:
                yield con
            except BaseException:
                await con.rollback()
                raise
            await con.commit()
        finally:
            await con.close()

    async def get_setting(self, key: str, default: str = "") -> str:
        row = await self.fetch_one("SELECT value FROM system_settings WHERE key = ?", (key,))
        if row is None:
            return default
        val = row["value"]
        if key in ENCRYPTED_SETTING_KEYS:
            return self.decrypt_value(val)
        return val

    async def set_setting(self, key: str, value: str) -> None:
        ts = now_iso(self.settings.timezone)
        raw = str(value)
        stored = self.encrypt_value(raw) if (key in ENCRYPTED_SETTING_KEYS and raw) else raw
        await self.conn.execute(
            """
            INSERT INTO system_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, stored, ts),
        )
        # Keep owner user's password_hash in sync when admin_password_hash is updated directly.
        if key == "admin_password_hash":
            try:
                await self.conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (raw, OWNER_USER_ID),
                )
            except aiosqlite.OperationalError:
                pass
        elif key in FAMILY_SETTING_KEYS:
            try:
                await self.conn.execute(
                    """
                    INSERT INTO family_settings (family_id, key, value, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(family_id, key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (OWNER_FAMILY_ID, key, stored, ts),
                )
            except aiosqlite.OperationalError:
                pass
        await self.conn.commit()

    async def get_all_settings(self) -> dict[str, str]:
        rows = await self.fetch_all("SELECT key, value FROM system_settings")
        out: dict[str, str] = {}
        for r in rows:
            k, v = r["key"], r["value"]
            out[k] = self.decrypt_value(v) if k in ENCRYPTED_SETTING_KEYS else v
        return out

    async def get_family_setting(self, family_id: str, key: str, default: str = "") -> str:
        row = await self.fetch_one(
            "SELECT value FROM family_settings WHERE family_id = ? AND key = ?",
            (family_id, key),
        )
        if row is None:
            return default
        val = row["value"]
        if key in ENCRYPTED_SETTING_KEYS:
            return self.decrypt_value(val)
        return val

    async def set_family_setting(self, family_id: str, key: str, value: str) -> None:
        ts = now_iso(self.settings.timezone)
        raw = str(value)
        stored = self.encrypt_value(raw) if (key in ENCRYPTED_SETTING_KEYS and raw) else raw
        await self.conn.execute(
            """
            INSERT INTO family_settings (family_id, key, value, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(family_id, key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (family_id, key, stored, ts),
        )
        await self.conn.commit()

    async def get_all_family_settings(self, family_id: str) -> dict[str, str]:
        rows = await self.fetch_all(
            "SELECT key, value FROM family_settings WHERE family_id = ?",
            (family_id,),
        )
        out: dict[str, str] = {}
        for r in rows:
            k, v = r["key"], r["value"]
            out[k] = self.decrypt_value(v) if k in ENCRYPTED_SETTING_KEYS else v
        return out

    async def init_db(self) -> None:
        await self._backup_legacy_db_if_needed()
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        await self.conn.executescript(schema_sql)
        await self.conn.commit()
        await self._migrate_columns()
        await self._apply_multifamily_migration()
        await self._migrate_users_google_email()
        await self._seed_defaults()

    async def _backup_legacy_db_if_needed(self) -> None:
        tables = {
            r["name"]
            for r in await self.fetch_all("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "system_settings" in tables and "families" not in tables and self.db_path.is_file():
            bak_path = self.db_path.with_name(f"{self.db_path.name}.pre-multifamily.bak")
            if not bak_path.exists():
                await self.conn.commit()
                shutil.copy2(self.db_path, bak_path)

    async def _ensure_column(self, table: str, column: str, col_def: str) -> bool:
        cols = {c["name"] for c in await self.fetch_all(f"PRAGMA table_info({table})")}
        if column in cols:
            return False
        await self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")
        return True

    async def _apply_multifamily_migration(self) -> None:
        ts = now_iso(self.settings.timezone)

        # Ensure owner family exists before adding/populating FK-linked rows
        await self.conn.execute(
            """
            INSERT OR IGNORE INTO families (
                id, name, status, max_children, max_devices, ai_monthly_quota,
                expires_at, notes, created_at
            ) VALUES (?, 'Gia đình của tôi', 'active', 99, 99, 999, NULL, 'Gia đình chủ hệ thống', ?)
            """,
            (OWNER_FAMILY_ID, ts),
        )
        await self.conn.commit()

        # Required NOT NULL family_id columns (isolated per family)
        for tbl in (
            "child_profiles",
            "devices",
            "device_pairing_codes",
            "reward_items",
            "reward_redemptions",
            "star_transactions",
            "overtime_requests",
            "tv_messages",
            "message_templates",
            "push_subscriptions",
        ):
            await self._ensure_column(tbl, "family_id", f"TEXT NOT NULL DEFAULT '{OWNER_FAMILY_ID}'")

        await self._ensure_column("push_subscriptions", "user_id", "TEXT NOT NULL DEFAULT ''")

        # Nullable family_id columns (NULL = shared/global)
        for tbl in ("subjects", "questions", "ai_connections"):
            await self._ensure_column(tbl, "family_id", "TEXT")

        # Actor attribution columns
        await self._ensure_column("overtime_requests", "decided_by_name", "TEXT NOT NULL DEFAULT ''")
        await self._ensure_column("reward_redemptions", "decided_by_name", "TEXT NOT NULL DEFAULT ''")
        await self._ensure_column("star_transactions", "actor_user_id", "TEXT NOT NULL DEFAULT ''")
        await self._ensure_column("star_transactions", "actor_name", "TEXT NOT NULL DEFAULT ''")
        await self._ensure_column("reward_items", "created_by", "TEXT NOT NULL DEFAULT ''")
        await self._ensure_column("reward_items", "created_by_name", "TEXT NOT NULL DEFAULT ''")
        await self.conn.commit()

        # Rebuild tv_apps & child_app_rules to composite PK (family_id, package_name)
        tv_apps_cols = {c["name"] for c in await self.fetch_all("PRAGMA table_info(tv_apps)")}
        if "family_id" not in tv_apps_cols:
            await self.conn.commit()
            await self.conn.execute("PRAGMA foreign_keys=OFF")
            try:
                await self.conn.execute("BEGIN")
                await self.conn.execute(
                    """
                    CREATE TABLE tv_apps_new (
                        family_id TEXT NOT NULL DEFAULT 'fam_owner',
                        package_name TEXT NOT NULL,
                        label TEXT NOT NULL,
                        is_system_locked INTEGER NOT NULL DEFAULT 0,
                        last_seen_at TEXT NOT NULL,
                        PRIMARY KEY (family_id, package_name)
                    )
                    """
                )
                await self.conn.execute(
                    """
                    INSERT INTO tv_apps_new (family_id, package_name, label, is_system_locked, last_seen_at)
                    SELECT ?, package_name, label, is_system_locked, last_seen_at FROM tv_apps
                    """,
                    (OWNER_FAMILY_ID,),
                )
                await self.conn.execute(
                    """
                    CREATE TABLE child_app_rules_new (
                        family_id TEXT NOT NULL DEFAULT 'fam_owner',
                        child_id TEXT NOT NULL,
                        package_name TEXT NOT NULL,
                        allowed INTEGER NOT NULL DEFAULT 1,
                        PRIMARY KEY (child_id, package_name),
                        FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE,
                        FOREIGN KEY (family_id, package_name) REFERENCES tv_apps(family_id, package_name) ON DELETE CASCADE
                    )
                    """
                )
                await self.conn.execute(
                    """
                    INSERT INTO child_app_rules_new (family_id, child_id, package_name, allowed)
                    SELECT COALESCE(cp.family_id, ?), r.child_id, r.package_name, r.allowed
                    FROM child_app_rules r
                    LEFT JOIN child_profiles cp ON cp.id = r.child_id
                    """,
                    (OWNER_FAMILY_ID,),
                )
                await self.conn.execute("DROP TABLE child_app_rules")
                await self.conn.execute("DROP TABLE tv_apps")
                await self.conn.execute("ALTER TABLE tv_apps_new RENAME TO tv_apps")
                await self.conn.execute("ALTER TABLE child_app_rules_new RENAME TO child_app_rules")
                await self.conn.commit()
            except Exception:
                await self.conn.rollback()
                raise
            finally:
                await self.conn.execute("PRAGMA foreign_keys=ON")

        # Create family_id indexes after columns are guaranteed to exist
        family_indexes = (
            "CREATE INDEX IF NOT EXISTS idx_child_profiles_family ON child_profiles(family_id, archived, sort_order)",
            "CREATE INDEX IF NOT EXISTS idx_devices_family ON devices(family_id)",
            "CREATE INDEX IF NOT EXISTS idx_pairing_codes_family ON device_pairing_codes(family_id)",
            "CREATE INDEX IF NOT EXISTS idx_reward_items_family ON reward_items(family_id)",
            "CREATE INDEX IF NOT EXISTS idx_reward_redemptions_family ON reward_redemptions(family_id, status, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_star_transactions_family ON star_transactions(family_id, child_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_overtime_family ON overtime_requests(family_id, status, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_tv_messages_family ON tv_messages(family_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_message_templates_family ON message_templates(family_id)",
            "CREATE INDEX IF NOT EXISTS idx_push_subscriptions_family ON push_subscriptions(family_id)",
            "CREATE INDEX IF NOT EXISTS idx_subjects_family ON subjects(family_id)",
            "CREATE INDEX IF NOT EXISTS idx_questions_family ON questions(family_id, subject_id, grade_group, enabled)",
            "CREATE INDEX IF NOT EXISTS idx_ai_connections_family ON ai_connections(family_id, enabled, priority)",
        )
        for idx_sql in family_indexes:
            await self.conn.execute(idx_sql)

        # Copy existing per-family settings from system_settings into family_settings(fam_owner)
        fam_keys = sorted(FAMILY_SETTING_KEYS)
        placeholders = ",".join("?" for _ in fam_keys)
        await self.conn.execute(
            f"""
            INSERT OR IGNORE INTO family_settings (family_id, key, value, updated_at)
            SELECT ?, key, value, updated_at
            FROM system_settings
            WHERE key IN ({placeholders})
            """,
            (OWNER_FAMILY_ID, *fam_keys),
        )

        await self.conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (1, ?)",
            (ts,),
        )
        await self.conn.commit()

    async def _migrate_users_google_email(self) -> None:
        ts = now_iso(self.settings.timezone)
        await self._ensure_column("users", "email", "TEXT")
        await self._ensure_column("users", "google_sub", "TEXT")
        await self.conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique
            ON users(lower(email))
            WHERE email IS NOT NULL AND email != ''
            """
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub)"
        )
        admin_email = (self.settings.super_admin_email or "").strip().lower()
        if admin_email:
            await self.conn.execute(
                """
                UPDATE users
                SET email = ?
                WHERE id = ? AND COALESCE(email, '') = ''
                """,
                (admin_email, OWNER_USER_ID),
            )
        await self.conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (2, ?)",
            (ts,),
        )
        await self.conn.commit()

    async def _migrate_columns(self) -> None:
        cols = await self.fetch_all("PRAGMA table_info(child_profiles)")
        col_names = {c["name"] for c in cols}
        if "require_quiz_to_unlock" not in col_names:
            await self.conn.execute(
                "ALTER TABLE child_profiles ADD COLUMN require_quiz_to_unlock INTEGER NOT NULL DEFAULT 1"
            )
            await self.conn.commit()
        if "quiz_grades_json" not in col_names:
            await self.conn.execute(
                "ALTER TABLE child_profiles ADD COLUMN quiz_grades_json TEXT NOT NULL DEFAULT '[]'"
            )
            await self.conn.commit()
        if "pinned_exam_packs_json" not in col_names:
            await self.conn.execute(
                "ALTER TABLE child_profiles ADD COLUMN pinned_exam_packs_json TEXT NOT NULL DEFAULT '[]'"
            )
            await self.conn.commit()
        if "child_pin_length" not in col_names:
            await self.conn.execute(
                "ALTER TABLE child_profiles ADD COLUMN child_pin_length INTEGER NOT NULL DEFAULT 0"
            )
            await self.conn.commit()
        if "avatar_url" not in col_names:
            await self.conn.execute(
                "ALTER TABLE child_profiles ADD COLUMN avatar_url TEXT NOT NULL DEFAULT ''"
            )
            await self.conn.commit()

        # Hash any legacy plaintext child_pin values
        pin_rows = await self.fetch_all(
            "SELECT id, child_pin FROM child_profiles WHERE child_pin != ''"
        )
        for pr in pin_rows:
            raw_pin = str(pr["child_pin"] or "")
            if raw_pin and not raw_pin.startswith("pbkdf2_sha256$"):
                await self.conn.execute(
                    "UPDATE child_profiles SET child_pin = ?, child_pin_length = ? WHERE id = ?",
                    (hash_secret(raw_pin), len(raw_pin), pr["id"]),
                )
        await self.conn.commit()

        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS seen_usage_reports (
                report_id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                date_str TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_seen_usage_reports_created ON seen_usage_reports(created_at)"
        )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_app_usage (
                date_str TEXT NOT NULL,
                child_id TEXT NOT NULL,
                package_name TEXT NOT NULL,
                app_label TEXT NOT NULL DEFAULT '',
                used_seconds INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (date_str, child_id, package_name),
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            )
            """
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_app_usage_date ON daily_app_usage(date_str, child_id)"
        )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS devices (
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
            )
            """
        )
        await self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_token_hash ON devices(token_hash)"
        )
        ot_cols = {c["name"] for c in await self.fetch_all("PRAGMA table_info(overtime_requests)")}
        if "device_id" not in ot_cols:
            await self.conn.execute(
                "ALTER TABLE overtime_requests ADD COLUMN device_id TEXT NOT NULL DEFAULT ''"
            )
        msg_cols = {c["name"] for c in await self.fetch_all("PRAGMA table_info(tv_messages)")}
        if "device_id" not in msg_cols:
            await self.conn.execute(
                "ALTER TABLE tv_messages ADD COLUMN device_id TEXT NOT NULL DEFAULT ''"
            )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reward_items (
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
            )
            """
        )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reward_redemptions (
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
            )
            """
        )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS star_transactions (
                id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                delta INTEGER NOT NULL,
                balance_after INTEGER NOT NULL,
                source TEXT NOT NULL DEFAULT 'manual',
                reason TEXT NOT NULL DEFAULT '',
                ref_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
            )
            """
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_reward_redemptions_status ON reward_redemptions(status, created_at)"
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_reward_redemptions_child ON reward_redemptions(child_id, created_at)"
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_star_transactions_child ON star_transactions(child_id, created_at)"
        )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS device_pairing_codes (
                code_hash TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
            """
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_pairing_codes_device ON device_pairing_codes(device_id)"
        )
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS seen_quiz_submissions (
                submission_id TEXT PRIMARY KEY,
                child_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_seen_quiz_submissions_created ON seen_quiz_submissions(created_at)"
        )
        await self.conn.commit()

        q_cols = await self.fetch_all("PRAGMA table_info(questions)")
        q_col_names = {c["name"] for c in q_cols}
        if "image_url" not in q_col_names:
            await self.conn.execute("ALTER TABLE questions ADD COLUMN image_url TEXT")
            await self.conn.commit()
        if "exam_pack" not in q_col_names:
            await self.conn.execute(
                "ALTER TABLE questions ADD COLUMN exam_pack TEXT NOT NULL DEFAULT ''"
            )
            await self.conn.commit()
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_questions_exam_pack ON questions(exam_pack, enabled)"
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_connections_priority ON ai_connections(enabled, priority)"
        )
        await self.conn.commit()

        # One-time idempotent migration from legacy single AI key in system_settings
        ai_cnt = await self.fetch_one("SELECT COUNT(*) AS c FROM ai_connections")
        if ai_cnt and int(ai_cnt["c"]) == 0:
            legacy_key_row = await self.fetch_one(
                "SELECT value FROM system_settings WHERE key = 'ai_api_key'"
            )
            legacy_key = (legacy_key_row["value"] if legacy_key_row else "").strip()
            if legacy_key:
                prov_row = await self.fetch_one(
                    "SELECT value FROM system_settings WHERE key = 'ai_provider'"
                )
                model_row = await self.fetch_one(
                    "SELECT value FROM system_settings WHERE key = 'ai_model'"
                )
                legacy_prov = (prov_row["value"] if prov_row else "gemini").strip().lower()
                if legacy_prov not in ("gemini", "openai", "claude"):
                    legacy_prov = "gemini"
                legacy_model = (model_row["value"] if model_row else "gemini-2.5-flash").strip() or "gemini-2.5-flash"
                label = {
                    "gemini": "Google Gemini (mặc định)",
                    "openai": "OpenAI (mặc định)",
                    "claude": "Anthropic Claude (mặc định)",
                }[legacy_prov]
                ts = now_iso(self.settings.timezone)
                await self.conn.execute(
                    """
                    INSERT INTO ai_connections (
                        id, name, provider, api_key, key_tail, model,
                        thinking_level, priority, enabled, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, '', 1, 1, ?)
                    """,
                    ("ai_legacy_1", label, legacy_prov, legacy_key, legacy_key[-4:], legacy_model, ts),
                )
                await self.conn.commit()

        # Normalize existing profiles from legacy ranges (e.g. 'Lớp 3–5') to exact grades 1..9
        profiles = await self.fetch_all("SELECT id, grade, grade_group, quiz_grades_json FROM child_profiles")
        for p in profiles:
            exact = normalize_grade(p["grade"])
            cur_qg_raw = p.get("quiz_grades_json") or "[]"
            try:
                cur_qg = json.loads(cur_qg_raw)
            except json.JSONDecodeError:
                cur_qg = []
            if not isinstance(cur_qg, list) or not cur_qg or p["grade_group"] != exact:
                next_qg = [exact] if not cur_qg else list(dict.fromkeys(normalize_grade(g, exact) for g in cur_qg))
                await self.conn.execute(
                    "UPDATE child_profiles SET grade_group = ?, quiz_grades_json = ? WHERE id = ?",
                    (exact, json.dumps(next_qg, ensure_ascii=False), p["id"]),
                )

        # Normalize any legacy manual questions and refresh seed questions if still using 'Lớp 3–5'
        await self.conn.execute(
            "UPDATE questions SET grade_group = 'Lớp 4' WHERE grade_group = 'Lớp 3–5' AND source != 'seed'"
        )
        old_seed = await self.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE source = 'seed' AND grade_group = 'Lớp 3–5'")
        if old_seed and int(old_seed["c"]) > 0:
            await self.conn.execute("DELETE FROM questions WHERE source = 'seed'")
        await self.conn.commit()

    async def _seed_defaults(self) -> None:
        ts = now_iso(self.settings.timezone)

        # The PIN hash hides its length, which the TV keypad needs. On databases created before
        # this setting existed the length is unknown (0) until the PIN is next used or changed.
        has_pin = await self.get_setting("parent_pin_hash", "")
        pin_length = 0 if has_pin else len(self.settings.initial_parent_pin)

        # Ensure system settings defaults
        defaults: dict[str, str] = {
            "secret_key": self.settings.secret_key or secrets.token_urlsafe(32),
            "tv_token": self.settings.tv_token or secrets.token_urlsafe(24),
            "admin_password_hash": hash_secret(self.settings.initial_admin_password),
            "parent_pin_hash": hash_secret(self.settings.initial_parent_pin),
            "parent_pin_length": str(pin_length),
            "warn1_min": "5",
            "warn2_min": "1",
            "show_mini_timer": "true",
            "tts_warning": "true",
            "sfx_enabled": "true",
            "tts_read_questions": "true",
            "tts_read_explain": "true",
            "daily_report_enabled": "false",
            "daily_report_time": "21:00",
            "daily_report_last_sent_date": "",
            "standby_sec": "60",
            "hdmi_cec_enabled": "true",
            "adult_auto_lock": "120",
            "telegram_enabled": "false",
            "telegram_token": "",
            "telegram_chat_ids": "",
            "zalo_enabled": "false",
            "zalo_token": "",
            "zalo_chat_ids": "",
            "web_push_enabled": "false",
            "ai_provider": "gemini",
            "ai_model": "gemini-2.0-flash",
            "ai_api_key": "",
            "tv_apk_version_code": str(self.settings.tv_apk_version_code),
            "tv_apk_version_name": self.settings.tv_apk_version_name,
            "tv_device_ip": self.settings.tv_device_ip,
            "public_base_url": self.settings.public_base_url,
        }
        for k, v in defaults.items():
            await self.conn.execute(
                "INSERT OR IGNORE INTO system_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, ts),
            )

        # If env explicitly overrides tv_token / secret_key, keep in sync
        if self.settings.tv_token:
            await self.conn.execute(
                "UPDATE system_settings SET value = ?, updated_at = ? WHERE key = 'tv_token'",
                (self.settings.tv_token, ts),
            )
        if self.settings.secret_key:
            await self.conn.execute(
                "UPDATE system_settings SET value = ?, updated_at = ? WHERE key = 'secret_key'",
                (self.settings.secret_key, ts),
            )

        # A redeploy brings a newer APK: follow it. An old server.env may still pin an older number.
        bundled = type(self.settings).model_fields
        apk_code, apk_name = max(
            (self.settings.tv_apk_version_code, self.settings.tv_apk_version_name),
            (bundled["tv_apk_version_code"].default, bundled["tv_apk_version_name"].default),
            key=lambda v: v[0],
        )
        for key, value in (("tv_apk_version_code", str(apk_code)), ("tv_apk_version_name", apk_name)):
            await self.conn.execute(
                "UPDATE system_settings SET value = ?, updated_at = ? WHERE key = ? AND value != ?",
                (value, ts, key, value),
            )

        # Seed subjects if empty
        sub_count = await self.fetch_one("SELECT COUNT(*) AS cnt FROM subjects")
        if sub_count and sub_count["cnt"] == 0:
            for sid, name, icon, color, bg, tts, builtin, gen, order in DEFAULT_SUBJECTS:
                await self.conn.execute(
                    """
                    INSERT INTO subjects
                    (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (sid, name, icon, color, bg, tts, builtin, gen, order, ts),
                )

        # Seed default child profiles if empty
        prof_count = await self.fetch_one("SELECT COUNT(*) AS cnt FROM child_profiles")
        if prof_count and prof_count["cnt"] == 0:
            na_weights = json.dumps({"math": 40, "eng": 40, "geo": 20, "hist": 0, "lit": 0})
            minh_weights = json.dumps({"math": 30, "eng": 30, "geo": 15, "hist": 15, "lit": 10})
            await self.conn.execute(
                """
                INSERT INTO child_profiles (
                    id, name, grade, grade_group, quiz_grades_json, avatar, color, bg_soft,
                    stars, streak, unlock_mode, questions_to_unlock, session_duration_min,
                    wrong_penalty_extra_q, wrong_lock_sec, weekday_limit_min, weekend_limit_min,
                    max_overtime_per_day, allow_earn_by_quiz, child_pin_enabled, child_pin,
                    notify_on_unlock, star_reward_target, star_reward_min, subject_weights_json,
                    sort_order, archived, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "na", "Bé Na", "Lớp 4", "Lớp 4", json.dumps(["Lớp 4"], ensure_ascii=False), "👧", "#E41E66", "#FCE7F3",
                    0, 0, "session", 5, 30,
                    1, 2, 60, 120,
                    2, 1, 0, "",
                    1, 50, 15, na_weights,
                    0, 0, ts,
                ),
            )
            await self.conn.execute(
                """
                INSERT INTO child_profiles (
                    id, name, grade, grade_group, quiz_grades_json, avatar, color, bg_soft,
                    stars, streak, unlock_mode, questions_to_unlock, session_duration_min,
                    wrong_penalty_extra_q, wrong_lock_sec, weekday_limit_min, weekend_limit_min,
                    max_overtime_per_day, allow_earn_by_quiz, child_pin_enabled, child_pin,
                    notify_on_unlock, star_reward_target, star_reward_min, subject_weights_json,
                    sort_order, archived, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "minh", "Anh Minh", "Lớp 8", "Lớp 8", json.dumps(["Lớp 8"], ensure_ascii=False), "👦", "#0284C7", "#E0F2FE",
                    0, 0, "daily", 6, 60,
                    1, 3, 60, 120,
                    1, 1, 0, "",
                    1, 60, 20, minh_weights,
                    1, 0, ts,
                ),
            )
            # Default blocked schedules (days_mask: Mon-Fri=31, All days=127)
            schedules = [
                ("bs_na_study", "na", "Giờ học tối", "19:00", "20:30", 31, 1),
                ("bs_na_bed", "na", "Giờ đi ngủ", "21:00", "07:00", 127, 1),
                ("bs_minh_study", "minh", "Giờ tự học tối", "19:30", "21:30", 31, 1),
                ("bs_minh_bed", "minh", "Giờ đi ngủ", "22:00", "06:30", 127, 1),
            ]
            for sid, cid, label, start_t, end_t, mask, en in schedules:
                await self.conn.execute(
                    """
                    INSERT INTO blocked_schedules (id, child_id, label, start_hhmm, end_hhmm, days_mask, enabled)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (sid, cid, label, start_t, end_t, mask, en),
                )

        # Ensure owner family & super_admin user exist
        await self.conn.execute(
            """
            INSERT OR IGNORE INTO families (
                id, name, status, max_children, max_devices, ai_monthly_quota,
                expires_at, notes, created_at
            ) VALUES (?, 'Gia đình của tôi', 'active', 99, 99, 999, NULL, 'Gia đình chủ hệ thống', ?)
            """,
            (OWNER_FAMILY_ID, ts),
        )
        admin_hash_row = await self.fetch_one(
            "SELECT value FROM system_settings WHERE key = 'admin_password_hash'"
        )
        admin_hash = (
            str(admin_hash_row["value"])
            if admin_hash_row
            else hash_secret(self.settings.initial_admin_password)
        )
        admin_email = (self.settings.super_admin_email or "").strip().lower() or None
        await self.conn.execute(
            """
            INSERT OR IGNORE INTO users (
                id, family_id, username, email, display_name, avatar_emoji,
                role, password_hash, active, created_by, created_at
            ) VALUES (?, ?, ?, ?, 'Quản trị viên', '👑', 'super_admin', ?, 1, 'system', ?)
            """,
            (OWNER_USER_ID, OWNER_FAMILY_ID, OWNER_USERNAME, admin_email, admin_hash, ts),
        )
        if admin_email:
            await self.conn.execute(
                """
                UPDATE users
                SET email = ?
                WHERE id = ? AND COALESCE(email, '') = ''
                """,
                (admin_email, OWNER_USER_ID),
            )

        # Ensure owner family_settings are seeded from defaults
        fam_keys = sorted(FAMILY_SETTING_KEYS)
        placeholders = ",".join("?" for _ in fam_keys)
        await self.conn.execute(
            f"""
            INSERT OR IGNORE INTO family_settings (family_id, key, value, updated_at)
            SELECT ?, key, value, updated_at
            FROM system_settings
            WHERE key IN ({placeholders})
            """,
            (OWNER_FAMILY_ID, *fam_keys),
        )
        await self.conn.execute(
            "INSERT OR IGNORE INTO family_settings (family_id, key, value, updated_at) VALUES (?, 'ai_routing', 'own_first', ?)",
            (OWNER_FAMILY_ID, ts),
        )

        # Seed TV apps if empty
        app_count = await self.fetch_one("SELECT COUNT(*) AS cnt FROM tv_apps")
        if app_count and app_count["cnt"] == 0:
            for pkg, label, sys_lock, _default_allowed in DEFAULT_TV_APPS:
                await self.conn.execute(
                    """
                    INSERT INTO tv_apps (family_id, package_name, label, is_system_locked, last_seen_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (OWNER_FAMILY_ID, pkg, label, sys_lock, ts),
                )
            profiles = await self.fetch_all("SELECT id, family_id FROM child_profiles")
            for p in profiles:
                p_fam = p.get("family_id") or OWNER_FAMILY_ID
                for pkg, _label, sys_lock, default_allowed in DEFAULT_TV_APPS:
                    allowed = 0 if sys_lock else default_allowed
                    await self.conn.execute(
                        """
                        INSERT OR IGNORE INTO child_app_rules (family_id, child_id, package_name, allowed)
                        VALUES (?, ?, ?, ?)
                        """,
                        (p_fam, p["id"], pkg, allowed),
                    )

        # Seed message templates if empty
        tpl_count = await self.fetch_one("SELECT COUNT(*) AS cnt FROM message_templates")
        if tpl_count and tpl_count["cnt"] == 0:
            for tid, emoji, text, order in DEFAULT_MESSAGE_TEMPLATES:
                await self.conn.execute(
                    "INSERT INTO message_templates (id, emoji, text, sort_order) VALUES (?, ?, ?, ?)",
                    (tid, emoji, text, order),
                )

        # Add newly bundled default subjects once to databases created before they existed.
        # If a family already created a matching custom subject (e.g. "Ngữ văn", "Tin học", "Công nghệ"),
        # reuse it instead of creating a duplicate.
        subject_aliases: dict[str, str] = {}
        for sid, name, icon, color, bg, tts, builtin, gen, order in DEFAULT_SUBJECTS:
            aliases = SUBJECT_NAME_ALIASES.get(sid)
            if not aliases:
                continue
            placeholders = ", ".join("?" for _ in aliases)
            loaded_sub = await self.conn.execute(
                "INSERT OR IGNORE INTO system_settings (key, value, updated_at) VALUES (?, 'true', ?)",
                (f"seed_subject_{sid}", ts),
            )
            if loaded_sub.rowcount > 0:
                existing_sub = await self.fetch_one(
                    f"SELECT id FROM subjects WHERE id = ? OR py_lower(trim(name)) IN ({placeholders}) LIMIT 1",
                    (sid, *aliases),
                )
                if existing_sub is None:
                    await self.conn.execute(
                        """
                        INSERT OR IGNORE INTO subjects
                        (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sid, name, icon, color, bg, tts, builtin, gen, order, ts),
                    )
            by_id = await self.fetch_one("SELECT id FROM subjects WHERE id = ?", (sid,))
            if by_id is None:
                custom = await self.fetch_one(
                    f"SELECT id FROM subjects WHERE py_lower(trim(name)) IN ({placeholders}) LIMIT 1",
                    aliases,
                )
                if custom is not None:
                    subject_aliases[sid] = custom["id"]

        # Seed questions if no seed questions exist
        q_count = await self.fetch_one("SELECT COUNT(*) AS cnt FROM questions WHERE source = 'seed'")
        if q_count and q_count["cnt"] == 0:
            await self._insert_seed_questions("seed", SEED_QUESTIONS, ts, subject_aliases)
        for pack, questions in SEED_PACKS.items():
            loaded = await self.conn.execute(
                "INSERT OR IGNORE INTO system_settings (key, value, updated_at) VALUES (?, 'true', ?)",
                (f"seed_pack_{pack}", ts),
            )
            if loaded.rowcount > 0:
                await self._insert_seed_questions(f"seed_{pack}", questions, ts, subject_aliases)

        # Load secret_key and encrypt any legacy plaintext tokens/API keys at rest
        sec_row = await self.fetch_one("SELECT value FROM system_settings WHERE key = 'secret_key'")
        self._secret_key = sec_row["value"] if sec_row else ""
        await self._encrypt_existing_secrets(ts)

        # Seed default reward items only when catalog is completely empty
        rw_cnt = await self.fetch_one("SELECT COUNT(*) AS cnt FROM reward_items")
        if rw_cnt and int(rw_cnt["cnt"]) == 0:
            for rid, title, icon, desc, cost, rtype, mins, sort_ord in DEFAULT_REWARD_ITEMS:
                await self.conn.execute(
                    """
                    INSERT OR IGNORE INTO reward_items (
                        id, title, icon, description, star_cost, reward_type,
                        minutes_value, child_id, enabled, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, '', 1, ?, ?)
                    """,
                    (rid, title, icon, desc, cost, rtype, mins, sort_ord, ts),
                )

        # Ensure default device row always matches system_settings.tv_token
        tv_tok_row = await self.fetch_one("SELECT value FROM system_settings WHERE key = 'tv_token'")
        tv_ip_row = await self.fetch_one("SELECT value FROM system_settings WHERE key = 'tv_device_ip'")
        tv_tok = str(tv_tok_row["value"] or "") if tv_tok_row else ""
        tv_ip = str(tv_ip_row["value"] or "") if tv_ip_row else self.settings.tv_device_ip
        if tv_tok:
            await self.conn.execute(
                """
                INSERT INTO devices (id, family_id, name, device_type, token_hash, token_enc, ip_address, is_default, created_at)
                VALUES ('dev_default', ?, 'FPT Play 650', 'tv', ?, ?, ?, 1, ?)
                ON CONFLICT(id) DO UPDATE SET
                    token_hash = excluded.token_hash,
                    token_enc = excluded.token_enc,
                    ip_address = CASE WHEN devices.ip_address = '' THEN excluded.ip_address ELSE devices.ip_address END
                """,
                (OWNER_FAMILY_ID, hash_device_token(tv_tok), self.encrypt_value(tv_tok), tv_ip, ts),
            )

        await self.conn.commit()

    async def _encrypt_existing_secrets(self, ts: str) -> None:
        if not self._secret_key:
            return
        for key in ENCRYPTED_SETTING_KEYS:
            row = await self.fetch_one("SELECT value FROM system_settings WHERE key = ?", (key,))
            if row and row["value"] and not str(row["value"]).startswith(ENC_PREFIX):
                await self.conn.execute(
                    "UPDATE system_settings SET value = ?, updated_at = ? WHERE key = ?",
                    (self.encrypt_value(str(row["value"])), ts, key),
                )
        for key in ENCRYPTED_SETTING_KEYS:
            frows = await self.fetch_all(
                "SELECT family_id, value FROM family_settings WHERE key = ? AND value != ''",
                (key,),
            )
            for fr in frows:
                val = str(fr["value"] or "")
                if val and not val.startswith(ENC_PREFIX):
                    await self.conn.execute(
                        "UPDATE family_settings SET value = ?, updated_at = ? WHERE family_id = ? AND key = ?",
                        (self.encrypt_value(val), ts, fr["family_id"], key),
                    )
        ai_rows = await self.fetch_all("SELECT id, api_key FROM ai_connections WHERE api_key != ''")
        for r in ai_rows:
            raw_key = str(r["api_key"] or "")
            if raw_key and not raw_key.startswith(ENC_PREFIX):
                await self.conn.execute(
                    "UPDATE ai_connections SET api_key = ?, key_tail = ? WHERE id = ?",
                    (self.encrypt_value(raw_key), raw_key[-4:], r["id"]),
                )

    async def _insert_seed_questions(
        self,
        id_prefix: str,
        questions: list[dict[str, Any]],
        ts: str,
        subject_aliases: dict[str, str] | None = None,
    ) -> None:
        aliases = subject_aliases or {}
        for idx, q in enumerate(questions):
            sid = aliases.get(q["subject_id"], q["subject_id"])
            # A family may have removed a subject; its questions would have nowhere to show.
            await self.conn.execute(
                """
                INSERT OR IGNORE INTO questions (
                    id, subject_id, grade_group, topic, prompt, options_json,
                    answer_index, explain, tts_text, source, enabled, created_at
                ) SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, 'seed', 1, ?
                WHERE EXISTS (SELECT 1 FROM subjects WHERE id = ?)
                """,
                (
                    f"{id_prefix}_{idx + 1:03d}",
                    sid,
                    q["grade_group"],
                    q["topic"],
                    q["prompt"],
                    json.dumps(q["options"], ensure_ascii=False),
                    q["answer_index"],
                    q["explain"],
                    q.get("tts_text"),
                    ts,
                    sid,
                ),
            )
