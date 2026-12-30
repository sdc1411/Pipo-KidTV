import { useCallback, useEffect, useRef, useState } from "react";
import { Gift, Home, LogOut, PencilLine, Volume2, X } from "lucide-react";
import { ConfirmModal, Modal } from "../components/Modal";
import { useAlert } from "../contexts/AlertContext";
import type { ChildBadge, RewardItem, RewardRedemption } from "../types";
import {
  clearKidPairing,
  computeKidQuizStars,
  getPendingKidQuizzes,
  getStoredKidToken,
  isPermanentRejection,
  KidApiError,
  KID_STORAGE_KEYS,
  kidApi,
  removePendingKidQuiz,
  saveKidPairing,
  savePendingKidQuizzes,
  speakKidText,
  useTokenImage,
  type KidBootstrap,
  type KidProfile,
  type KidQuestion,
  type KidQuizResultItem,
} from "./kidApi";

interface TokenAvatarProps {
  emoji: string;
  avatarUrl?: string;
  token: string;
  bg?: string;
  size?: number;
}

function TokenAvatar({ emoji, avatarUrl, token, bg = "#FCE7F3", size = 30 }: TokenAvatarProps) {
  const imgUrl = useTokenImage(avatarUrl, token);
  return (
    <span
      style={{
        width: size,
        height: size,
        borderRadius: 999,
        background: bg,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        overflow: "hidden",
        flexShrink: 0,
        fontSize: Math.round(size * 0.54),
      }}
    >
      {imgUrl ? (
        <img
          src={imgUrl}
          alt="Avatar"
          style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
        />
      ) : (
        emoji || "🧒"
      )}
    </span>
  );
}

interface QuestionMediaProps {
  imageUrl?: string | null;
  token: string;
}

function QuestionMedia({ imageUrl, token }: QuestionMediaProps) {
  const imgUrl = useTokenImage(imageUrl, token);
  if (!imgUrl) return null;
  return (
    <img
      src={imgUrl}
      alt="Hình minh họa câu hỏi"
      style={{
        width: "100%",
        maxHeight: 190,
        objectFit: "contain",
        borderRadius: 14,
        background: "#F8FAFC",
      }}
    />
  );
}

type KidScreen = "home" | "quiz" | "summary" | "store";

interface ActiveQuiz {
  baseGoal: number;
  /** Correct answers needed to finish: baseGoal plus the extra makeup questions. */
  required: number;
  deck: KidQuestion[];
  makeupQueue: KidQuestion[];
  current: KidQuestion;
  currentIsMakeup: boolean;
  primaryCorrect: number;
  makeupCorrect: number;
  pendingMakeup: number;
  wrongCount: number;
  selectedIdx: number | null;
  results: KidQuizResultItem[];
  waitSec: number;
}

interface QuizSummary {
  primaryCorrect: number;
  makeupCorrect: number;
  wrongCount: number;
  starsEarned: number;
  totalStars: number;
  queuedOffline: boolean;
  newBadges?: ChildBadge[];
}

const OPTION_LETTERS = ["A", "B", "C", "D"];
const OPTION_COLORS = ["#E41E66", "#0284C7", "#48B158", "#F97316"];

