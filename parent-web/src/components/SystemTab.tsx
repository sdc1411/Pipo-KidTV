import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { useAlert } from "../contexts/AlertContext";
import { useAuth } from "../contexts/AuthContext";
import { api } from "../lib/api";
import type {
  AiConnection,
  AiProvider,
  AiProviderCatalogItem,
  AnalyticsSummary,
  AuthMeResponse,
  FamilyAiUsage,
  FamilyMember,
  FamilySummary,
  LiveState,
  ManagedDevice,
  SystemSettings,
} from "../types";
import { AiConnectionsCard } from "./system/AiConnectionsCard";
import { AnalyticsCard } from "./system/AnalyticsCard";
import { AuditCard } from "./system/AuditCard";
import { BackupRestoreCard } from "./system/BackupRestoreCard";
import { ChannelsCard } from "./system/ChannelsCard";
import { DevicesSecurityCard } from "./system/DevicesSecurityCard";
import { MembersCard } from "./system/MembersCard";
import { OnboardingCard } from "./system/OnboardingCard";
import { QuotaCard } from "./system/QuotaCard";
import { TvAudioCard } from "./system/TvAudioCard";

interface SystemTabProps {
  live?: LiveState;
  devices?: ManagedDevice[];
  analytics: AnalyticsSummary | null;
  analyticsDays?: number;
  analyticsChildId?: string;
  onAnalyticsFilterChange?: (days: number, childId: string) => void;
  settings: SystemSettings | null;
  aiConnections: AiConnection[];
  aiCatalog: Record<AiProvider, AiProviderCatalogItem>;
  me?: AuthMeResponse | null;
  familySummary?: FamilySummary | null;
  familyMembers?: FamilyMember[];
  aiUsage?: FamilyAiUsage | null;
  auditRefreshKey?: number;
  onProfileUpdated?: () => void;
  onRefresh: () => void;
  onLoggedOut: () => void;
}

