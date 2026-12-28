import type {
  AiConnection,
  AiGeneratedQuestion,
  AiProvider,
  AiProviderCatalogItem,
  AiUsageSummary,
  AnalyticsSummary,
  BlockedSchedule,
  ChildProfile,
  ExamPackSummary,
  LiveState,
  MessageTemplate,
  OvertimeRequest,
  Question,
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
  // Auth
  authStatus: () => apiFetch<{ authenticated: boolean }>("/api/auth/status"),
  login: (password: string) =>
    apiFetch<{ ok: boolean; token: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  logout: () => apiFetch<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  changePassword: (current_password: string, new_password: string) =>
    apiFetch<{ ok: boolean }>("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),

  // Live & Control
  getLive: () => apiFetch<LiveState>("/api/control/live"),
  lockTv: () => apiFetch<{ ok: boolean }>("/api/control/lock", { method: "POST" }),
  addMinutes: (child_id: string, minutes: number) =>
    apiFetch<{ ok: boolean }>("/api/control/add-minutes", {
      method: "POST",
      body: JSON.stringify({ child_id, minutes }),
    }),
  setAdultMode: (enabled: boolean, duration_min = 120) =>
    apiFetch<{ ok: boolean; adult_mode: boolean }>("/api/control/adult-mode", {
      method: "POST",
      body: JSON.stringify({ enabled, duration_min }),
    }),
  standbyTv: () => apiFetch<{ ok: boolean }>("/api/control/standby", { method: "POST" }),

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
      limit?: number;
      offset?: number;
    } = {},
  ) => {
    const q = new URLSearchParams();
    if (params.subject_id) q.set("subject_id", params.subject_id);
    if (params.grade_group) q.set("grade_group", params.grade_group);
    if (params.exam_pack) q.set("exam_pack", params.exam_pack);
    if (params.search) q.set("search", params.search);
    if (params.limit) q.set("limit", String(params.limit));
    if (params.offset) q.set("offset", String(params.offset));
    const qs = q.toString();
    return apiFetch<{ questions: Question[]; total: number }>(`/api/questions${qs ? `?${qs}` : ""}`);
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
  getAnalytics: (days = 7) => apiFetch<AnalyticsSummary>(`/api/analytics/summary?days=${days}`),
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
  getAppVersion: () =>
    apiFetch<{ version_code: number; version_name: string; apk_available: boolean }>(
      "/api/tv/app-version",
    ),
};