export function KidWebApp() {
  const { showAlert } = useAlert();
  const [token, setToken] = useState<string>(() => getStoredKidToken());
  const [pairMode, setPairMode] = useState<"code" | "token">("code");
  const [pairCodeInput, setPairCodeInput] = useState<string>(() => {
    try {
      const p = new URLSearchParams(window.location.search).get("code") || "";
      return p.replace(/\D/g, "").slice(0, 6);
    } catch {
      return "";
    }
  });
  const [manualTokenInput, setManualTokenInput] = useState("");
  const [pairing, setPairing] = useState(false);

  const [bootstrap, setBootstrap] = useState<KidBootstrap | null>(null);
  const [online, setOnline] = useState(true);
  const [activeChildId, setActiveChildId] = useState<string>(() => {
    try {
      return window.localStorage.getItem(KID_STORAGE_KEYS.activeChild) || "";
    } catch {
      return "";
    }
  });

  const [screen, setScreen] = useState<KidScreen>("home");
  const [storeTab, setStoreTab] = useState<"catalog" | "my_gifts">("catalog");
  const [selectedSubjectId, setSelectedSubjectId] = useState<string>("");
  const [quiz, setQuiz] = useState<ActiveQuiz | null>(null);
  const [summary, setSummary] = useState<QuizSummary | null>(null);
  const [loadingQuiz, setLoadingQuiz] = useState(false);
  const [confirmGift, setConfirmGift] = useState<RewardItem | null>(null);
  const [redeeming, setRedeeming] = useState(false);
  const [logoutConfirmOpen, setLogoutConfirmOpen] = useState(false);
  const [exitQuizConfirmOpen, setExitQuizConfirmOpen] = useState(false);

  const submittingRef = useRef(false);
  const [submitting, setSubmitting] = useState(false);
  const waitTimerRef = useRef<number | null>(null);
  const recentShownIdsRef = useRef<Record<string, string[]>>({});
  const profiles = bootstrap?.profiles ?? [];
  const activeProfile: KidProfile | null =
    profiles.find((p) => p.id === activeChildId) ?? profiles[0] ?? null;

  const flushOfflineQuizzes = useCallback(async (activeTok: string) => {
    const queue = getPendingKidQuizzes();
    if (queue.length === 0) return false;
    let syncedAny = false;
    for (const item of queue) {
      try {
        await kidApi.completeQuiz(activeTok, {
          child_id: item.child_id,
          results: item.results,
          base_goal: item.base_goal,
          submission_id: item.submission_id,
        });
        removePendingKidQuiz(item.submission_id);
        syncedAny = true;
      } catch (err) {
        if (!isPermanentRejection(err)) break;
        removePendingKidQuiz(item.submission_id);
      }
    }
    return syncedAny;
  }, []);

  const loadBootstrap = useCallback(
    async (activeTok: string) => {
      try {
        await flushOfflineQuizzes(activeTok);
        const data = await kidApi.fetchBootstrap(activeTok);
        setBootstrap(data);
        setOnline(true);
        setActiveChildId((prev) =>
          data.profiles.some((p) => p.id === prev) ? prev : (data.profiles[0]?.id ?? ""),
        );
      } catch (err) {
        setOnline(false);
        // A parent revoked this device: go back to the pairing screen.
        if (err instanceof KidApiError && err.status === 401 && getStoredKidToken() === activeTok) {
          clearKidPairing();
          setToken("");
          setBootstrap(null);
          setQuiz(null);
          setScreen("home");
          showAlert("Thiết bị đã bị ngắt kết nối. Vui lòng nhập mã ghép nối mới.", { type: "warning" });
        }
      }
    },
    [flushOfflineQuizzes, showAlert],
  );

  useEffect(() => {
    if (!token) return;
    void loadBootstrap(token);
  }, [token, loadBootstrap]);

  useEffect(() => {
    if (!token) return;
    const mode = screen === "quiz" ? "quiz" : "lock";
    const id = window.setInterval(() => {
      void kidApi.sendHeartbeat(token, activeProfile?.id ?? null, mode).catch((err) => {
        setOnline(false);
        if (err instanceof KidApiError && err.status === 401) void loadBootstrap(token);
      });
      void flushOfflineQuizzes(token).then((synced) => {
        if (synced) void loadBootstrap(token);
      });
    }, 30000);
    return () => window.clearInterval(id);
  }, [token, screen, activeProfile?.id, flushOfflineQuizzes, loadBootstrap]);

  useEffect(() => {
    return () => {
      if (waitTimerRef.current) window.clearInterval(waitTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!activeProfile) return;
    try {
      window.localStorage.setItem(KID_STORAGE_KEYS.activeChild, activeProfile.id);
    } catch {
      // ignore
    }
  }, [activeProfile]);

  const handlePair = async () => {
    if (pairMode === "token") {
      const tok = manualTokenInput.trim();
      if (tok.length < 8) {
        showAlert("Vui lòng nhập Token thiết bị hợp lệ.", { type: "warning" });
        return;
      }
      setPairing(true);
      try {
        const data = await kidApi.fetchBootstrap(tok);
        saveKidPairing(tok, "Thiết bị Web");
        setToken(tok);
        setBootstrap(data);
        setOnline(true);
        showAlert("Đã kết nối thiết bị thành công!", { type: "success" });
      } catch (err) {
        showAlert(err instanceof Error ? err.message : "Token không đúng hoặc không kết nối được.", {
          type: "error",
        });
      } finally {
        setPairing(false);
      }
      return;
    }

    const clean = pairCodeInput.replace(/\D/g, "");
    if (clean.length !== 6) {
      showAlert("Vui lòng nhập đúng mã ghép nối 6 chữ số.", { type: "warning" });
      return;
    }
    setPairing(true);
    try {
      const paired = await kidApi.pairWithCode(clean);
      saveKidPairing(paired.device_token, paired.device_name);
      setToken(paired.device_token);
      setPairCodeInput("");
      try {
        window.history.replaceState({}, "", "/kid");
      } catch {
        // ignore
      }
      showAlert(`Đã ghép nối "${paired.device_name}" thành công!`, { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Mã ghép nối không đúng hoặc đã hết hạn.", {
        type: "error",
      });
    } finally {
      setPairing(false);
    }
  };

  const recordShownKidQuestion = (childId: string, questionId: string) => {
    if (!questionId) return;
    const prev = recentShownIdsRef.current[childId] ?? [];
    const next = [...prev.filter((id) => id !== questionId), questionId].slice(-40);
    recentShownIdsRef.current[childId] = next;
  };

  useEffect(() => {
    if (screen === "quiz" && quiz && activeProfile) {
      recordShownKidQuestion(activeProfile.id, quiz.current.id);
    }
  }, [screen, quiz?.current.id, activeProfile]);

  const startQuizRound = async () => {
    if (!activeProfile || !token) return;
    setLoadingQuiz(true);
    try {
      const baseGoal = Math.max(1, activeProfile.questions_to_unlock || 5);
      const exclude = recentShownIdsRef.current[activeProfile.id] ?? [];
      let questions: KidQuestion[] = [];
      try {
        const resp = await kidApi.startQuiz(
          token,
          activeProfile.id,
          Math.max(15, baseGoal * 3),
          selectedSubjectId || undefined,
          exclude,
        );
        questions = resp.questions;
        setOnline(true);
      } catch {
        const offlineAll = bootstrap?.offline_questions?.[activeProfile.id] ?? [];
        const exSet = new Set(exclude);
        const fresh = offlineAll.filter((x) => !exSet.has(x.id));
        const stale = offlineAll.filter((x) => exSet.has(x.id));
        questions = [...fresh, ...stale];
        setOnline(false);
      }
      if (questions.length === 0) {
        showAlert("Chưa tải được câu hỏi. Vui lòng thử lại!", { type: "warning" });
        return;
      }
      const [first, ...rest] = questions;
      setQuiz({
        baseGoal,
        required: baseGoal,
        deck: rest,
        makeupQueue: [],
        current: first,
        currentIsMakeup: false,
        primaryCorrect: 0,
        makeupCorrect: 0,
        pendingMakeup: 0,
        wrongCount: 0,
        selectedIdx: null,
        results: [],
        waitSec: 0,
      });
      setScreen("quiz");
    } finally {
      setLoadingQuiz(false);
    }
  };

  const handleChooseOption = (idx: number) => {
    if (!quiz || quiz.selectedIdx !== null) return;
    const q = quiz.current;
    const ok = idx === q.answer_index;
    const nextResults: KidQuizResultItem[] = [
      ...quiz.results,
      {
        question_id: q.id,
        subject_id: q.subject_id,
        topic: q.topic,
        is_correct: ok,
        is_makeup: quiz.currentIsMakeup,
      },
    ];
    if (ok) {
      setQuiz({
        ...quiz,
        selectedIdx: idx,
        results: nextResults,
        primaryCorrect: quiz.currentIsMakeup ? quiz.primaryCorrect : quiz.primaryCorrect + 1,
        makeupCorrect: quiz.currentIsMakeup ? quiz.makeupCorrect + 1 : quiz.makeupCorrect,
        pendingMakeup: quiz.currentIsMakeup ? Math.max(0, quiz.pendingMakeup - 1) : quiz.pendingMakeup,
        waitSec: 0,
      });
    } else {
      const penalty = quiz.currentIsMakeup ? 0 : Math.max(0, activeProfile?.wrong_penalty_extra_q ?? 1);
      const waitSec = Math.min(3, Math.max(1, activeProfile?.wrong_lock_sec ?? 2));
      setQuiz({
        ...quiz,
        selectedIdx: idx,
        results: nextResults,
        wrongCount: quiz.wrongCount + 1,
        // One makeup replaces the missed question; any further ones are on top of the goal.
        pendingMakeup: quiz.pendingMakeup + penalty,
        required: quiz.required + Math.max(0, penalty - 1),
        makeupQueue: [...quiz.makeupQueue, q],
        waitSec,
      });
      if (bootstrap?.settings?.tts_read_explain !== false) {
        const rightOpt = q.options[q.answer_index] ?? "";
        speakKidText(q.explain || `Chưa đúng rồi. Đáp án đúng là ${rightOpt}`, "vi-VN", 1);
      }
      if (waitTimerRef.current) window.clearInterval(waitTimerRef.current);
      waitTimerRef.current = window.setInterval(() => {
        setQuiz((prev) => {
          if (!prev) {
            if (waitTimerRef.current) window.clearInterval(waitTimerRef.current);
            return null;
          }
          const nextW = Math.max(0, prev.waitSec - 1);
          if (nextW === 0 && waitTimerRef.current) window.clearInterval(waitTimerRef.current);
          return { ...prev, waitSec: nextW };
        });
      }, 1000);
    }
  };

  const handleNextQuestion = async () => {
    if (!quiz || quiz.waitSec > 0 || !activeProfile) return;
    const solved = quiz.primaryCorrect + quiz.makeupCorrect;
    if (solved >= quiz.required) {
      // A second tap while the request is running must not submit (and reward) the quiz again.
      if (submittingRef.current) return;
      submittingRef.current = true;
      setSubmitting(true);
      const localScore = computeKidQuizStars(quiz.results, quiz.baseGoal);
      const submissionId =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `kid_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
      let queuedOffline = false;
      let earned = localScore.starsEarned;
      let totalStars = activeProfile.stars + earned;
      let newBadges: ChildBadge[] = [];
      try {
        const resp = await kidApi.completeQuiz(token, {
          child_id: activeProfile.id,
          results: quiz.results,
          base_goal: quiz.baseGoal,
          submission_id: submissionId,
        });
        earned = resp.stars_earned;
        totalStars = resp.total_stars;
        newBadges = resp.newly_unlocked_badges ?? [];
        setOnline(true);
        void loadBootstrap(token);
      } catch {
        queuedOffline = true;
        setOnline(false);
        const current = getPendingKidQuizzes();
        savePendingKidQuizzes([
          ...current,
          {
            submission_id: submissionId,
            child_id: activeProfile.id,
            results: quiz.results,
            base_goal: quiz.baseGoal,
            created_at_ms: Date.now(),
          },
        ]);
      }
      setSummary({
        primaryCorrect: localScore.primaryCorrect,
        makeupCorrect: localScore.makeupCorrect,
        wrongCount: localScore.wrongCount,
        starsEarned: earned,
        totalStars,
        queuedOffline,
        newBadges,
      });
      submittingRef.current = false;
      setSubmitting(false);
      setQuiz(null);
      setScreen("summary");
      return;
    }

    const forceMakeup =
      quiz.pendingMakeup > 0 && quiz.primaryCorrect >= Math.max(0, quiz.required - quiz.pendingMakeup);
    let nextQ: KidQuestion;
    let nextIsMakeup = false;
    let nextDeck = [...quiz.deck];
    let nextMakeup = [...quiz.makeupQueue];

    if (!forceMakeup && nextDeck.length > 0) {
      nextQ = nextDeck.shift()!;
      nextIsMakeup = false;
    } else if (nextMakeup.length > 0) {
      nextQ = nextMakeup.shift()!;
      nextIsMakeup = quiz.pendingMakeup > 0;
    } else if (nextDeck.length > 0) {
      nextQ = nextDeck.shift()!;
      nextIsMakeup = quiz.pendingMakeup > 0;
    } else {
      nextQ = quiz.current;
      nextIsMakeup = quiz.pendingMakeup > 0;
    }

    setQuiz({
      ...quiz,
      current: nextQ,
      currentIsMakeup: nextIsMakeup,
      deck: nextDeck,
      makeupQueue: nextMakeup,
      selectedIdx: null,
      waitSec: 0,
    });
  };

  const handleConfirmRedeem = async () => {
    if (!confirmGift || !activeProfile || !token) return;
    setRedeeming(true);
    try {
      const resp = await kidApi.redeemReward(token, activeProfile.id, confirmGift.id);
      showAlert(
        confirmGift.reward_type === "tv_minutes"
          ? `Đã cộng +${resp.minutes_value || confirmGift.minutes_value} phút xem TV!`
          : `Đã gửi yêu cầu đổi “${confirmGift.title}” tới Bố Mẹ!`,
        { type: "success" },
      );
      setConfirmGift(null);
      setStoreTab("my_gifts");
      void loadBootstrap(token);
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không đổi được quà.", { type: "error" });
    } finally {
      setRedeeming(false);
    }
  };

  const handleUnpair = () => {
    clearKidPairing();
    setToken("");
    setBootstrap(null);
    setLogoutConfirmOpen(false);
    setScreen("home");
    showAlert("Đã ngắt kết nối thiết bị.", { type: "info" });
  };

  /* ===== UNPAIRED SETUP SCREEN ===== */
  if (!token) {
    return (
      <div
        style={{
          minHeight: "100dvh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: 20,
          background: "linear-gradient(160deg, #FFFDF7 0%, #F0F9FF 50%, #FFF5F8 100%)",
        }}
      >
        <div
          className="pipo-card"
          style={{
            width: "100%",
            maxWidth: 420,
            padding: 26,
            borderRadius: 28,
            display: "flex",
            flexDirection: "column",
            gap: 14,
            textAlign: "center",
          }}
        >
          <div style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 8 }}>
            <span className="pink-dot" />
            <span className="brand-text" style={{ fontSize: "1.35rem" }}>
              PIPO <span style={{ color: "var(--pipo-pink)" }}>Bé</span>
            </span>
          </div>
          <div style={{ fontSize: "0.84rem", color: "var(--text-muted)", fontWeight: 600 }}>
            Học bài tích sao &amp; đổi quà trên iPhone, iPad và mọi thiết bị
          </div>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
              gap: 6,
              padding: 4,
              background: "var(--readonly-bg)",
              borderRadius: 12,
            }}
          >
            <button
              type="button"
              className={`btn btn-sm ${pairMode === "code" ? "btn-pink" : "btn-ghost"}`}
              style={{ border: "none" }}
              onClick={() => setPairMode("code")}
            >
              🔑 Mã 6 số
            </button>
            <button
              type="button"
              className={`btn btn-sm ${pairMode === "token" ? "btn-pink" : "btn-ghost"}`}
              style={{ border: "none" }}
              onClick={() => setPairMode("token")}
            >
              🔐 Token dài
            </button>
          </div>

          {pairMode === "code" ? (
            <div style={{ textAlign: "left" }}>
              <label className="field-label" htmlFor="kid-pair-code">
                Nhập mã 6 số (Bố Mẹ lấy ở mục Hệ thống → Mã 6 số)
              </label>
              <input
                id="kid-pair-code"
                className="pipo-input"
                inputMode="numeric"
                maxLength={6}
                placeholder="VD: 482913"
                value={pairCodeInput}
                onChange={(e) => setPairCodeInput(e.target.value.replace(/\D/g, "").slice(0, 6))}
                style={{ fontSize: "1.4rem", textAlign: "center", letterSpacing: "0.2em", fontWeight: 900 }}
              />
            </div>
          ) : (
            <div style={{ textAlign: "left" }}>
              <label className="field-label" htmlFor="kid-manual-token">
                Dán Token thiết bị
              </label>
              <input
                id="kid-manual-token"
                className="pipo-input"
                placeholder="Token thiết bị..."
                value={manualTokenInput}
                onChange={(e) => setManualTokenInput(e.target.value)}
              />
            </div>
          )}

          <button
            type="button"
            className="btn btn-pink"
            disabled={pairing}
            onClick={() => void handlePair()}
            style={{ width: "100%", padding: "13px 18px", fontSize: "0.95rem" }}
          >
            {pairing ? "Đang kết nối..." : "Kết nối & Bắt đầu học"}
          </button>

          <div className="onboard-hint" style={{ fontSize: "0.72rem", textAlign: "left", lineHeight: 1.45 }}>
            Mẹo cho iPhone / iPad: mở bằng Safari → bấm nút <strong>Chia sẻ (□↑)</strong> →{" "}
            <strong>Thêm vào MH chính</strong> để dùng như ứng dụng thật.
          </div>
        </div>
      </div>
    );
  }

  /* ===== PAIRED KID EXPERIENCE ===== */
  const eligibleRewards = (bootstrap?.rewards ?? []).filter(
    (r) => r.enabled && (!r.child_id || r.child_id === activeProfile?.id),
  );
  const myRedemptions: RewardRedemption[] = (bootstrap?.recent_redemptions ?? []).filter(
    (r) => r.child_id === activeProfile?.id,
  );
  const pendingCount = myRedemptions.filter((r) => r.status === "pending").length;
  const sortedRewards = [...eligibleRewards].sort((a, b) => a.star_cost - b.star_cost);
  const goal =
    activeProfile && sortedRewards.length > 0
      ? (sortedRewards.find((r) => r.star_cost > activeProfile.stars) ??
          sortedRewards[sortedRewards.length - 1])
      : null;
  const liveScore = quiz ? computeKidQuizStars(quiz.results, quiz.baseGoal) : null;
  const solvedCount = quiz ? quiz.primaryCorrect + quiz.makeupCorrect : 0;

  return (
    <div
      className="app-shell"
      style={{ background: "linear-gradient(160deg, #FFFDF7 0%, #F0F9FF 50%, #FFF5F8 100%)" }}
    >
      <header className="app-header">
        <div className="brand-mark">
          <span className="pink-dot" />
          <div className="brand-text">
            PIPO <span style={{ color: "var(--pipo-pink)" }}>Bé</span>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <span className={`box-pill ${online ? "" : "offline"}`}>
            <span className="box-dot" />
            {online ? "Online" : "Offline"}
          </span>
          {activeProfile ? (
            <button
              type="button"
              className="chip"
              style={{ padding: "3px 10px 3px 4px", gap: 6 }}
              onClick={() => {
                if (profiles.length <= 1) return;
                const idx = profiles.findIndex((p) => p.id === activeProfile.id);
                setActiveChildId(profiles[(idx + 1) % profiles.length].id);
              }}
            >
              <TokenAvatar
                emoji={activeProfile.avatar}
                avatarUrl={activeProfile.avatar_url}
                token={token}
                bg={activeProfile.bg_soft || "#FCE7F3"}
                size={24}
              />
              {activeProfile.name}
            </button>
          ) : null}
          <button
            type="button"
            className="btn-icon"
            aria-label="Ngắt kết nối thiết bị"
            onClick={() => setLogoutConfirmOpen(true)}
          >
            <LogOut size={14} />
          </button>
        </div>
      </header>

      <main className="app-main" style={{ paddingBottom: 88 }}>
        {!activeProfile ? (
          <div className="pipo-card" style={{ textAlign: "center", fontWeight: 700 }}>
            Đang tải hồ sơ bé...
          </div>
        ) : screen === "home" ? (
          <>
            {/* Hero Star Wallet */}
            <div
              style={{
                borderRadius: 24,
                padding: 18,
                background: "linear-gradient(135deg, #E41E66 0%, #F97316 100%)",
                color: "#FFFFFF",
                boxShadow: "0 16px 32px rgba(228, 30, 102, 0.24)",
              }}
            >
              <div className="row-between" style={{ alignItems: "flex-start" }}>
                <div>
                  <div style={{ fontSize: "0.75rem", fontWeight: 700, opacity: 0.92 }}>
                    Ví sao của {activeProfile.name} ({activeProfile.grade})
                  </div>
                  <div style={{ fontSize: "2.2rem", fontWeight: 900, lineHeight: 1.05, marginTop: 2 }}>
                    ⭐ {activeProfile.stars}
                  </div>
                </div>
                <span
                  style={{
                    background: "rgba(255,255,255,0.22)",
                    padding: "5px 10px",
                    borderRadius: 999,
                    fontSize: "0.74rem",
                    fontWeight: 800,
                  }}
                >
                  🔥 {activeProfile.streak} ngày
                </span>
              </div>
              {goal ? (
                <div
                  style={{
                    marginTop: 12,
                    background: "rgba(255,255,255,0.18)",
                    borderRadius: 14,
                    padding: "10px 12px",
                  }}
                >
                  <div className="row-between" style={{ fontSize: "0.72rem", fontWeight: 800, marginBottom: 6 }}>
                    <span>
                      Mục tiêu: {goal.icon} {goal.title}
                    </span>
                    <span>
                      {activeProfile.stars}/{goal.star_cost} ⭐
                    </span>
                  </div>
                  <div className="progress-track" style={{ height: 7, background: "rgba(255,255,255,0.3)" }}>
                    <div
                      className="progress-fill"
                      style={{
                        width: `${Math.min(100, Math.round((activeProfile.stars / Math.max(1, goal.star_cost)) * 100))}%`,
                        background: "#FEF08A",
                      }}
                    />
                  </div>
                </div>
              ) : null}
            </div>

            {/* Quiz Card */}
            <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ fontSize: "1rem", fontWeight: 900, color: "var(--text-strong)" }}>
                📝 Làm bài tập tích sao
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <span className="badge badge-green">Đúng +5 ⭐</span>
                <span className="badge" style={{ background: "#FFF1F2", color: "#BE123C" }}>
                  Sai −1 ⭐
                </span>
                <span className="badge badge-orange">Câu bù +2 ⭐</span>
              </div>
              <div className="scroll-x">
                <button
                  type="button"
                  className={`chip ${selectedSubjectId === "" ? "chip-active" : ""}`}
                  onClick={() => setSelectedSubjectId("")}
                >
                  Tất cả môn
                </button>
                {(bootstrap?.subjects ?? []).map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    className={`chip ${selectedSubjectId === s.id ? "chip-active" : ""}`}
                    onClick={() => setSelectedSubjectId(s.id)}
                  >
                    {s.icon} {s.name}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="btn btn-pink"
                disabled={loadingQuiz}
                onClick={() => void startQuizRound()}
                style={{ width: "100%", padding: "13px 16px", fontSize: "0.95rem" }}
              >
                {loadingQuiz ? "Đang tải câu hỏi..." : `▶ Bắt đầu làm ${activeProfile.questions_to_unlock} câu`}
              </button>
            </div>

            {/* Store Teaser */}
            <button
              type="button"
              className="pipo-card row-between"
              style={{ width: "100%", textAlign: "left", cursor: "pointer", border: "1px solid var(--border)" }}
              onClick={() => setScreen("store")}
            >
              <div className="row-left">
                <span style={{ fontSize: "1.8rem" }}>🎁</span>
                <div>
                  <div style={{ fontSize: "0.92rem", fontWeight: 900, color: "var(--text-strong)" }}>
                    Cửa hàng đổi quà ({eligibleRewards.length} món)
                  </div>
                  <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 600 }}>
                    Đổi quà ngoài đời hoặc +phút xem TV đồng bộ về nhà
                  </div>
                </div>
              </div>
              <span style={{ color: "var(--pipo-pink)", fontWeight: 900, fontSize: "1.2rem" }}>›</span>
            </button>

            {/* Badges & Achievements */}
            {activeProfile.badges && activeProfile.badges.length > 0 ? (
              <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div className="row-between">
                  <div style={{ fontSize: "0.9rem", fontWeight: 900, color: "var(--text-strong)" }}>
                    🏅 Huy hiệu của con
                  </div>
                  <span className="badge badge-green">
                    {activeProfile.badges_unlocked ??
                      activeProfile.badges.filter((b) => b.unlocked).length}
                    /{activeProfile.badges.length}
                  </span>
                </div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                    gap: 7,
                  }}
                >
                  {activeProfile.badges.map((b) => {
                    const pct = Math.min(100, Math.round((b.progress / Math.max(1, b.target)) * 100));
                    return (
                      <div
                        key={b.id}
                        style={{
                          borderRadius: 14,
                          padding: "8px 9px",
                          background: b.unlocked ? "#FEFCE8" : "#F8FAFC",
                          border: `1.5px solid ${b.unlocked ? "#FDE68A" : "var(--border)"}`,
                          opacity: b.unlocked ? 1 : 0.68,
                        }}
                      >
                        <div style={{ fontSize: "1.15rem" }}>{b.icon}</div>
                        <div style={{ fontSize: "0.74rem", fontWeight: 900, color: "var(--text-strong)", marginTop: 2 }}>
                          {b.title}
                        </div>
                        <div style={{ fontSize: "0.64rem", color: "var(--text-muted)" }}>
                          {b.description}
                        </div>
                        <div className="progress-track" style={{ height: 4, marginTop: 5 }}>
                          <div
                            className="progress-fill"
                            style={{
                              width: `${pct}%`,
                              background: b.unlocked ? "var(--pipo-green)" : "#94A3B8",
                            }}
                          />
                        </div>
                        <div style={{ fontSize: "0.63rem", fontWeight: 800, color: b.unlocked ? "#166534" : "var(--text-muted)", marginTop: 2 }}>
                          {b.unlocked ? "✓ Đã mở khóa" : `${b.progress}/${b.target}`}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </>
        ) : screen === "quiz" && quiz ? (
          <>
            <div className="row-between">
              <div style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <button
                  type="button"
                  className="btn-icon"
                  aria-label="Thoát bài tập"
                  onClick={() => setExitQuizConfirmOpen(true)}
                >
                  <X size={14} />
                </button>
                <span className="badge badge-blue">
                  Hoàn thành {solvedCount}/{quiz.required} câu
                </span>
              </div>
              <span className="badge" style={{ background: "#FEF3C7", color: "#92400E" }}>
                Lượt này: +{liveScore?.starsEarned ?? 0} ⭐
              </span>
            </div>
            <div className="progress-track" style={{ height: 8 }}>
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(100, Math.round((solvedCount / Math.max(1, quiz.required)) * 100))}%`,
                  background: "linear-gradient(90deg, #E41E66, #F97316, #48B158)",
                }}
              />
            </div>

            <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="row-between">
                <span className="badge badge-muted">{quiz.current.topic || quiz.current.grade_group}</span>
                <span className={`badge ${quiz.currentIsMakeup ? "badge-orange" : "badge-green"}`}>
                  {quiz.currentIsMakeup ? "🔄 Câu bù (+2 ⭐)" : "✨ Câu chính (+5 ⭐)"}
                </span>
              </div>
              <QuestionMedia imageUrl={quiz.current.image_url} token={token} />
              <div style={{ fontSize: "1.08rem", fontWeight: 900, color: "var(--text-strong)", lineHeight: 1.35 }}>
                {quiz.current.prompt}
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-xs btn-ghost"
                  onClick={() =>
                    quiz.current.tts_text
                      ? speakKidText(quiz.current.tts_text, "en-US", 1)
                      : speakKidText(quiz.current.prompt, "vi-VN", 1)
                  }
                >
                  <Volume2 size={13} /> {quiz.current.tts_text ? "Nghe phát âm" : "Đọc câu hỏi"}
                </button>
                {quiz.current.tts_text ? (
                  <button
                    type="button"
                    className="btn btn-xs btn-ghost"
                    onClick={() => speakKidText(quiz.current.tts_text!, "en-US", 0.65)}
                  >
                    🐢 Nghe chậm
                  </button>
                ) : null}
              </div>
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: quiz.current.options.length === 2 ? "repeat(2, minmax(0, 1fr))" : "1fr",
                gap: 9,
              }}
            >
              {quiz.current.options.map((opt, idx) => {
                const isRight = idx === quiz.current.answer_index;
                const isChosen = quiz.selectedIdx === idx;
                let bg = "#FFFFFF";
                let border = "var(--border)";
                if (quiz.selectedIdx !== null) {
                  if (isRight) {
                    bg = "#DCFCE7";
                    border = "var(--pipo-green)";
                  } else if (isChosen) {
                    bg = "#FEE2E2";
                    border = "var(--pipo-pink)";
                  }
                }
                return (
                  <button
                    key={`${quiz.current.id}-${idx}`}
                    type="button"
                    disabled={quiz.selectedIdx !== null}
                    onClick={() => handleChooseOption(idx)}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 11,
                      padding: "12px 13px",
                      borderRadius: 16,
                      background: bg,
                      border: `2px solid ${border}`,
                      textAlign: "left",
                      cursor: quiz.selectedIdx === null ? "pointer" : "default",
                      fontSize: "0.9rem",
                      fontWeight: 800,
                      color: "var(--text-strong)",
                    }}
                  >
                    <span
                      style={{
                        width: 28,
                        height: 28,
                        borderRadius: 9,
                        background:
                          quiz.selectedIdx !== null && isRight ? "var(--pipo-green)" : OPTION_COLORS[idx % 4],
                        color: "#FFFFFF",
                        display: "inline-flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontSize: "0.78rem",
                        fontWeight: 900,
                        flexShrink: 0,
                      }}
                    >
                      {OPTION_LETTERS[idx] ?? idx + 1}
                    </span>
                    <span style={{ minWidth: 0 }}>{opt}</span>
                  </button>
                );
              })}
            </div>

            {quiz.selectedIdx !== null ? (
              <>
                <div
                  className="pipo-card"
                  style={{
                    background: quiz.selectedIdx === quiz.current.answer_index ? "#DCFCE7" : "#FFF1F2",
                    color: quiz.selectedIdx === quiz.current.answer_index ? "#166534" : "#BE123C",
                    fontSize: "0.8rem",
                    fontWeight: 700,
                  }}
                >
                  {quiz.selectedIdx === quiz.current.answer_index
                    ? quiz.currentIsMakeup
                      ? "🔄 Đúng câu bù! +2 ⭐"
                      : "🎉 Chính xác! +5 ⭐"
                    : quiz.currentIsMakeup
                      ? "Vẫn chưa đúng (−1 ⭐) • Sẽ hỏi lại nhé!"
                      : "Chưa đúng rồi (−1 ⭐) • Đã chuyển thành câu bù (+2 ⭐)"}
                  {quiz.current.explain ? (
                    <div style={{ marginTop: 4, fontWeight: 600 }}>💡 {quiz.current.explain}</div>
                  ) : null}
                </div>
                <button
                  type="button"
                  className="btn btn-pink"
                  disabled={quiz.waitSec > 0 || submitting}
                  onClick={() => void handleNextQuestion()}
                  style={{ width: "100%", padding: "13px 16px" }}
                >
                  {quiz.waitSec > 0
                    ? `Đọc giải thích... (${quiz.waitSec}s)`
                    : solvedCount >= quiz.required
                      ? "🎉 Xem tổng kết sao!"
                      : "Câu tiếp theo →"}
                </button>
              </>
            ) : null}
          </>
        ) : screen === "summary" && summary ? (
          <div className="pipo-card" style={{ textAlign: "center", display: "flex", flexDirection: "column", gap: 12 }}>
            <div style={{ fontSize: "3rem" }}>{summary.wrongCount === 0 ? "🏆" : "🎉"}</div>
            <div style={{ fontSize: "1.25rem", fontWeight: 900, color: "var(--text-strong)" }}>
              {summary.wrongCount === 0 ? "Xuất sắc! Không sai câu nào!" : "Hoàn thành lượt học!"}
            </div>
            <div>
              <span
                style={{
                  display: "inline-block",
                  background: "#FEF3C7",
                  color: "#92400E",
                  padding: "8px 18px",
                  borderRadius: 999,
                  fontSize: "1.25rem",
                  fontWeight: 900,
                }}
              >
                +{summary.starsEarned} ⭐
              </span>
            </div>
            {summary.queuedOffline ? (
              <div className="badge badge-orange">
                Đang mất mạng — đã lưu tạm, sẽ tự cộng sao khi có mạng lại!
              </div>
            ) : null}
            {summary.newBadges && summary.newBadges.length > 0 ? (
              <div
                style={{
                  background: "#FEFCE8",
                  border: "1.5px solid #FDE68A",
                  borderRadius: 14,
                  padding: "10px 12px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 5,
                }}
              >
                <div style={{ fontSize: "0.78rem", fontWeight: 900, color: "#92400E" }}>
                  🎉 Mở khóa huy hiệu mới!
                </div>
                <div style={{ display: "flex", gap: 6, justifyContent: "center", flexWrap: "wrap" }}>
                  {summary.newBadges.map((b) => (
                    <span key={b.id} className="badge badge-orange">
                      {b.icon} {b.title}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}
            <div
              style={{
                background: "var(--background)",
                borderRadius: 14,
                padding: 12,
                fontSize: "0.8rem",
                fontWeight: 700,
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}
            >
              <div className="row-between">
                <span>✨ Câu đúng ngay ({summary.primaryCorrect} × +5)</span>
                <span style={{ color: "var(--pipo-green)" }}>+{summary.primaryCorrect * 5} ⭐</span>
              </div>
              <div className="row-between">
                <span>🔄 Câu bù đúng ({summary.makeupCorrect} × +2)</span>
                <span style={{ color: "var(--pipo-orange)" }}>+{summary.makeupCorrect * 2} ⭐</span>
              </div>
              <div className="row-between">
                <span>❌ Trả lời sai ({summary.wrongCount} × −1)</span>
                <span style={{ color: "#BE123C" }}>−{summary.wrongCount} ⭐</span>
              </div>
            </div>
            <button type="button" className="btn btn-pink" onClick={() => setScreen("store")}>
              🎁 Vào Cửa hàng đổi quà
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => void startQuizRound()}>
              📝 Làm thêm lượt mới
            </button>
          </div>
        ) : (
          /* STORE SCREEN */
          <>
            <div className="row-between">
              <div style={{ fontSize: "1.02rem", fontWeight: 900, color: "var(--text-strong)" }}>
                🎁 Cửa hàng đổi quà
              </div>
              <span className="badge" style={{ background: "#FEF3C7", color: "#92400E", fontSize: "0.82rem" }}>
                ⭐ {activeProfile.stars}
              </span>
            </div>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                gap: 6,
                padding: 4,
                background: "var(--readonly-bg)",
                borderRadius: 12,
              }}
            >
              <button
                type="button"
                className={`btn btn-sm ${storeTab === "catalog" ? "btn-pink" : "btn-ghost"}`}
                style={{ border: "none" }}
                onClick={() => setStoreTab("catalog")}
              >
                🛍️ Đổi quà ({eligibleRewards.length})
              </button>
              <button
                type="button"
                className={`btn btn-sm ${storeTab === "my_gifts" ? "btn-pink" : "btn-ghost"}`}
                style={{ border: "none" }}
                onClick={() => setStoreTab("my_gifts")}
              >
                🎟️ Quà của con {pendingCount > 0 ? `(${pendingCount})` : ""}
              </button>
            </div>

            {storeTab === "catalog" ? (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 10 }}>
                {eligibleRewards.map((item) => {
                  const can = activeProfile.stars >= item.star_cost;
                  const isDigital = item.reward_type === "tv_minutes";
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className="pipo-card"
                      style={{
                        textAlign: "left",
                        padding: 12,
                        display: "flex",
                        flexDirection: "column",
                        justifyContent: "space-between",
                        gap: 8,
                        border: "1px solid var(--border)",
                        cursor: "pointer",
                      }}
                      onClick={() => (can ? setConfirmGift(item) : void startQuizRound())}
                    >
                      <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                        <div className="row-between">
                          <span style={{ fontSize: "1.6rem" }}>{item.icon}</span>
                          <span className={`badge ${isDigital ? "badge-green" : "badge-blue"}`}>
                            {isDigital ? "Cộng ngay" : "Bố Mẹ trao"}
                          </span>
                        </div>
                        <div style={{ fontSize: "0.84rem", fontWeight: 900, color: "var(--text-strong)" }}>
                          {item.title}
                        </div>
                      </div>
                      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                        <div style={{ fontSize: "0.8rem", fontWeight: 900, color: "#B45309" }}>
                          {can ? `⭐ ${item.star_cost} sao` : `⭐ ${activeProfile.stars}/${item.star_cost}`}
                        </div>
                        <span
                          className={`btn btn-xs ${can ? "btn-pink" : "btn-ghost"}`}
                          style={{ width: "100%", justifyContent: "center" }}
                        >
                          {can ? "Đổi ngay" : "Học kiếm thêm"}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : myRedemptions.length === 0 ? (
              <div className="pipo-card" style={{ textAlign: "center", color: "var(--text-muted)", fontSize: "0.82rem" }}>
                Chưa đổi món quà nào.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {myRedemptions.map((r) => (
                  <div key={r.id} className="pipo-card row-between" style={{ padding: 12 }}>
                    <div className="row-left">
                      <span style={{ fontSize: "1.4rem" }}>{r.reward_icon}</span>
                      <div>
                        <div style={{ fontSize: "0.82rem", fontWeight: 900, color: "var(--text-strong)" }}>
                          {r.reward_title}
                        </div>
                        <div style={{ fontSize: "0.68rem", color: "var(--text-muted)" }}>{r.star_cost} ⭐</div>
                      </div>
                    </div>
                    <span
                      className={`badge ${
                        r.status === "fulfilled"
                          ? "badge-green"
                          : r.status === "rejected"
                            ? ""
                            : "badge-orange"
                      }`}
                    >
                      {r.status === "fulfilled"
                        ? "✅ Đã nhận"
                        : r.status === "rejected"
                          ? "↩ Hoàn sao"
                          : "⏳ Chờ trao"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Điều hướng bé">
        <button
          type="button"
          className={`nav-item ${screen === "home" ? "active" : ""}`}
          onClick={() => setScreen("home")}
        >
          <Home size={20} />
          <span>Trang chủ</span>
        </button>
        <button
          type="button"
          className={`nav-item ${screen === "quiz" || screen === "summary" ? "active" : ""}`}
          onClick={() => (quiz ? setScreen("quiz") : void startQuizRound())}
        >
          <PencilLine size={20} />
          <span>Học ngay</span>
        </button>
        <button
          type="button"
          className={`nav-item ${screen === "store" ? "active" : ""}`}
          onClick={() => setScreen("store")}
        >
          <Gift size={20} />
          <span>Đổi quà</span>
          {pendingCount > 0 ? <span className="nav-dot">{pendingCount}</span> : null}
        </button>
      </nav>

      {/* Confirm Redeem Modal */}
      <Modal
        open={Boolean(confirmGift)}
        title={`Đổi “${confirmGift?.title ?? ""}”?`}
        onClose={() => setConfirmGift(null)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConfirmGift(null)}>
              <X size={13} /> Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={redeeming}
              onClick={() => void handleConfirmRedeem()}
            >
              {redeeming ? "Đang đổi..." : "✓ Đổi ngay"}
            </button>
          </>
        }
      >
        {confirmGift && activeProfile ? (
          <div style={{ textAlign: "center", display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ fontSize: "2.6rem" }}>{confirmGift.icon}</div>
            <div style={{ fontSize: "0.95rem", fontWeight: 900, color: "var(--pipo-green)" }}>
              ⭐ {activeProfile.stars} − {confirmGift.star_cost} → còn{" "}
              {Math.max(0, activeProfile.stars - confirmGift.star_cost)} ⭐
            </div>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              {confirmGift.reward_type === "tv_minutes"
                ? `Cộng tự động +${confirmGift.minutes_value} phút vào giờ xem TV hôm nay.`
                : "Gửi thông báo để Bố Mẹ xác nhận và trao quà ngoài đời."}
            </div>
          </div>
        ) : null}
      </Modal>

      <ConfirmModal
        open={logoutConfirmOpen}
        title="Ngắt kết nối thiết bị?"
        message="Bạn cần nhập lại mã 6 số hoặc token để kết nối lại sau khi ngắt."
        confirmLabel="Ngắt kết nối"
        onConfirm={handleUnpair}
        onCancel={() => setLogoutConfirmOpen(false)}
      />

      <ConfirmModal
        open={exitQuizConfirmOpen}
        title="Thoát bài tập đang làm?"
        message="Thoát bây giờ sẽ không được cộng sao lượt bài tập này. Con chắc chắn muốn thoát không?"
        confirmLabel="Thoát bài tập"
        onConfirm={() => {
          setExitQuizConfirmOpen(false);
          setQuiz(null);
          setScreen("home");
        }}
        onCancel={() => setExitQuizConfirmOpen(false)}
      />
    </div>
  );
}