export function SystemTab({
  live,
  devices = [],
  analytics,
  analyticsDays = 7,
  analyticsChildId = "",
  onAnalyticsFilterChange,
  settings,
  aiConnections,
  aiCatalog,
  me = null,
  familySummary = null,
  familyMembers = [],
  aiUsage = null,
  auditRefreshKey = 0,
  onProfileUpdated,
  onRefresh,
  onLoggedOut,
}: SystemTabProps) {
  const { showAlert } = useAlert();
  const { authMethods } = useAuth();
  const [draft, setDraft] = useState<SystemSettings | null>(settings);
  const [isDirty, setIsDirty] = useState(false);
  const [newPin, setNewPin] = useState("");
  const [tgTokenInput, setTgTokenInput] = useState("");
  const [zaloTokenInput, setZaloTokenInput] = useState("");
  const [saving, setSaving] = useState(false);

  const isSuperAdmin = me ? me.permissions.manage_platform : true;
  const canManageSettings = me ? me.permissions.manage_family_settings : true;
  const canManageMembers = me ? me.permissions.manage_members : true;
  const isFamilyActive = me
    ? me.family.status === "active" || me.permissions.manage_platform
    : true;
  const maxDevices = familySummary?.limits.max_devices ?? me?.family.limits.max_devices ?? 99;

  useEffect(() => {
    if (!isDirty || draft === null) {
      setDraft(settings);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings]);

  const patchDraft = (partial: Partial<SystemSettings>) => {
    if (!canManageSettings || !isFamilyActive) return;
    setIsDirty(true);
    setDraft((prev) => (prev ? { ...prev, ...partial } : prev));
  };

  if (!draft) {
    return <div className="pipo-card">Đang tải cấu hình hệ thống...</div>;
  }

  const hasUnsaved =
    canManageSettings &&
    isFamilyActive &&
    (isDirty || Boolean(newPin.trim() || tgTokenInput.trim() || zaloTokenInput.trim()));

  const saveSettings = async () => {
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        warn1_min: draft.warn1_min,
        warn2_min: draft.warn2_min,
        show_mini_timer: draft.show_mini_timer,
        tts_warning: draft.tts_warning,
        sfx_enabled: draft.sfx_enabled,
        tts_read_questions: draft.tts_read_questions,
        tts_read_explain: draft.tts_read_explain ?? true,
        daily_report_enabled: draft.daily_report_enabled ?? false,
        daily_report_time: draft.daily_report_time ?? "21:00",
        standby_sec: draft.standby_sec,
        hdmi_cec_enabled: draft.hdmi_cec_enabled,
        adult_auto_lock: draft.adult_auto_lock,
        telegram_enabled: draft.telegram_enabled,
        telegram_chat_ids: draft.telegram_chat_ids,
        zalo_enabled: draft.zalo_enabled,
        zalo_chat_ids: draft.zalo_chat_ids,
        web_push_enabled: draft.web_push_enabled,
      };
      if (isSuperAdmin) payload.tv_device_ip = draft.tv_device_ip;
      if (newPin.trim()) payload.new_parent_pin = newPin.trim();
      if (tgTokenInput.trim()) payload.telegram_token = tgTokenInput.trim();
      if (zaloTokenInput.trim()) payload.zalo_token = zaloTokenInput.trim();

      const saved = await api.patchSystemSettings(payload);
      setDraft(saved);
      setIsDirty(false);
      setNewPin("");
      setTgTokenInput("");
      setZaloTokenInput("");
      showAlert("Đã lưu cấu hình hệ thống!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi lưu cài đặt", { type: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      {familySummary ? <OnboardingCard summary={familySummary} settings={settings} /> : null}

      {familySummary ? <QuotaCard summary={familySummary} /> : null}

      {familySummary ? (
        <MembersCard
          members={familyMembers}
          currentUserId={me?.user.id ?? ""}
          canManage={canManageMembers && isFamilyActive}
          passwordLoginEnabled={authMethods.password_enabled}
          onRefresh={onRefresh}
        />
      ) : null}

      {familySummary ? <AuditCard refreshKey={auditRefreshKey} /> : null}

      <AnalyticsCard
        analytics={analytics}
        analyticsDays={analyticsDays}
        analyticsChildId={analyticsChildId}
        onAnalyticsFilterChange={onAnalyticsFilterChange}
      />

      <TvAudioCard draft={draft} patchDraft={patchDraft} />

      <ChannelsCard
        draft={draft}
        settings={settings}
        tgTokenInput={tgTokenInput}
        zaloTokenInput={zaloTokenInput}
        setTgTokenInput={setTgTokenInput}
        setZaloTokenInput={setZaloTokenInput}
        patchDraft={patchDraft}
        onSettingsSaved={setDraft}
        onClearDirty={() => setIsDirty(false)}
        onRefresh={onRefresh}
        canManage={canManageSettings && isFamilyActive}
      />

      <AiConnectionsCard
        aiConnections={aiConnections}
        aiCatalog={aiCatalog}
        aiUsage={aiUsage}
        canManage={canManageSettings && isFamilyActive}
        isSuperAdmin={isSuperAdmin}
        onRefresh={onRefresh}
      />

      <DevicesSecurityCard
        draft={draft}
        live={live}
        devices={devices}
        newPin={newPin}
        setNewPin={setNewPin}
        patchDraft={patchDraft}
        onRefresh={onRefresh}
        onLoggedOut={onLoggedOut}
        canManageSettings={canManageSettings}
        isSuperAdmin={isSuperAdmin}
        maxDevices={maxDevices}
        isFamilyActive={isFamilyActive}
        currentUser={me?.user ?? null}
        passwordLoginEnabled={authMethods.password_enabled}
        onProfileUpdated={onProfileUpdated}
      />

      {isSuperAdmin ? <BackupRestoreCard onRefresh={onRefresh} /> : null}

      {/* Sticky Floating Save Bar */}
      <div className={`save-bar ${hasUnsaved ? "show" : ""}`}>
        <span className="save-bar-text">
          <span className="unsaved-dot" />
          Có thay đổi chưa lưu
        </span>
        <button
          type="button"
          className="btn btn-sm btn-pink"
          disabled={saving}
          onClick={() => void saveSettings()}
        >
          <Save size={14} />
          {saving ? "Đang lưu..." : "Lưu ngay"}
        </button>
      </div>
    </>
  );
}
