export interface BlockedSchedule {
  id: string;
  child_id: string;
  label: string;
  start_hhmm: string;
  end_hhmm: string;
  days_mask: number;
  enabled: boolean;
}

export interface TvAppRule {
  package_name: string;
  label: string;
  is_system_locked: boolean;
  allowed: boolean;
  last_seen_at: string;
}

export interface ChildProfile {
  id: string;
  name: string;
  grade: string;
  grade_group: string;
  quiz_grades: string[];
  avatar: string;
  avatar_url?: string;
  color: string;
  bg_soft: string;
  stars: number;
  streak: number;
  last_active_date: string | null;
  unlock_mode: "session" | "daily";
  require_quiz_to_unlock: boolean;
  questions_to_unlock: number;
  session_duration_min: number;
  wrong_penalty_extra_q: number;
  wrong_lock_sec: number;
  weekday_limit_min: number;
  weekend_limit_min: number;
  max_overtime_per_day: number;
  allow_earn_by_quiz: boolean;
  child_pin_enabled: boolean;
  child_pin: string;
  child_pin_set?: boolean;
  child_pin_length?: number;
  notify_on_unlock: boolean;
  star_reward_target: number;
  star_reward_min: number;
  subject_weights: Record<string, number>;
  pinned_exam_packs: string[];
  today_used_seconds: number;
  today_used_min: number;
  today_limit_min: number;
  today_remaining_min: number;
  today_bonus_min: number;
  today_overtime_requests: number;
  session_expires_at: string | null;
  blocked_schedules: BlockedSchedule[];
  apps: TvAppRule[];
}

export interface Subject {
  id: string;
  family_id?: string | null;
  is_shared?: boolean;
  name: string;
  icon: string;
  color: string;
  bg: string;
  tts_enabled: boolean;
  is_builtin: boolean;
  has_generator: boolean;
  question_count: number;
  sort_order: number;
}

export interface Question {
  id: string;
  family_id?: string | null;
  is_shared?: boolean;
  subject_id: string;
  grade_group: string;
  topic: string;
  prompt: string;
  options: string[];
  answer_index: number;
  explain: string;
  tts_text: string | null;
  image_url: string | null;
  exam_pack: string;
  source: string;
  enabled: boolean;
  created_at: string;
}

export interface AiGeneratedQuestion {
  topic: string;
  prompt: string;
  options: string[];
  answer_index: number;
  explain: string;
  tts_text: string | null;
}

export interface ExamPackSummary {
  exam_pack: string;
  subject_id: string;
  subject_name: string;
  grade_group: string;
  question_count: number;
  image_count: number;
  is_shared?: boolean;
  created_at: string;
}

export interface SmartImportDraftQuestion {
  subject_id: string;
  grade_group: string;
  topic: string;
  prompt: string;
  options: string[];
  answer_index: number;
  explain: string;
  tts_text: string | null;
  image_url: string | null;
  needs_image: boolean;
  needs_answer_review: boolean;
  confidence: "high" | "medium" | "low";
}

export type AiProvider = "gemini" | "openai" | "claude";
export type ThinkingLevel = "" | "low" | "medium" | "high" | "xhigh" | "max";
export type AiRoutingMode = "own_first" | "pool_first";
export type QuestionScope = "all" | "shared" | "private";
export type UserRole = "super_admin" | "owner" | "member";
export type FamilyStatus = "active" | "suspended" | "expired";

export interface AiConnection {
  id: string;
  name: string;
  provider: AiProvider;
  provider_label: string;
  key_tail: string;
  key_masked: string;
  model: string;
  thinking_level: ThinkingLevel;
  priority: number;
  enabled: boolean;
  is_system_pool?: boolean;
  last_test_status: string | null;
  last_tested_at: string | null;
  created_at: string;
}

export interface AiProviderCatalogItem {
  id: AiProvider;
  label: string;
  default_model: string;
  thinking_levels: ThinkingLevel[];
  suggested_models: string[];
}

