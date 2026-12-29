from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

import aiosqlite

from app.config import Settings
from app.quiz.grades import normalize_grade
from app.quiz.seed_bank import SEED_PACKS, SEED_QUESTIONS
from app.security import hash_secret
from app.timeutil import now_iso

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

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

    async def get_setting(self, key: str, default: str = "") -> str:
        row = await self.fetch_one("SELECT value FROM system_settings WHERE key = ?", (key,))
        return row["value"] if row is not None else default

    async def set_setting(self, key: str, value: str) -> None:
        ts = now_iso(self.settings.timezone)
        await self.conn.execute(
            """
            INSERT INTO system_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), ts),
        )
        await self.conn.commit()

    async def get_all_settings(self) -> dict[str, str]:
        rows = await self.fetch_all("SELECT key, value FROM system_settings")
        return {r["key"]: r["value"] for r in rows}

    async def init_db(self) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        await self.conn.executescript(schema_sql)
        await self.conn.commit()
        await self._migrate_columns()
        await self._seed_defaults()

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

        # Seed TV apps if empty
        app_count = await self.fetch_one("SELECT COUNT(*) AS cnt FROM tv_apps")
        if app_count and app_count["cnt"] == 0:
            for pkg, label, sys_lock, _default_allowed in DEFAULT_TV_APPS:
                await self.conn.execute(
                    """
                    INSERT INTO tv_apps (package_name, label, is_system_locked, last_seen_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (pkg, label, sys_lock, ts),
                )
            profiles = await self.fetch_all("SELECT id FROM child_profiles")
            for p in profiles:
                for pkg, _label, sys_lock, default_allowed in DEFAULT_TV_APPS:
                    allowed = 0 if sys_lock else default_allowed
                    await self.conn.execute(
                        """
                        INSERT OR IGNORE INTO child_app_rules (child_id, package_name, allowed)
                        VALUES (?, ?, ?)
                        """,
                        (p["id"], pkg, allowed),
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

        await self.conn.commit()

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
