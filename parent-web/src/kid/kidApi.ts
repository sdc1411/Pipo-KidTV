import { useEffect, useState } from "react";
import type { ChildBadge, RewardItem, RewardRedemption } from "../types";

export interface KidProfile {
  id: string;
  name: string;
  grade: string;
  avatar: string;
  avatar_url?: string;
  color: string;
  bg_soft: string;
  stars: number;
  streak: number;
  questions_to_unlock: number;
  wrong_lock_sec: number;
  wrong_penalty_extra_q?: number;
  today_used_min: number;
  today_limit_min: number;
  today_remaining_min: number;
  badges?: ChildBadge[];
  badges_unlocked?: number;
}

export interface KidSubject {
  id: string;
  name: string;
  icon: string;
  color: string;
  bg: string;
  tts_enabled: boolean;
}

export interface KidQuestion {
  id: string;
  subject_id: string;
  grade_group: string;
  topic: string;
  prompt: string;
  options: string[];
  answer_index: number;
  explain: string;
  tts_text: string | null;
  image_url: string | null;
  exam_pack?: string;
}

export interface KidQuizResultItem {
  question_id: string;
  subject_id: string;
  topic: string;
  is_correct: boolean;
  is_makeup: boolean;
}

export interface KidBootstrap {
  server_time: string;
  profiles: KidProfile[];
  subjects: KidSubject[];
  rewards: RewardItem[];
  recent_redemptions: RewardRedemption[];
  settings?: {
    tts_read_questions?: boolean;
    tts_read_explain?: boolean;
  };
  offline_questions?: Record<string, KidQuestion[]>;
}

export interface PendingKidSubmission {
  submission_id: string;
  child_id: string;
  results: KidQuizResultItem[];
  base_goal: number;
  created_at_ms: number;
}

export const KID_STORAGE_KEYS = {
  token: "pipo_kid_device_token",
  deviceName: "pipo_kid_device_name",
  activeChild: "pipo_kid_active_child",
  pendingQuizzes: "pipo_kid_pending_quizzes",
} as const;

export function getStoredKidToken(): string {
  try {
    return window.localStorage.getItem(KID_STORAGE_KEYS.token) || "";
  } catch {
    return "";
  }
}

export function saveKidPairing(token: string, deviceName: string): void {
  try {
    window.localStorage.setItem(KID_STORAGE_KEYS.token, token);
    window.localStorage.setItem(KID_STORAGE_KEYS.deviceName, deviceName);
  } catch {
    // ignore storage errors
  }
}

export function clearKidPairing(): void {
  try {
    window.localStorage.removeItem(KID_STORAGE_KEYS.token);
    window.localStorage.removeItem(KID_STORAGE_KEYS.deviceName);
  } catch {
    // ignore storage errors
  }
}

