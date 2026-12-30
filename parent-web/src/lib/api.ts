import type {
  ActivationCheckResponse,
  AdminActivationCode,
  AdminFamily,
  AdminPlatform,
  AdminStats,
  AiConnection,
  AiGeneratedQuestion,
  AiProvider,
  AiProviderCatalogItem,
  AiRoutingMode,
  AiUsageSummary,
  AnalyticsSummary,
  AuditActor,
  AuditItem,
  AuthMeResponse,
  AuthMethodsResponse,
  AuthUser,
  BlockedSchedule,
  ChildProfile,
  DeviceType,
  ExamPackSummary,
  FamilyAiSettings,
  FamilyAiUsage,
  FamilyMember,
  FamilySummary,
  GoogleActivateSessionResponse,
  LiveState,
  ManagedDevice,
  MessageTemplate,
  OvertimeRequest,
  Question,
  QuestionScope,
  RewardItem,
  RewardRedemption,
  RewardsOverview,
  RewardType,
  SmartImportAnalyzeResponse,
  Subject,
  SystemSettings,
  ThinkingLevel,
  TvMessage,
} from "../types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized: (() => void) | null = null;

/** Called whenever the server says the login session is over (expired, or the password was changed). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

async function apiFetch<T>(url: string, options: RequestInit = {}): Promise<T> {
  const isFormData = options.body instanceof FormData;
  const headers: Record<string, string> = isFormData
    ? {}
    : { "Content-Type": "application/json" };

  const resp = await fetch(url, {
    ...options,
    credentials: "include",
    headers: {
      ...headers,
      ...(options.headers as Record<string, string> | undefined),
    },
  });

  if (!resp.ok) {
    let message = `Lỗi máy chủ (${resp.status})`;
    try {
      const data = (await resp.json()) as { detail?: string };
      if (data?.detail) message = data.detail;
    } catch {
      // ignore non-json error body
    }
    // A 401 from the login form only means a wrong password.
    if (resp.status === 401 && url !== "/api/auth/login") onUnauthorized?.();
    throw new ApiError(resp.status, message);
  }
  return (await resp.json()) as T;
}

export const api = {
  // Auth & Activation
  authMethods: () => apiFetch<AuthMethodsResponse>("/api/auth/methods"),
  googleActivateSession: () =>
    apiFetch<GoogleActivateSessionResponse>("/api/auth/google/activate-session"),
  authStatus: () => apiFetch<{ authenticated: boolean }>("/api/auth/status"),
  authMe: () => apiFetch<AuthMeResponse>("/api/auth/me"),
  updateMe: (payload: { display_name?: string; avatar_emoji?: string }) =>
    apiFetch<{ ok: boolean; user: AuthUser }>("/api/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  login: (username: string, password: string) =>
    apiFetch<{ ok: boolean; token: string; user?: AuthUser }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username: username.trim(), password }),
    }),
  logout: () => apiFetch<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  changePassword: (current_password: string, new_password: string) =>
    apiFetch<{ ok: boolean }>("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  checkActivationCode: (code: string) =>
    apiFetch<ActivationCheckResponse>("/api/auth/activation/check", {
      method: "POST",
      body: JSON.stringify({ code: code.trim() }),
    }),
  completeActivation: (payload: {
    code: string;
    family_name: string;
    display_name: string;
    email?: string;
    username?: string;
    password?: string;
    parent_pin: string;
    avatar_emoji: string;
  }) =>
    apiFetch<{ ok: boolean; token: string; user: AuthUser }>("/api/auth/activation/complete", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Family Summary, Members, Audit & AI Settings
  getFamilySummary: () => apiFetch<FamilySummary>("/api/family/summary"),
  listFamilyAudit: (params: {
    actor_user_id?: string;
    category?: string;
    before?: string;
    limit?: number;
  } = {}) => {
    const q = new URLSearchParams();
    if (params.actor_user_id) q.set("actor_user_id", params.actor_user_id);
    if (params.category) q.set("category", params.category);
    if (params.before) q.set("before", params.before);
    if (params.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<{ items: AuditItem[]; actors: AuditActor[] }>(
      `/api/family/audit${qs ? `?${qs}` : ""}`,
    );
  },
  listFamilyMembers: () => apiFetch<{ members: FamilyMember[] }>("/api/family/members"),
  createFamilyMember: (payload: {
    username?: string;
    email?: string;
    display_name: string;
    avatar_emoji: string;
    password?: string;
  }) =>
    apiFetch<FamilyMember & { temp_password: string }>("/api/family/members", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateFamilyMember: (
    memberId: string,
    payload: Partial<{ display_name: string; email: string; avatar_emoji: string; active: boolean }>,
  ) =>
    apiFetch<FamilyMember>(`/api/family/members/${memberId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  resetMemberPassword: (memberId: string, new_password?: string) =>
    apiFetch<{ ok: boolean; id: string; username: string; temp_password: string }>(
      `/api/family/members/${memberId}/reset-password`,
      {
        method: "POST",
        body: JSON.stringify(new_password ? { new_password } : {}),
      },
    ),
  deleteFamilyMember: (memberId: string) =>
    apiFetch<{ ok: boolean }>(`/api/family/members/${memberId}`, { method: "DELETE" }),
  getFamilyAiSettings: () => apiFetch<FamilyAiSettings>("/api/family/ai-settings"),
  updateFamilyAiSettings: (ai_routing: AiRoutingMode) =>
    apiFetch<FamilyAiSettings>("/api/family/ai-settings", {
      method: "PUT",
      body: JSON.stringify({ ai_routing }),
    }),
  getFamilyAiUsage: () => apiFetch<FamilyAiUsage>("/api/family/ai-usage"),

  // Super Admin Console
  adminGetStats: () => apiFetch<AdminStats>("/api/admin/stats"),
  adminListFamilies: (params: { search?: string; status?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.search) q.set("search", params.search);
    if (params.status && params.status !== "all") q.set("status", params.status);
    const qs = q.toString();
    return apiFetch<{ families: AdminFamily[] }>(`/api/admin/families${qs ? `?${qs}` : ""}`);
  },
  adminCreateFamily: (payload: {
    name: string;
    owner_username?: string;
    owner_email?: string;
    owner_display_name: string;
    owner_password?: string;
    parent_pin: string;
    max_children: number;
    max_devices: number;
    ai_monthly_quota: number;
    expires_at?: string | null;
    notes?: string;
  }) =>
    apiFetch<AdminFamily & { temp_password: string }>("/api/admin/families", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  adminUpdateFamily: (
    familyId: string,
    payload: Partial<{
      name: string;
      max_children: number;
      max_devices: number;
      ai_monthly_quota: number;
      expires_at: string | null;
      notes: string;
    }>,
  ) =>
    apiFetch<AdminFamily>(`/api/admin/families/${familyId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  adminSuspendFamily: (familyId: string) =>
    apiFetch<AdminFamily>(`/api/admin/families/${familyId}/suspend`, { method: "POST" }),
  adminResumeFamily: (familyId: string, expires_at?: string | null) =>
    apiFetch<AdminFamily>(`/api/admin/families/${familyId}/resume`, {
      method: "POST",
      body: JSON.stringify(expires_at !== undefined ? { expires_at } : {}),
    }),
  adminResetOwnerPassword: (familyId: string, new_password?: string) =>
    apiFetch<{ ok: boolean; username: string; temp_password: string }>(
      `/api/admin/families/${familyId}/reset-owner-password`,
      {
        method: "POST",
        body: JSON.stringify(new_password ? { new_password } : {}),
      },
    ),
  adminDeleteFamily: (familyId: string) =>
    apiFetch<{ ok: boolean }>(`/api/admin/families/${familyId}`, { method: "DELETE" }),
  adminListActivationCodes: () =>
    apiFetch<{ codes: AdminActivationCode[] }>("/api/admin/activation-codes"),
  adminCreateActivationCodes: (payload: {
    note: string;
    count: number;
    max_children: number;
    max_devices: number;
    ai_monthly_quota: number;
    duration_days: number | null;
    valid_until?: string | null;
  }) =>
    apiFetch<{ codes: AdminActivationCode[] }>("/api/admin/activation-codes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  adminRevokeActivationCode: (codeId: string) =>
    apiFetch<{ ok: boolean; id: string; status: string }>(
      `/api/admin/activation-codes/${codeId}/revoke`,
      { method: "POST" },
    ),
  adminGetPlatform: () => apiFetch<AdminPlatform>("/api/admin/platform"),
  adminPatchPlatform: (payload: Partial<{
    public_base_url: string;
    default_ai_monthly_quota: number;
    server_ai_monthly_cap: number;
    google_client_id: string;
    google_client_secret: string;
    password_login_enabled: boolean;
  }>) =>
    apiFetch<AdminPlatform>("/api/admin/platform", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  // Live, Devices & Control
  getLive: () => apiFetch<LiveState>("/api/control/live"),
  listDevices: () => apiFetch<{ devices: ManagedDevice[] }>("/api/devices"),
  createDevice: (payload: { name: string; device_type: DeviceType; ip_address?: string }) =>
    apiFetch<ManagedDevice & { device_token: string }>("/api/devices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDevice: (
    deviceId: string,
    payload: Partial<{ name: string; device_type: DeviceType; ip_address: string }>,
  ) =>
    apiFetch<ManagedDevice>(`/api/devices/${deviceId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteDevice: (deviceId: string) =>
    apiFetch<{ ok: boolean }>(`/api/devices/${deviceId}`, { method: "DELETE" }),
  getDeviceToken: (deviceId: string) =>
    apiFetch<{ device_id: string; device_token: string }>(`/api/devices/${deviceId}/token`),
  rotateDeviceToken: (deviceId: string) =>
    apiFetch<{ device_id: string; device_token: string }>(
      `/api/devices/${deviceId}/rotate-token`,
      { method: "POST" },
    ),
  createDevicePairingCode: (deviceId: string) =>
    apiFetch<{
      device_id: string;
      device_name: string;
      device_type: DeviceType;
      code: string;
      expires_at: string;
      expires_in_sec: number;
      server_url: string;
    }>(`/api/devices/${deviceId}/pairing-code`, { method: "POST" }),
  restoreBackup: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch<{ ok: boolean; restored_media: number }>("/api/system/restore", {
      method: "POST",
      body: fd,
    });
  },
  lockTv: (device_id?: string) =>
    apiFetch<{ ok: boolean }>("/api/control/lock", {
      method: "POST",
      body: JSON.stringify(device_id ? { device_id } : {}),
    }),
  addMinutes: (child_id: string, minutes: number) =>
    apiFetch<{ ok: boolean }>("/api/control/add-minutes", {
      method: "POST",
      body: JSON.stringify({ child_id, minutes }),
    }),
  setAdultMode: (enabled: boolean, duration_min = 120, device_id?: string) =>
    apiFetch<{ ok: boolean; adult_mode: boolean }>("/api/control/adult-mode", {
      method: "POST",
      body: JSON.stringify({ enabled, duration_min, ...(device_id ? { device_id } : {}) }),
    }),
  standbyTv: (device_id?: string) =>
    apiFetch<{ ok: boolean }>("/api/control/standby", {
      method: "POST",
      body: JSON.stringify(device_id ? { device_id } : {}),
    }),

  // Overtime
  listOvertime: (statusFilter: "pending" | "all" = "pending") =>
    apiFetch<{ requests: OvertimeRequest[] }>(`/api/overtime?status=${statusFilter}`),
  decideOvertime: (requestId: string, decision: "approve" | "deny", approved_minutes?: number) =>
    apiFetch<OvertimeRequest>(`/api/overtime/${requestId}/decide`, {
      method: "POST",
      body: JSON.stringify(
        decision === "approve" ? { decision, approved_minutes } : { decision },
      ),
    }),

  // Messages & Templates
  listMessages: () => apiFetch<{ messages: TvMessage[] }>("/api/messages"),
  sendMessage: (payload: {
    text: string;
    display_type: "banner" | "popup";
    tts: boolean;
    duration_sec: number;
    sender?: string;
    device_id?: string;
  }) =>
    apiFetch<TvMessage>("/api/messages/send", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listTemplates: () => apiFetch<{ templates: MessageTemplate[] }>("/api/messages/templates"),
  createTemplate: (emoji: string, text: string) =>
    apiFetch<MessageTemplate>("/api/messages/templates", {
      method: "POST",
      body: JSON.stringify({ emoji, text }),
    }),
  deleteTemplate: (id: string) =>
    apiFetch<{ ok: boolean }>(`/api/messages/templates/${id}`, { method: "DELETE" }),

  // Profiles, Schedules & Apps
  listProfiles: () => apiFetch<{ profiles: ChildProfile[] }>("/api/profiles"),
  createProfile: (payload: Partial<ChildProfile> & { name: string; grade: string }) =>
    apiFetch<ChildProfile>("/api/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProfile: (id: string, payload: Record<string, unknown>) =>
    apiFetch<ChildProfile>(`/api/profiles/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteProfile: (id: string) =>
    apiFetch<{ ok: boolean }>(`/api/profiles/${id}`, { method: "DELETE" }),
  uploadProfileAvatar: (profileId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch<ChildProfile>(`/api/profiles/${profileId}/avatar`, {
      method: "POST",
      body: fd,
    });
  },
  deleteProfileAvatar: (profileId: string) =>
    apiFetch<ChildProfile>(`/api/profiles/${profileId}/avatar`, {
      method: "DELETE",
    }),

  // Rewards Store & Stars
  getRewardsOverview: () => apiFetch<RewardsOverview>("/api/rewards/overview"),
  createRewardItem: (payload: {
    title: string;
    icon: string;
    description?: string;
    star_cost: number;
    reward_type: RewardType;
    minutes_value?: number;
    child_id?: string;
    enabled?: boolean;
  }) =>
    apiFetch<RewardItem>("/api/rewards/items", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateRewardItem: (itemId: string, payload: Partial<RewardItem>) =>
    apiFetch<RewardItem>(`/api/rewards/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteRewardItem: (itemId: string) =>
    apiFetch<{ ok: boolean }>(`/api/rewards/items/${itemId}`, {
      method: "DELETE",
    }),
  decideRewardRedemption: (redemptionId: string, decision: "fulfill" | "reject") =>
    apiFetch<{ ok: boolean; status: RewardRedemption["status"]; refunded_stars: number }>(
      `/api/rewards/redemptions/${redemptionId}/decide`,
      {
        method: "POST",
        body: JSON.stringify({ decision }),
      },
    ),
  adjustChildStars: (child_id: string, delta: number, reason: string) =>
    apiFetch<{ ok: boolean; stars: number; delta: number }>("/api/rewards/stars/adjust", {
      method: "POST",
      body: JSON.stringify({ child_id, delta, reason }),
    }),
  addSchedule: (profileId: string, payload: Omit<BlockedSchedule, "id" | "child_id">) =>
    apiFetch<BlockedSchedule>(`/api/profiles/${profileId}/schedules`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSchedule: (scheduleId: string, payload: Partial<BlockedSchedule>) =>
    apiFetch<BlockedSchedule>(`/api/profiles/schedules/${scheduleId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteSchedule: (scheduleId: string) =>
    apiFetch<{ ok: boolean }>(`/api/profiles/schedules/${scheduleId}`, { method: "DELETE" }),
  setAppRule: (profileId: string, packageName: string, allowed: boolean) =>
    apiFetch<{ ok?: boolean }>(`/api/profiles/${profileId}/apps/${encodeURIComponent(packageName)}`, {
      method: "PUT",
      body: JSON.stringify({ allowed }),
    }),
  redeemStars: (profileId: string) =>
    apiFetch<{ ok: boolean; remaining_stars: number; minutes: number }>(
      `/api/profiles/${profileId}/redeem-stars`,
      { method: "POST" },
    ),

  // Subjects & Questions
  listSubjects: () => apiFetch<{ subjects: Subject[] }>("/api/subjects"),
  createSubject: (payload: { name: string; icon: string; color: string; bg: string; tts_enabled: boolean }) =>
    apiFetch<Subject>("/api/subjects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteSubject: (id: string) =>
    apiFetch<{ ok: boolean }>(`/api/subjects/${id}`, { method: "DELETE" }),

  listQuestions: (
    params: {
      subject_id?: string;
      grade_group?: string;
      exam_pack?: string;
      search?: string;
      scope?: QuestionScope;
      limit?: number;
      offset?: number;
    } = {},
  ) => {
    const q = new URLSearchParams();
    if (params.subject_id) q.set("subject_id", params.subject_id);
    if (params.grade_group) q.set("grade_group", params.grade_group);
    if (params.exam_pack) q.set("exam_pack", params.exam_pack);
    if (params.search) q.set("search", params.search);
    if (params.scope && params.scope !== "all") q.set("scope", params.scope);
    if (params.limit) q.set("limit", String(params.limit));
    if (params.offset) q.set("offset", String(params.offset));
    const qs = q.toString();
    return apiFetch<{
      questions: Question[];
      total: number;
      shared_total?: number;
      private_total?: number;
    }>(`/api/questions${qs ? `?${qs}` : ""}`);
  },
  bulkQuestionsAction: (
    ids: string[],
    action: "enable" | "disable" | "delete" | "reclassify",
    extra?: { grade_group?: string; subject_id?: string },
  ) =>
    apiFetch<{ ok: boolean; action: string; affected: number }>("/api/questions/bulk", {
      method: "POST",
      body: JSON.stringify({ ids, action, ...extra }),
    }),
  updateExamPack: (
    examPack: string,
    payload: { grade_group?: string; subject_id?: string; new_name?: string },
  ) =>
    apiFetch<{ ok: boolean; exam_pack: string; updated: number }>(
      `/api/questions/exam-packs/${encodeURIComponent(examPack)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      },
    ),
  getQuestionsExportUrl: (params: {
    format: "csv" | "json";
    subject_id?: string;
    grade_group?: string;
    exam_pack?: string;
    search?: string;
    scope?: QuestionScope;
  }) => {
    const q = new URLSearchParams();
    q.set("format", params.format);
    if (params.subject_id) q.set("subject_id", params.subject_id);
    if (params.grade_group) q.set("grade_group", params.grade_group);
    if (params.exam_pack) q.set("exam_pack", params.exam_pack);
    if (params.search) q.set("search", params.search);
    if (params.scope && params.scope !== "all") q.set("scope", params.scope);
    return `/api/questions/export?${q.toString()}`;
  },
  createQuestion: (payload: {
    subject_id: string;
    grade_group: string;
    topic: string;
    prompt: string;
    options: string[];
    answer_index: number;
    explain: string;
    tts_text: string | null;
  }) =>
    apiFetch<Question>("/api/questions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateQuestion: (id: string, payload: Partial<Question>) =>
    apiFetch<Question>(`/api/questions/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteQuestion: (id: string) =>
    apiFetch<{ ok: boolean }>(`/api/questions/${id}`, { method: "DELETE" }),
  importQuestionsRaw: (payload: {
    content: string;
    format: string;
    default_subject_id?: string;
    default_grade_group?: string;
  }) =>
    apiFetch<{ inserted: number; total_parsed: number; errors: string[] }>("/api/questions/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  importQuestionsFile: (file: File, default_subject_id?: string, default_grade_group?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    if (default_subject_id) fd.append("default_subject_id", default_subject_id);
    if (default_grade_group) fd.append("default_grade_group", default_grade_group);
    return apiFetch<{ inserted: number; total_parsed: number; errors: string[] }>(
      "/api/questions/import-file",
      { method: "POST", body: fd },
    );
  },
  aiGenerateQuestions: (payload: {
    subject_id: string;
    grade_group: string;
    prompt: string;
    count: number;
    save: boolean;
    questions?: AiGeneratedQuestion[];
    connection_id?: string | null;
    thinking_level?: ThinkingLevel | null;
  }) =>
    apiFetch<{ generated: AiGeneratedQuestion[]; saved_count: number; ai_usage?: AiUsageSummary }>(
      "/api/questions/ai-generate",
      { method: "POST", body: JSON.stringify(payload) },
    ),
  listAiConnections: () =>
    apiFetch<{
      connections: AiConnection[];
      catalog: Record<AiProvider, AiProviderCatalogItem>;
    }>("/api/system/ai-connections"),
  createAiConnection: (payload: {
    name: string;
    provider: AiProvider;
    api_key: string;
    model: string;
    thinking_level: ThinkingLevel;
    enabled: boolean;
    is_system_pool?: boolean;
  }) =>
    apiFetch<AiConnection>("/api/system/ai-connections", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAiConnection: (
    id: string,
    payload: Partial<{
      name: string;
      provider: AiProvider;
      api_key: string;
      model: string;
      thinking_level: ThinkingLevel;
      enabled: boolean;
      priority: number;
      is_system_pool: boolean;
    }>,
  ) =>
    apiFetch<AiConnection>(`/api/system/ai-connections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  reorderAiConnections: (ordered_ids: string[]) =>
    apiFetch<{ connections: AiConnection[] }>("/api/system/ai-connections/reorder", {
      method: "POST",
      body: JSON.stringify({ ordered_ids }),
    }),
  deleteAiConnection: (id: string) =>
    apiFetch<{ ok: boolean }>(`/api/system/ai-connections/${id}`, { method: "DELETE" }),
  testAiConnection: (payload: {
    connection_id?: string;
    provider?: AiProvider;
    api_key?: string;
  }) =>
    apiFetch<{ ok: boolean; status: string; models: string[]; detail: string }>(
      "/api/system/ai-connections/test",
      { method: "POST", body: JSON.stringify(payload) },
    ),
  listExamPacks: () =>
    apiFetch<{ exam_packs: ExamPackSummary[] }>("/api/questions/exam-packs"),
  deleteExamPack: (examPack: string) =>
    apiFetch<{ ok: boolean; deleted: number }>(
      `/api/questions/exam-packs/${encodeURIComponent(examPack)}`,
      { method: "DELETE" },
    ),
  smartImportAnalyze: (formData: FormData) =>
    apiFetch<SmartImportAnalyzeResponse>("/api/questions/smart-import/analyze", {
      method: "POST",
      body: formData,
    }),
  smartImportCommit: (payload: {
    subject_id?: string;
    new_subject?: {
      name: string;
      icon: string;
      color: string;
      bg: string;
      tts_enabled: boolean;
    };
    grade_group: string;
    exam_pack: string;
    source: "import" | "ai";
    assign_child_ids: string[];
    pin_exam_pack: boolean;
    questions: Array<{
      topic: string;
      prompt: string;
      options: string[];
      answer_index: number;
      explain: string;
      tts_text?: string | null;
      image_url?: string | null;
    }>;
  }) =>
    apiFetch<{
      ok: boolean;
      saved_count: number;
      subject_id: string;
      exam_pack: string;
      pinned: boolean;
    }>("/api/questions/smart-import/commit", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Analytics & System
  getAnalytics: (days = 7, childId?: string) => {
    const q = new URLSearchParams({ days: String(days) });
    if (childId) q.set("child_id", childId);
    return apiFetch<AnalyticsSummary>(`/api/analytics/summary?${q.toString()}`);
  },
  sendDailyReport: () =>
    apiFetch<{ ok: boolean; report: string }>("/api/analytics/send-daily-report", {
      method: "POST",
    }),
  getSystemSettings: () => apiFetch<SystemSettings>("/api/system/settings"),
  patchSystemSettings: (payload: Record<string, unknown>) =>
    apiFetch<SystemSettings>("/api/system/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getTvToken: () => apiFetch<{ tv_token: string }>("/api/system/tv-token"),
  testTelegram: (token?: string, chat_ids?: string) =>
    apiFetch<{ ok: boolean; sent?: number; detail?: string }>("/api/system/telegram/test", {
      method: "POST",
      body: JSON.stringify({ token: token || undefined, chat_ids }),
    }),
  testZalo: (token?: string, chat_ids?: string) =>
    apiFetch<{ ok: boolean; sent?: number; detail?: string }>("/api/system/zalo/test", {
      method: "POST",
      body: JSON.stringify({ token: token || undefined, chat_ids }),
    }),
  discoverZaloChats: (token?: string) =>
    apiFetch<{
      ok: boolean;
      chats: Array<{ chat_id: string; display_name: string; chat_type?: string }>;
      detail: string;
    }>("/api/system/zalo/discover-chats", {
      method: "POST",
      body: JSON.stringify({ token: token || undefined }),
    }),
  getVapidPublicKey: () =>
    apiFetch<{ public_key: string; supported: boolean }>("/api/system/push/vapid-public-key"),
  subscribePush: (payload: {
    endpoint: string;
    p256dh: string;
    auth: string;
    user_agent: string;
  }) =>
    apiFetch<{ ok: boolean }>("/api/system/push/subscribe", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  unsubscribePush: (endpoint: string) =>
    apiFetch<{ ok: boolean }>(
      `/api/system/push/subscribe?endpoint=${encodeURIComponent(endpoint)}`,
      { method: "DELETE" },
    ),
  testWebPush: () =>
    apiFetch<{ ok: boolean; sent: number; total: number; removed: number; detail: string }>(
      "/api/system/push/test",
      { method: "POST" },
    ),
  triggerTvUpdate: (device_id?: string) =>
    apiFetch<{ ok: boolean; delivered_tv_clients: number }>("/api/control/trigger-update", {
      method: "POST",
      body: JSON.stringify(device_id ? { device_id } : {}),
    }),
  createApkShareLink: () =>
    apiFetch<{ url_path: string; expires_in_sec: number; version_name: string }>(
      "/api/system/apk-share-link",
      { method: "POST" },
    ),
  getAppVersion: () =>
    apiFetch<{
      version_code: number;
      version_name: string;
      apk_available: boolean;
      apk_size_bytes?: number;
      apk_sha256?: string;
    }>("/api/tv/app-version"),
};
