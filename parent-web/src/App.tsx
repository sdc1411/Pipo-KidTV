import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, MessageSquare, Settings, Tv, Users } from "lucide-react";
import { AlertProvider, useAlert } from "./contexts/AlertContext";
import { ApiError, api, setUnauthorizedHandler } from "./lib/api";
import { connectParentWs } from "./lib/ws";
import type {
  AiConnection,
  AiProvider,
  AiProviderCatalogItem,
  AnalyticsSummary,
  ChildProfile,
  ExamPackSummary,
  LiveState,
  ManagedDevice,
  MessageTemplate,
  OvertimeRequest,
  RewardsOverview,
  Subject,
  SystemSettings,
  TabKey,
  TvMessage,
} from "./types";
import { LoginScreen } from "./components/LoginScreen";
import { LiveTab } from "./components/LiveTab";
import { MessagesTab } from "./components/MessagesTab";
import { ProfilesTab } from "./components/ProfilesTab";
import { BankTab } from "./components/BankTab";
import { SystemTab } from "./components/SystemTab";

const EMPTY_LIVE: LiveState = {
  online: false,
  mode: "lock",
  active_child_id: null,
  active_child_name: null,
  active_app_package: null,
  active_app_label: "Chưa mở ứng dụng",
  session_remaining_sec: 0,
  adult_mode: false,
  adult_expires_at: null,
  apk_version: null,
  last_heartbeat_at: null,
};