export function getPendingKidQuizzes(): PendingKidSubmission[] {
  try {
    const raw = window.localStorage.getItem(KID_STORAGE_KEYS.pendingQuizzes);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function savePendingKidQuizzes(items: PendingKidSubmission[]): void {
  try {
    window.localStorage.setItem(
      KID_STORAGE_KEYS.pendingQuizzes,
      JSON.stringify(items.slice(-20)),
    );
  } catch {
    // ignore storage errors
  }
}

/** Reads the queue again right before writing, so a quiz added meanwhile is not lost. */
export function removePendingKidQuiz(submissionId: string): void {
  savePendingKidQuizzes(getPendingKidQuizzes().filter((x) => x.submission_id !== submissionId));
}

export function computeKidQuizStars(
  results: KidQuizResultItem[],
  baseGoal: number,
): { primaryCorrect: number; makeupCorrect: number; wrongCount: number; starsEarned: number } {
  const goal = Math.max(1, baseGoal || 1);
  const wrongCount = results.filter((r) => !r.is_correct).length;
  const explicitMakeup = results.filter((r) => r.is_correct && r.is_makeup).length;
  const explicitPrimary = results.filter((r) => r.is_correct && !r.is_makeup).length;

  let primaryCorrect = explicitPrimary;
  let makeupCorrect = explicitMakeup;
  let creditedMakeup = 0;

  if (wrongCount > 0) {
    if (explicitMakeup > 0) {
      const maxPrimary = Math.max(0, goal - wrongCount);
      if (explicitPrimary > maxPrimary && explicitPrimary + explicitMakeup > goal) {
        const overflow = explicitPrimary - maxPrimary;
        primaryCorrect = maxPrimary;
        makeupCorrect = explicitMakeup + overflow;
      }
    } else if (explicitPrimary > goal) {
      primaryCorrect = Math.max(0, goal - wrongCount);
      makeupCorrect = explicitPrimary - primaryCorrect;
    }
    creditedMakeup = Math.min(makeupCorrect, wrongCount);
  } else {
    primaryCorrect = explicitPrimary + explicitMakeup;
    makeupCorrect = 0;
  }

  const raw = primaryCorrect * 5 + creditedMakeup * 2 - wrongCount;
  return {
    primaryCorrect,
    makeupCorrect,
    wrongCount,
    starsEarned: Math.max(0, raw),
  };
}

export class KidApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** The server will never accept this submission (e.g. the child's profile was deleted). */
export function isPermanentRejection(err: unknown): boolean {
  return err instanceof KidApiError && [400, 404, 422].includes(err.status);
}

function isSameOrigin(url: string): boolean {
  try {
    return new URL(url, window.location.href).origin === window.location.origin;
  } catch {
    return false;
  }
}

async function kidFetch<T>(
  path: string,
  token: string,
  options: RequestInit = {},
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { "X-TV-Token": token } : {}),
    ...(options.headers as Record<string, string> | undefined),
  };
  const resp = await fetch(path, { ...options, headers });
  if (!resp.ok) {
    let detail = `Lỗi máy chủ (${resp.status})`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-JSON
    }
    throw new KidApiError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

export const kidApi = {
  pairWithCode: (code: string) =>
    kidFetch<{
      ok: boolean;
      device_id: string;
      device_name: string;
      device_type: string;
      device_token: string;
    }>("/api/tv/pair", "", {
      method: "POST",
      body: JSON.stringify({ code: code.replace(/\D/g, "") }),
    }),

  fetchBootstrap: (token: string) =>
    kidFetch<KidBootstrap>("/api/tv/bootstrap", token),

  startQuiz: (
    token: string,
    childId: string,
    count: number,
    subjectId?: string,
    excludeIds: string[] = [],
  ) =>
    kidFetch<{ child_id: string; questions: KidQuestion[] }>("/api/tv/quiz/start", token, {
      method: "POST",
      body: JSON.stringify({
        child_id: childId,
        count,
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(excludeIds.length > 0 ? { exclude_ids: excludeIds } : {}),
      }),
    }),

  completeQuiz: (
    token: string,
    payload: {
      child_id: string;
      results: KidQuizResultItem[];
      base_goal: number;
      submission_id: string;
    },
  ) =>
    kidFetch<{
      duplicate?: boolean;
      primary_correct: number;
      makeup_correct: number;
      wrong_count: number;
      stars_earned: number;
      total_stars: number;
      badges?: ChildBadge[];
      newly_unlocked_badges?: ChildBadge[];
    }>("/api/tv/quiz/complete", token, {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        grant_session: false,
        earn_bonus: false,
      }),
    }),

  redeemReward: (token: string, childId: string, rewardId: string) =>
    kidFetch<{
      ok: boolean;
      reward_title: string;
      reward_type: string;
      minutes_value: number;
      remaining_stars: number;
    }>("/api/tv/rewards/redeem", token, {
      method: "POST",
      body: JSON.stringify({ child_id: childId, reward_id: rewardId }),
    }),

  sendHeartbeat: (token: string, childId: string | null, mode: string) => {
    const isTablet = typeof window !== "undefined" && Math.min(window.innerWidth, window.innerHeight) >= 600;
    return kidFetch<{ ok: boolean }>("/api/tv/heartbeat", token, {
      method: "POST",
      body: JSON.stringify({
        mode,
        active_child_id: childId,
        active_app_label: "PIPO Bé Web",
        session_remaining_sec: 0,
        adult_mode: false,
        apk_version: "web",
        device_type: isTablet ? "tablet" : "phone",
      }),
    });
  },
};

const imageBlobCache = new Map<string, string>();

export function useTokenImage(url: string | null | undefined, token: string): string | null {
  const [blobUrl, setBlobUrl] = useState<string | null>(() => {
    if (!url || !token) return null;
    return imageBlobCache.get(`${token}:${url}`) ?? null;
  });

  useEffect(() => {
    if (!url || !token) {
      setBlobUrl(null);
      return;
    }
    const cacheKey = `${token}:${url}`;
    const cached = imageBlobCache.get(cacheKey);
    if (cached) {
      setBlobUrl(cached);
      return;
    }
    let cancelled = false;
    void fetch(url, isSameOrigin(url) ? { headers: { "X-TV-Token": token } } : undefined)
      .then((res) => (res.ok ? res.blob() : null))
      .then((blob) => {
        if (cancelled || !blob) return;
        const created = URL.createObjectURL(blob);
        imageBlobCache.set(cacheKey, created);
        setBlobUrl(created);
      })
      .catch(() => {
        if (!cancelled) setBlobUrl(null);
      });
    return () => {
      cancelled = true;
    };
  }, [url, token]);

  return blobUrl;
}

export function speakKidText(text: string, lang: "en-US" | "vi-VN", rate = 1): void {
  try {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang;
    utter.rate = rate;
    window.speechSynthesis.speak(utter);
  } catch {
    // ignore speech errors on unsupported browsers
  }
}