export interface AiUsageSummary {
  connection_id?: string | null;
  connection_name?: string;
  provider?: AiProvider;
  model?: string;
  thinking_level?: ThinkingLevel;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  cost_vnd: number | null;
  fallback_notes?: string[];
  source?: "own" | "pool";
  quota_charged?: boolean;
  quota_used?: number;
  quota_limit?: number;
  quota_remaining?: number | null;
  ai_routing?: AiRoutingMode;
}

export interface SmartImportAnalyzeResponse {
  mode: "tools" | "ai";
  source_type: string;
  detected_grade: string | null;
  detected_subject_name: string | null;
  matched_subject_id: string | null;
  suggested_exam_pack: string;
  resolved_grade: string;
  page_count: number | null;
  pages_processed: number[];
  needs_multimodal: boolean;
  extracted_images: Record<string, string>;
  warnings: string[];
  questions: SmartImportDraftQuestion[];
  ai_usage?: AiUsageSummary | null;
}

export type DeviceType = "tv" | "phone" | "tablet";

export interface ManagedDevice {
  id: string;
  name: string;
  device_type: DeviceType;
  ip_address: string;
  is_default: boolean;
  online: boolean;
  mode: string;
  active_child_id: string | null;
  active_child_name: string | null;
  active_app_package: string | null;
  active_app_label: string;
  session_remaining_sec: number;
  adult_mode: boolean;
  adult_expires_at: string | null;
  apk_version: string | null;
  accessibility_enabled?: boolean | null;
  overlay_enabled?: boolean | null;
  usage_stats_enabled?: boolean | null;
  last_heartbeat_at: string | null;
  last_seen_at?: string | null;
  created_at?: string;
}

export interface OvertimeRequest {
  id: string;
  child_id: string;
  child_name?: string;
  child_grade?: string;
  device_id?: string;
  device_name?: string;
  device_type?: DeviceType;
  requested_minutes: number;
  approved_minutes: number | null;
  reason: string;
  status: "pending" | "approved" | "denied";
  decided_by?: string | null;
  decided_by_name?: string;
  created_at: string;
  decided_at?: string | null;
}

export interface TvMessage {
  id: string;
  sender: string;
  device_id?: string;
  text: string;
  display_type: "banner" | "popup";
  tts: boolean;
  duration_sec: number;
  status: "sent" | "acked";
  acked_by: string | null;
  created_at: string;
  acked_at: string | null;
}

export interface MessageTemplate {
  id: string;
  emoji: string;
  text: string;
  sort_order: number;
}

export interface LiveState {
  online: boolean;
  mode: string;
  active_child_id: string | null;
  active_child_name: string | null;
  active_app_package: string | null;
  active_app_label: string;
  session_remaining_sec: number;
  adult_mode: boolean;
  adult_expires_at: string | null;
  apk_version: string | null;
  accessibility_enabled?: boolean | null;
  overlay_enabled?: boolean | null;
  usage_stats_enabled?: boolean | null;
  last_heartbeat_at: string | null;
  pending_overtime_count?: number;
  devices?: ManagedDevice[];
  online_devices_count?: number;
}

export interface AppUsageItem {
  package_name: string;
  app_label: string;
  used_seconds: number;
  used_minutes: number;
}

export interface AnalyticsSummary {
  days: number;
  child_id?: string | null;
  profiles: Array<{ id: string; name: string; grade: string; color: string; stars: number; streak: number }>;
  daily_series: Array<{ date: string; by_child: Record<string, number> }>;
  total_attempts: number;
  total_correct: number;
  accuracy_pct: number;
  by_subject: Array<{ subject_id: string; total: number; correct: number; accuracy_pct: number }>;
  by_child_quiz?: Array<{ child_id: string; total: number; correct: number; accuracy_pct: number }>;
  app_usage?: AppUsageItem[];
  weakest_topics: Array<{ subject_id: string; topic: string; wrong: number; total: number }>;
}