function AppContent() {
  const { showAlert } = useAlert();
  const [authChecked, setAuthChecked] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [activeTab, setActiveTab] = useState<TabKey>("live");

  const [live, setLive] = useState<LiveState>(EMPTY_LIVE);
  const [devices, setDevices] = useState<ManagedDevice[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [profiles, setProfiles] = useState<ChildProfile[]>([]);
  const [pendingRequests, setPendingRequests] = useState<OvertimeRequest[]>([]);
  const [rewardsOverview, setRewardsOverview] = useState<RewardsOverview | null>(null);
  const [messages, setMessages] = useState<TvMessage[]>([]);
  const [templates, setTemplates] = useState<MessageTemplate[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  // Bumped on every refresh so BankTab reloads the page of questions it is showing.
  const [refreshKey, setRefreshKey] = useState(0);
  const [examPacks, setExamPacks] = useState<ExamPackSummary[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [analyticsDays, setAnalyticsDays] = useState(7);
  const [analyticsChildId, setAnalyticsChildId] = useState("");
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [aiConnections, setAiConnections] = useState<AiConnection[]>([]);
  const [aiCatalog, setAiCatalog] = useState<Record<AiProvider, AiProviderCatalogItem>>(
    {} as Record<AiProvider, AiProviderCatalogItem>,
  );

  const authenticatedRef = useRef(false);
  const analyticsDaysRef = useRef(analyticsDays);
  const analyticsChildRef = useRef(analyticsChildId);
  useEffect(() => {
    authenticatedRef.current = authenticated;
  }, [authenticated]);
  useEffect(() => {
    analyticsDaysRef.current = analyticsDays;
    analyticsChildRef.current = analyticsChildId;
  }, [analyticsDays, analyticsChildId]);

  const handleSessionEnded = useCallback(() => {
    // Several requests fail together when a session ends: react to the first one only.
    if (!authenticatedRef.current) return;
    authenticatedRef.current = false;
    setAuthenticated(false);
    showAlert("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", { type: "warning" });
  }, [showAlert]);

  useEffect(() => {
    setUnauthorizedHandler(handleSessionEnded);
    return () => setUnauthorizedHandler(null);
  }, [handleSessionEnded]);

  const loadAll = useCallback(async () => {
    setRefreshKey((k) => k + 1);
    try {
      const [lv, dv, pr, ot, rw, ms, tp, sb, ep, an, st, aiRes] = await Promise.all([
        api.getLive(),
        api.listDevices().catch(() => ({ devices: [] as ManagedDevice[] })),
        api.listProfiles(),
        api.listOvertime("pending"),
        api.getRewardsOverview().catch(() => null),
        api.listMessages(),
        api.listTemplates(),
        api.listSubjects(),
        api.listExamPacks(),
        api.getAnalytics(analyticsDaysRef.current, analyticsChildRef.current || undefined),
        api.getSystemSettings(),
        api.listAiConnections(),
      ]);
      setLive(lv);
      const nextDevices =
        Array.isArray(dv.devices) && dv.devices.length > 0
          ? dv.devices
          : Array.isArray(lv.devices)
            ? lv.devices
            : [];
      setDevices(nextDevices);
      setSelectedDeviceId((prev) =>
        nextDevices.some((d) => d.id === prev) ? prev : (nextDevices[0]?.id ?? ""),
      );
      setProfiles(pr.profiles);
      setPendingRequests(ot.requests);
      if (rw) setRewardsOverview(rw);
      setMessages(ms.messages);
      setTemplates(tp.templates);
      setSubjects(sb.subjects);
      setExamPacks(ep.exam_packs);
      setAnalytics(an);
      setSettings(st);
      setAiConnections(aiRes.connections);
      setAiCatalog(aiRes.catalog);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return; // handleSessionEnded already told the user
      showAlert(err instanceof Error ? err.message : "Không tải được dữ liệu", { type: "error" });
    }
  }, [showAlert]);

  const reloadMessages = useCallback(async () => {
    try {
      const ms = await api.listMessages();
      setMessages(ms.messages);
    } catch {
      // ignore transient WS reload failures
    }
  }, []);

  const reloadOvertimeAndProfiles = useCallback(async () => {
    try {
      const [ot, pr] = await Promise.all([api.listOvertime("pending"), api.listProfiles()]);
      setPendingRequests(ot.requests);
      setProfiles(pr.profiles);
    } catch {
      // ignore transient WS reload failures
    }
  }, []);

  const reloadProfilesAndAnalytics = useCallback(async () => {
    try {
      const [pr, an, rw] = await Promise.all([
        api.listProfiles(),
        api.getAnalytics(analyticsDaysRef.current, analyticsChildRef.current || undefined),
        api.getRewardsOverview().catch(() => null),
      ]);
      setProfiles(pr.profiles);
      setAnalytics(an);
      if (rw) setRewardsOverview(rw);
    } catch {
      // ignore transient WS reload failures
    }
  }, []);

  const reloadRewards = useCallback(async () => {
    try {
      const [rw, pr] = await Promise.all([
        api.getRewardsOverview().catch(() => null),
        api.listProfiles(),
      ]);
      if (rw) setRewardsOverview(rw);
      setProfiles(pr.profiles);
    } catch {
      // ignore transient WS reload failures
    }
  }, []);

  const reloadSubjectsAndBank = useCallback(async () => {
    setRefreshKey((k) => k + 1);
    try {
      const [sb, ep] = await Promise.all([api.listSubjects(), api.listExamPacks()]);
      setSubjects(sb.subjects);
      setExamPacks(ep.exam_packs);
    } catch {
      // ignore transient WS reload failures
    }
  }, []);

  const reloadSystem = useCallback(async () => {
    try {
      const [st, aiRes] = await Promise.all([api.getSystemSettings(), api.listAiConnections()]);
      setSettings(st);
      setAiConnections(aiRes.connections);
      setAiCatalog(aiRes.catalog);
    } catch {
      // ignore transient WS reload failures
    }
  }, []);

  const handleAnalyticsFilterChange = useCallback(
    async (nextDays: number, nextChildId: string) => {
      setAnalyticsDays(nextDays);
      setAnalyticsChildId(nextChildId);
      try {
        const an = await api.getAnalytics(nextDays, nextChildId || undefined);
        setAnalytics(an);
      } catch (err) {
        showAlert(err instanceof Error ? err.message : "Không tải được báo cáo", { type: "error" });
      }
    },
    [showAlert],
  );

  useEffect(() => {
    void api
      .authStatus()
      .then((res) => {
        setAuthenticated(res.authenticated);
      })
      .catch(() => {
        setAuthenticated(false);
      })
      .finally(() => {
        setAuthChecked(true);
      });
  }, []);

  useEffect(() => {
    if (!authenticated) return;
    void loadAll();
    const cleanup = connectParentWs(
      (ev) => {
        if (ev.event === "live_update") {
          const payload = ev.payload as Partial<LiveState>;
          setLive((prev) => ({ ...prev, ...payload }));
          if (Array.isArray(payload.devices)) {
            const wsDevices = payload.devices as Array<Partial<ManagedDevice> & { device_id?: string; id?: string }>;
            setDevices((prev) => {
              if (prev.length === 0) return prev;
              return prev.map((d) => {
                const match = wsDevices.find((w) => (w.id ?? w.device_id) === d.id);
                return match ? { ...d, ...match, id: d.id } : d;
              });
            });
          }
        } else if (ev.event === "overtime_created") {
          const name = String(ev.payload.child_name ?? "Bé");
          const mins = String(ev.payload.requested_minutes ?? "");
          showAlert(`${name} vừa xin thêm +${mins} phút!`, { type: "warning", durationMs: 5000 });
          void reloadOvertimeAndProfiles();
        } else if (ev.event === "overtime_decided") {
          void reloadOvertimeAndProfiles();
        } else if (ev.event === "message_acked") {
          showAlert(`${String(ev.payload.acked_by ?? "Bé")} đã bấm OK xác nhận đọc tin!`, {
            type: "success",
          });
          void reloadMessages();
        } else if (ev.event === "tv_message") {
          void reloadMessages();
        } else if (ev.event === "reward_redeemed") {
          const childName = String(ev.payload.child_name ?? "Bé");
          const title = String(ev.payload.reward_title ?? "quà");
          const rtype = String(ev.payload.reward_type ?? "physical");
          showAlert(
            rtype === "tv_minutes"
              ? `${childName} vừa đổi sao lấy ${title}!`
              : `${childName} vừa xin đổi quà: ${title}!`,
            { type: "warning", durationMs: 5000 },
          );
          void reloadRewards();
        } else if (ev.event === "reward_decided") {
          void reloadRewards();
        } else if (ev.event === "tv_unlocked") {
          void reloadProfilesAndAnalytics();
        } else if (ev.event === "config_updated") {
          const scope = String(ev.payload.scope ?? "");
          if (scope === "profiles" || scope === "apps" || scope === "usage") {
            void reloadProfilesAndAnalytics();
          } else if (scope === "rewards") {
            void reloadRewards();
          } else if (scope === "subjects") {
            void reloadSubjectsAndBank();
          } else if (scope === "system") {
            void reloadSystem();
          } else {
            void loadAll();
          }
        }
      },
      () => {
        void loadAll();
      },
      () => {
        void api
          .authStatus()
          .then((res) => {
            if (!res.authenticated) handleSessionEnded();
          })
          .catch(() => {
            // Server unreachable: keep retrying, this is not a logout.
          });
      },
    );
    return cleanup;
  }, [
    authenticated,
    loadAll,
    reloadMessages,
    reloadOvertimeAndProfiles,
    reloadProfilesAndAnalytics,
    reloadRewards,
    reloadSubjectsAndBank,
    reloadSystem,
    showAlert,
    handleSessionEnded,
  ]);

  if (!authChecked) {
    return (
      <div className="login-wrap">
        <div className="pipo-card" style={{ padding: 28, textAlign: "center", fontWeight: 700 }}>
          Đang khởi động PIPO KidTV...
        </div>
      </div>
    );
  }

  if (!authenticated) {
    return <LoginScreen onLoggedIn={() => setAuthenticated(true)} />;
  }

  const pendingRewardCount = (rewardsOverview?.redemptions ?? []).filter(
    (r) => r.status === "pending",
  ).length;
  const navItems: Array<{ key: TabKey; label: string; icon: typeof Tv; badge?: number }> = [
    { key: "live", label: "Live", icon: Tv, badge: pendingRequests.length + pendingRewardCount },
    { key: "msg", label: "Nhắn TV", icon: MessageSquare },
    { key: "profile", label: "Hồ sơ", icon: Users },
    { key: "bank", label: "Bài tập", icon: BookOpen },
    { key: "sys", label: "Hệ thống", icon: Settings },
  ];

  const subtitleMap: Record<TabKey, string> = {
    live: "Theo dõi trực tiếp",
    msg: "Gửi thông báo lên TV",
    profile: "Quy tắc từng bé",
    bank: "Kho đề & môn học",
    sys: "Báo cáo & tích hợp",
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-mark">
          <span className="pink-dot" aria-hidden="true" />
          <div>
            <div className="brand-text">
              PIPO <span style={{ color: "var(--pipo-pink)" }}>KidTV</span>
            </div>
            <div className="brand-sub">{subtitleMap[activeTab]}</div>
          </div>
        </div>
        <span
          className={`box-pill ${
            (devices.length > 0 ? devices.some((d) => d.online) : live.online) ? "" : "offline"
          }`}
        >
          <span className="box-dot" aria-hidden="true" />
          {devices.length > 1
            ? `${devices.filter((d) => d.online).length}/${devices.length} thiết bị`
            : live.online
              ? (devices[0]?.name || "Box 650")
              : "Chờ TV"}
        </span>
      </header>

      <main className="app-main">
        {activeTab === "live" ? (
          <LiveTab
            live={live}
            devices={devices}
            selectedDeviceId={selectedDeviceId}
            onSelectDevice={setSelectedDeviceId}
            profiles={profiles}
            pendingRequests={pendingRequests}
            rewardsOverview={rewardsOverview}
            onRefresh={() => void loadAll()}
            onOpenProfiles={() => setActiveTab("profile")}
          />
        ) : null}
        {activeTab === "msg" ? (
          <MessagesTab
            messages={messages}
            templates={templates}
            devices={devices}
            onRefresh={() => void loadAll()}
          />
        ) : null}
        {activeTab === "profile" ? (
          <ProfilesTab
            profiles={profiles}
            subjects={subjects}
            examPacks={examPacks}
            onRefresh={() => void loadAll()}
          />
        ) : null}
        {activeTab === "bank" ? (
          <BankTab
            subjects={subjects}
            refreshKey={refreshKey}
            profiles={profiles}
            examPacks={examPacks}
            aiConnections={aiConnections}
            aiConfigured={Boolean(settings?.ai_api_key_set) || aiConnections.some((c) => c.enabled)}
            onRefresh={() => void loadAll()}
          />
        ) : null}
        {activeTab === "sys" ? (
          <SystemTab
            live={live}
            devices={devices}
            analytics={analytics}
            analyticsDays={analyticsDays}
            analyticsChildId={analyticsChildId}
            onAnalyticsFilterChange={(days, childId) => void handleAnalyticsFilterChange(days, childId)}
            settings={settings}
            aiConnections={aiConnections}
            aiCatalog={aiCatalog}
            onRefresh={() => void loadAll()}
            onLoggedOut={() => setAuthenticated(false)}
          />
        ) : null}
      </main>

      <nav className="bottom-nav" aria-label="Điều hướng chính">
        {navItems.map(({ key, label, icon: Icon, badge }) => (
          <button
            key={key}
            type="button"
            className={`nav-item ${activeTab === key ? "active" : ""}`}
            onClick={() => setActiveTab(key)}
          >
            <Icon size={20} />
            <span>{label}</span>
            {badge && badge > 0 ? <span className="nav-dot">{badge}</span> : null}
          </button>
        ))}
      </nav>
    </div>
  );
}

export default function App() {
  return (
    <AlertProvider>
      <AppContent />
    </AlertProvider>
  );
}
