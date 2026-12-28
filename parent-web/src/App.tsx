import { useCallback, useEffect, useState } from "react";
import { BookOpen, MessageSquare, Settings, Tv, Users } from "lucide-react";
import { AlertProvider, useAlert } from "./contexts/AlertContext";
import { api } from "./lib/api";
import { connectParentWs } from "./lib/ws";
import type {
  AiConnection,
  AiProvider,
  AiProviderCatalogItem,
  AnalyticsSummary,
  ChildProfile,
  ExamPackSummary,
  LiveState,
  MessageTemplate,
  OvertimeRequest,
  Question,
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
  const [profiles, setProfiles] = useState<ChildProfile[]>([]);
  const [pendingRequests, setPendingRequests] = useState<OvertimeRequest[]>([]);
  const [messages, setMessages] = useState<TvMessage[]>([]);
  const [templates, setTemplates] = useState<MessageTemplate[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [examPacks, setExamPacks] = useState<ExamPackSummary[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [aiConnections, setAiConnections] = useState<AiConnection[]>([]);
  const [aiCatalog, setAiCatalog] = useState<Record<AiProvider, AiProviderCatalogItem>>(
    {} as Record<AiProvider, AiProviderCatalogItem>,
  );

  const loadAll = useCallback(async () => {
    try {
      const [lv, pr, ot, ms, tp, sb, qs, ep, an, st, aiRes] = await Promise.all([
        api.getLive(),
        api.listProfiles(),
        api.listOvertime("pending"),
        api.listMessages(),
        api.listTemplates(),
        api.listSubjects(),
        api.listQuestions(),
        api.listExamPacks(),
        api.getAnalytics(7),
        api.getSystemSettings(),
        api.listAiConnections(),
      ]);
      setLive(lv);
      setProfiles(pr.profiles);
      setPendingRequests(ot.requests);
      setMessages(ms.messages);
      setTemplates(tp.templates);
      setSubjects(sb.subjects);
      setQuestions(qs.questions);
      setExamPacks(ep.exam_packs);
      setAnalytics(an);
      setSettings(st);
      setAiConnections(aiRes.connections);
      setAiCatalog(aiRes.catalog);
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tải được dữ liệu", { type: "error" });
    }
  }, [showAlert]);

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
          setLive((prev) => ({ ...prev, ...(ev.payload as Partial<LiveState>) }));
        } else if (ev.event === "overtime_created") {
          const name = String(ev.payload.child_name ?? "Bé");
          const mins = String(ev.payload.requested_minutes ?? "");
          showAlert(`${name} vừa xin thêm +${mins} phút!`, { type: "warning", durationMs: 5000 });
          void loadAll();
        } else if (ev.event === "message_acked") {
          showAlert(`${String(ev.payload.acked_by ?? "Bé")} đã bấm OK xác nhận đọc tin!`, {
            type: "success",
          });
          void loadAll();
        } else if (
          ev.event === "overtime_decided" ||
          ev.event === "tv_unlocked" ||
          ev.event === "config_updated" ||
          ev.event === "tv_message"
        ) {
          void loadAll();
        }
      },
      () => {
        void loadAll();
      },
    );
    return cleanup;
  }, [authenticated, loadAll, showAlert]);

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

  const navItems: Array<{ key: TabKey; label: string; icon: typeof Tv; badge?: number }> = [
    { key: "live", label: "Live", icon: Tv, badge: pendingRequests.length },
    { key: "msg", label: "Nhắn TV", icon: MessageSquare },
    { key: "profile", label: "Hồ sơ", icon: Users },
    { key: "bank", label: "Bài tập", icon: BookOpen },
    { key: "sys", label: "Hệ thống", icon: Settings },
  ];

  const subtitleMap: Record<TabKey, string> = {
    live: "Theo dõi trực tiếp & duyệt giờ",
    msg: "Gửi thông báo lên FPT Play 650",
    profile: "Cấu hình quy tắc từng bé",
    bank: "Môn học mở rộng & kho đề",
    sys: "Báo cáo, bảo mật & tích hợp",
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
        <span className={`badge ${live.online ? "badge-green" : "badge-muted"}`}>
          ● {live.online ? "Box 650 Online" : "Chờ TV"}
        </span>
      </header>

      <main className="app-main">
        {activeTab === "live" ? (
          <LiveTab
            live={live}
            profiles={profiles}
            pendingRequests={pendingRequests}
            onRefresh={() => void loadAll()}
          />
        ) : null}
        {activeTab === "msg" ? (
          <MessagesTab
            messages={messages}
            templates={templates}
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
            questions={questions}
            profiles={profiles}
            examPacks={examPacks}
            aiConnections={aiConnections}
            aiConfigured={Boolean(settings?.ai_api_key_set) || aiConnections.some((c) => c.enabled)}
            onRefresh={() => void loadAll()}
          />
        ) : null}
        {activeTab === "sys" ? (
          <SystemTab
            analytics={analytics}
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