export interface SystemSettings {
  warn1_min: number;
  warn2_min: number;
  show_mini_timer: boolean;
  tts_warning: boolean;
  sfx_enabled: boolean;
  tts_read_questions: boolean;
  tts_read_explain?: boolean;
  daily_report_enabled?: boolean;
  daily_report_time?: string;
  standby_sec: number;
  hdmi_cec_enabled: boolean;
  adult_auto_lock: string;
  telegram_enabled: boolean;
  telegram_token_set: boolean;
  telegram_token_masked: string;
  telegram_chat_ids: string;
  zalo_enabled: boolean;
  zalo_token_set: boolean;
  zalo_token_masked: string;
  zalo_chat_ids: string;
  web_push_enabled: boolean;
  web_push_supported?: boolean;
  web_push_subscribers: number;
  ai_provider: AiProvider;
  ai_model: string;
  ai_api_key_set: boolean;
  ai_api_key_masked: string;
  ai_connections_count?: number;
  ai_routing?: AiRoutingMode;
  ai_pool_available?: boolean;
  tv_apk_version_code: number;
  tv_apk_version_name: string;
  tv_apk_available?: boolean;
  tv_device_ip: string;
}

export type RewardType = "physical" | "tv_minutes";

export interface RewardItem {
  id: string;
  title: string;
  icon: string;
  description: string;
  star_cost: number;
  reward_type: RewardType;
  minutes_value: number;
  child_id: string;
  enabled: boolean;
  sort_order: number;
  created_by?: string;
  created_by_name?: string;
  created_at?: string;
}

export interface RewardRedemption {
  id: string;
  child_id: string;
  child_name?: string;
  child_avatar?: string;
  child_avatar_url?: string;
  reward_id: string;
  device_id?: string;
  device_name?: string;
  reward_title: string;
  reward_icon: string;
  reward_type: RewardType;
  star_cost: number;
  minutes_value: number;
  status: "pending" | "fulfilled" | "rejected";
  decided_by?: string | null;
  decided_by_name?: string;
  created_at: string;
  decided_at?: string | null;
}

export interface ChildBadge {
  id: string;
  title: string;
  icon: string;
  description: string;
  unlocked: boolean;
  progress: number;
  target: number;
}

export interface ChildStarStat {
  child_id: string;
  name: string;
  avatar: string;
  avatar_url?: string;
  grade: string;
  color: string;
  bg_soft: string;
  stars: number;
  streak: number;
  total_earned: number;
  total_spent: number;
  pending_count: number;
  badges?: ChildBadge[];
  badges_unlocked?: number;
}

export interface StarTransaction {
  id: string;
  child_id: string;
  child_name?: string;
  child_avatar?: string;
  child_avatar_url?: string;
  delta: number;
  balance_after: number;
  source: string;
  reason: string;
  ref_id: string;
  actor_user_id?: string;
  actor_name?: string;
  created_at: string;
}

export interface RewardsOverview {
  items: RewardItem[];
  redemptions: RewardRedemption[];
  star_stats: ChildStarStat[];
  transactions: StarTransaction[];
}

export interface AuthUser {
  id: string;
  username: string;
  email?: string;
  display_name: string;
  avatar_emoji: string;
  role: UserRole;
  family_id: string;
}

export interface AuthMethodsResponse {
  google_enabled: boolean;
  password_enabled: boolean;
}

export interface GoogleActivateSessionResponse {
  verified: boolean;
  email?: string;
  name?: string;
  code?: string;
}

export interface AuthPermissions {
  manage_members: boolean;
  manage_family_settings: boolean;
  manage_platform: boolean;
  manage_children: boolean;
  manage_devices: boolean;
  operate_daily: boolean;
}

export interface AuthMeResponse {
  user: AuthUser;
  family: {
    id: string;
    name: string;
    status: FamilyStatus;
    expires_at: string | null;
    limits: {
      max_children: number;
      max_devices: number;
      ai_monthly_quota: number;
    };
    usage: {
      children: number;
      devices: number;
      ai_used: number;
    };
  };
  permissions: AuthPermissions;
}

