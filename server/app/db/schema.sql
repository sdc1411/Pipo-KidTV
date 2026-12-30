CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS families (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'expired')),
    max_children INTEGER NOT NULL DEFAULT 3,
    max_devices INTEGER NOT NULL DEFAULT 3,
    ai_monthly_quota INTEGER NOT NULL DEFAULT 10,
    expires_at TEXT,
    activation_code_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL,
    username TEXT NOT NULL,
    email TEXT,
    google_sub TEXT,
    display_name TEXT NOT NULL,
    avatar_emoji TEXT NOT NULL DEFAULT '👤',
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('super_admin', 'owner', 'member')),
    password_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS activation_codes (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    note TEXT NOT NULL DEFAULT '',
    max_children INTEGER NOT NULL DEFAULT 3,
    max_devices INTEGER NOT NULL DEFAULT 3,
    ai_monthly_quota INTEGER NOT NULL DEFAULT 10,
    duration_days INTEGER,
    valid_until TEXT,
    status TEXT NOT NULL DEFAULT 'unused' CHECK (status IN ('unused', 'used', 'revoked')),
    used_family_id TEXT,
    used_at TEXT,
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL,
    actor_user_id TEXT NOT NULL DEFAULT '',
    actor_name TEXT NOT NULL DEFAULT '',
    actor_kind TEXT NOT NULL DEFAULT 'user' CHECK (actor_kind IN ('user', 'bot', 'device', 'system')),
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS family_settings (
    family_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (family_id, key),
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_usage (
    family_id TEXT NOT NULL,
    month_str TEXT NOT NULL,
    used_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (family_id, month_str),
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS media_files (
    filename TEXT PRIMARY KEY,
    family_id TEXT,
    kind TEXT NOT NULL DEFAULT 'question' CHECK (kind IN ('avatar', 'question')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS child_profiles (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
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

CREATE TABLE IF NOT EXISTS blocked_schedules (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    label TEXT NOT NULL,
    start_hhmm TEXT NOT NULL,
    end_hhmm TEXT NOT NULL,
    days_mask INTEGER NOT NULL DEFAULT 127,
    enabled INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tv_apps (
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    package_name TEXT NOT NULL,
    label TEXT NOT NULL,
    is_system_locked INTEGER NOT NULL DEFAULT 0,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (family_id, package_name)
);

CREATE TABLE IF NOT EXISTS child_app_rules (
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    child_id TEXT NOT NULL,
    package_name TEXT NOT NULL,
    allowed INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (child_id, package_name),
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE,
    FOREIGN KEY (family_id, package_name) REFERENCES tv_apps(family_id, package_name) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    family_id TEXT,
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

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    family_id TEXT,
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

CREATE TABLE IF NOT EXISTS daily_usage (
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

CREATE TABLE IF NOT EXISTS overtime_requests (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    child_id TEXT NOT NULL,
    device_id TEXT NOT NULL DEFAULT '',
    requested_minutes INTEGER NOT NULL,
    approved_minutes INTEGER,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    decided_by TEXT,
    decided_by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tv_messages (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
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

CREATE TABLE IF NOT EXISTS message_templates (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    emoji TEXT NOT NULL DEFAULT '💬',
    text TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT '',
    question_id TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS push_subscriptions (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    user_id TEXT NOT NULL DEFAULT '',
    endpoint TEXT NOT NULL UNIQUE,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    user_agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_connections (
    id TEXT PRIMARY KEY,
    family_id TEXT,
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

CREATE TABLE IF NOT EXISTS seen_usage_reports (
    report_id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    date_str TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_app_usage (
    date_str TEXT NOT NULL,
    child_id TEXT NOT NULL,
    package_name TEXT NOT NULL,
    app_label TEXT NOT NULL DEFAULT '',
    used_seconds INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (date_str, child_id, package_name),
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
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

CREATE TABLE IF NOT EXISTS reward_items (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    title TEXT NOT NULL,
    icon TEXT NOT NULL DEFAULT '🎁',
    description TEXT NOT NULL DEFAULT '',
    star_cost INTEGER NOT NULL CHECK (star_cost >= 1),
    reward_type TEXT NOT NULL DEFAULT 'physical' CHECK (reward_type IN ('physical', 'tv_minutes')),
    minutes_value INTEGER NOT NULL DEFAULT 0,
    child_id TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL DEFAULT '',
    created_by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reward_redemptions (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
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
    decided_by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS star_transactions (
    id TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    child_id TEXT NOT NULL,
    delta INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    reason TEXT NOT NULL DEFAULT '',
    ref_id TEXT NOT NULL DEFAULT '',
    actor_user_id TEXT NOT NULL DEFAULT '',
    actor_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (child_id) REFERENCES child_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS device_pairing_codes (
    code_hash TEXT PRIMARY KEY,
    family_id TEXT NOT NULL DEFAULT 'fam_owner',
    device_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS seen_quiz_submissions (
    submission_id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Indexes for newly introduced tables (safe on both fresh & legacy DBs)
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower ON users(lower(username));
CREATE INDEX IF NOT EXISTS idx_users_family ON users(family_id);
CREATE INDEX IF NOT EXISTS idx_activation_codes_status ON activation_codes(status, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_log_family_created ON audit_log(family_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_log_family_actor ON audit_log(family_id, actor_user_id);
CREATE INDEX IF NOT EXISTS idx_media_files_family ON media_files(family_id);

-- Existing table indexes (not referencing migrated family_id columns)
CREATE INDEX IF NOT EXISTS idx_questions_subject_grade ON questions(subject_id, grade_group, enabled);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_child_created ON quiz_attempts(child_id, created_at);
CREATE INDEX IF NOT EXISTS idx_overtime_status ON overtime_requests(status, created_at);
CREATE INDEX IF NOT EXISTS idx_daily_usage_date ON daily_usage(date_str);
CREATE INDEX IF NOT EXISTS idx_seen_usage_reports_created ON seen_usage_reports(created_at);
CREATE INDEX IF NOT EXISTS idx_daily_app_usage_date ON daily_app_usage(date_str, child_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_token_hash ON devices(token_hash);
CREATE INDEX IF NOT EXISTS idx_reward_redemptions_status ON reward_redemptions(status, created_at);
CREATE INDEX IF NOT EXISTS idx_reward_redemptions_child ON reward_redemptions(child_id, created_at);
CREATE INDEX IF NOT EXISTS idx_star_transactions_child ON star_transactions(child_id, created_at);
CREATE INDEX IF NOT EXISTS idx_pairing_codes_device ON device_pairing_codes(device_id);
CREATE INDEX IF NOT EXISTS idx_seen_quiz_submissions_created ON seen_quiz_submissions(created_at);