export interface ActivationCheckResponse {
  ok: boolean;
  code: string;
  note: string;
  limits: {
    max_children: number;
    max_devices: number;
    ai_monthly_quota: number;
  };
  duration_days: number | null;
  valid_until: string | null;
  estimated_expires_at: string | null;
}

export interface FamilySummary {
  family: {
    id: string;
    name: string;
    status: FamilyStatus;
    expires_at: string | null;
    days_left: number | null;
    expiring_soon: boolean;
    created_at: string;
  };
  limits: {
    max_children: number;
    max_devices: number;
    ai_monthly_quota: number;
    unlimited_children: boolean;
    unlimited_devices: boolean;
  };
  usage: {
    children: number;
    devices: number;
    devices_online: number;
    members: number;
    ai_used_month: number;
    ai_month: string;
    has_own_ai_key: boolean;
  };
  permissions: AuthPermissions;
}

export interface FamilyMember {
  id: string;
  family_id: string;
  username: string;
  email?: string;
  display_name: string;
  avatar_emoji: string;
  role: UserRole;
  active: boolean;
  created_by: string;
  created_at: string;
  last_login_at: string | null;
}

export interface AuditItem {
  id: string;
  actor_user_id: string;
  actor_name: string;
  actor_kind: "user" | "bot" | "device" | "system";
  category: string;
  action: string;
  target_type: string;
  target_id: string;
  summary: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface AuditActor {
  id: string;
  username: string;
  display_name: string;
  avatar_emoji: string;
  label: string;
  role: UserRole;
  active: boolean;
}

export interface FamilyAiSettings {
  ai_routing: AiRoutingMode;
  has_own_key: boolean;
  own_connections_count: number;
  system_pool_available: boolean;
}

export interface FamilyAiUsage extends FamilyAiSettings {
  month: string;
  used: number;
  quota: number;
  remaining: number | null;
  unlimited: boolean;
}

export interface AdminStats {
  families: {
    total: number;
    active: number;
    expiring: number;
    expired: number;
    suspended: number;
  };
  devices: {
    total: number;
    online: number;
    online_tv: number;
    online_mobile: number;
  };
  activation_codes_unused: number;
  ai_usage: {
    month: string;
    used: number;
    cap: number;
  };
  server: {
    version: string;
    apk_version_name: string;
    apk_version_code: number;
    public_base_url: string;
  };
}

export interface AdminFamily {
  id: string;
  name: string;
  status: FamilyStatus;
  effective_status: FamilyStatus;
  expiring_soon: boolean;
  days_left: number | null;
  max_children: number;
  max_devices: number;
  ai_monthly_quota: number;
  expires_at: string | null;
  notes: string;
  created_at: string;
  owner_username: string;
  owner_email?: string;
  owner_display_name: string;
  members_count: number;
  children_count: number;
  devices_total: number;
  devices_online: number;
  ai_used: number;
  has_byok: boolean;
  is_owner_family: boolean;
}

export interface AdminActivationCode {
  id: string;
  code: string;
  note: string;
  max_children: number;
  max_devices: number;
  ai_monthly_quota: number;
  duration_days: number | null;
  valid_until: string | null;
  status: "unused" | "used" | "revoked";
  effective_status: "unused" | "used" | "revoked" | "expired";
  used_family_id?: string | null;
  used_family_name?: string;
  used_at?: string | null;
  invite_url: string;
  created_at: string;
}

export interface AdminPlatform {
  public_base_url: string;
  default_ai_monthly_quota: number;
  server_ai_monthly_cap: number;
  tv_apk_version_code: number;
  tv_apk_version_name: string;
  tv_apk_available: boolean;
  apk_distribution: Array<{ version: string; count: number }>;
  google_client_id?: string;
  google_client_secret_set?: boolean;
  google_enabled?: boolean;
  password_login_enabled?: boolean;
  google_redirect_uri?: string;
  super_admin_email?: string;
}

export type TabKey = "live" | "msg" | "profile" | "bank" | "sys";
