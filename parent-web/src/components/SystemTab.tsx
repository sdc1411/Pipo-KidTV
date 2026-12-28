import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Copy, Edit3, KeyRound, LogOut, Plus, RefreshCw, Save, Send, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type {
  AiConnection,
  AiProvider,
  AiProviderCatalogItem,
  AnalyticsSummary,
  SystemSettings,
  ThinkingLevel,
} from "../types";
import { ConfirmModal, Modal } from "./Modal";

const THINKING_LABEL: Record<string, string> = {
  "": "Mặc định",
  low: "Thấp (low)",
  medium: "Trung bình (medium)",
  high: "Cao (high)",
  xhigh: "Rất cao (xhigh)",
  max: "Tối đa (max)",
};

const PROVIDER_SHORT: Record<AiProvider, string> = {
  gemini: "Gemini",
  openai: "OpenAI",
  claude: "Claude",
};

const FALLBACK_CATALOG: Record<AiProvider, AiProviderCatalogItem> = {
  gemini: {
    id: "gemini",
    label: "Google Gemini API",
    default_model: "gemini-2.5-flash",
    thinking_levels: ["", "low", "medium", "high", "xhigh"],
    suggested_models: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
  },
  openai: {
    id: "openai",
    label: "OpenAI API",
    default_model: "gpt-4o-mini",
    thinking_levels: ["", "low", "medium", "high", "xhigh"],
    suggested_models: ["gpt-4o-mini", "gpt-4o", "o4-mini"],
  },
  claude: {
    id: "claude",
    label: "Anthropic Claude API",
    default_model: "claude-sonnet-4-6",
    thinking_levels: ["", "low", "medium", "high", "xhigh", "max"],
    suggested_models: ["claude-sonnet-4-6", "claude-haiku-4-5", "claude-opus-4-6"],
  },
};

interface SystemTabProps {
  analytics: AnalyticsSummary | null;
  settings: SystemSettings | null;
  aiConnections: AiConnection[];
  aiCatalog: Record<AiProvider, AiProviderCatalogItem>;
  onRefresh: () => void;
  onLoggedOut: () => void;
}

export function SystemTab({
  analytics,
  settings,
  aiConnections,
  aiCatalog,
  onRefresh,
  onLoggedOut,
}: SystemTabProps) {
  const { showAlert } = useAlert();
  const catalog = Object.keys(aiCatalog).length > 0 ? aiCatalog : FALLBACK_CATALOG;
  const [draft, setDraft] = useState<SystemSettings | null>(settings);
  const [isDirty, setIsDirty] = useState(false);
  const [newPin, setNewPin] = useState("");
  const [tgTokenInput, setTgTokenInput] = useState("");
  const [zaloTokenInput, setZaloTokenInput] = useState("");
  const [zaloDiscovering, setZaloDiscovering] = useState(false);
  const [saving, setSaving] = useState(false);

  const [pwdOpen, setPwdOpen] = useState(false);
  const [curPwd, setCurPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");

  // AI connection modal state
  const [connModalOpen, setConnModalOpen] = useState(false);
  const [editingConn, setEditingConn] = useState<AiConnection | null>(null);
  const [connName, setConnName] = useState("");
  const [connProvider, setConnProvider] = useState<AiProvider>("gemini");
  const [connApiKey, setConnApiKey] = useState("");
  const [connModel, setConnModel] = useState("gemini-2.5-flash");
  const [customModelMode, setCustomModelMode] = useState(false);
  const [connThinking, setConnThinking] = useState<ThinkingLevel>("");
  const [loadedModels, setLoadedModels] = useState<string[]>([]);
  const [testingConn, setTestingConn] = useState(false);
  const [savingConn, setSavingConn] = useState(false);
  const [deleteConnTarget, setDeleteConnTarget] = useState<AiConnection | null>(null);

  useEffect(() => {
    if (!isDirty || draft === null) {
      setDraft(settings);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings]);

  const patchDraft = (partial: Partial<SystemSettings>) => {
    setIsDirty(true);
    setDraft((prev) => (prev ? { ...prev, ...partial } : prev));
  };

  if (!draft) {
    return <div className="pipo-card">Đang tải cấu hình hệ thống...</div>;
  }

  const activeCatalogItem = catalog[connProvider] ?? FALLBACK_CATALOG[connProvider];
  const modelChoices = Array.from(
    new Set([
      ...(loadedModels.length ? loadedModels : []),
      ...activeCatalogItem.suggested_models,
      ...(connModel ? [connModel] : []),
    ]),
  );

  const maxDailyMin = Math.max(
    60,
    ...(analytics?.daily_series.flatMap((d) => Object.values(d.by_child)) ?? [60]),
  );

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
        standby_sec: draft.standby_sec,
        hdmi_cec_enabled: draft.hdmi_cec_enabled,
        adult_auto_lock: draft.adult_auto_lock,
        telegram_enabled: draft.telegram_enabled,
        telegram_chat_ids: draft.telegram_chat_ids,
        zalo_enabled: draft.zalo_enabled,
        zalo_chat_ids: draft.zalo_chat_ids,
        web_push_enabled: draft.web_push_enabled,
        tv_device_ip: draft.tv_device_ip,
      };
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

  const openAddConn = () => {
    setEditingConn(null);
    setConnName("");
    setConnProvider("gemini");
    setConnApiKey("");
    setConnModel(catalog.gemini?.default_model ?? "gemini-2.5-flash");
    setCustomModelMode(false);
    setConnThinking("medium");
    setLoadedModels([]);
    setConnModalOpen(true);
  };

  const openEditConn = (c: AiConnection) => {
    setEditingConn(c);
    setConnName(c.name);
    setConnProvider(c.provider);
    setConnApiKey("");
    setConnModel(c.model);
    const inSuggested = (catalog[c.provider]?.suggested_models ?? []).includes(c.model);
    setCustomModelMode(!inSuggested);
    setConnThinking(c.thinking_level);
    setLoadedModels([]);
    setConnModalOpen(true);
  };

  const handleTestInModal = async () => {
    if (!connApiKey.trim() && !editingConn) {
      showAlert("Vui lòng nhập API Key trước khi kiểm tra.", { type: "warning" });
      return;
    }
    setTestingConn(true);
    try {
      const res = await api.testAiConnection({
        connection_id: editingConn?.id,
        provider: connProvider,
        api_key: connApiKey.trim() || undefined,
      });
      if (res.ok) {
        setLoadedModels(res.models);
        if (res.models.length > 0 && !res.models.includes(connModel)) {
          setConnModel(res.models[0]);
        }
        setCustomModelMode(false);
        showAlert(res.detail, { type: "success" });
      } else {
        showAlert(res.detail, { type: "error" });
      }
      if (editingConn) onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Kiểm tra kết nối thất bại.", { type: "error" });
    } finally {
      setTestingConn(false);
    }
  };

  const handleSaveConn = async () => {
    if (!connName.trim()) {
      showAlert("Vui lòng đặt tên kết nối AI.", { type: "warning" });
      return;
    }
    if (!editingConn && connApiKey.trim().length < 8) {
      showAlert("Vui lòng nhập API Key hợp lệ (tối thiểu 8 ký tự).", { type: "warning" });
      return;
    }
    if (!connModel.trim()) {
      showAlert("Vui lòng chọn hoặc nhập tên AI model.", { type: "warning" });
      return;
    }
    setSavingConn(true);
    try {
      if (editingConn) {
        await api.updateAiConnection(editingConn.id, {
          name: connName.trim(),
          provider: connProvider,
          model: connModel.trim(),
          thinking_level: connThinking,
          api_key: connApiKey.trim() || undefined,
        });
        showAlert("Đã cập nhật kết nối AI!", { type: "success" });
      } else {
        await api.createAiConnection({
          name: connName.trim(),
          provider: connProvider,
          api_key: connApiKey.trim(),
          model: connModel.trim(),
          thinking_level: connThinking,
          enabled: true,
        });
        showAlert("Đã thêm kết nối AI mới!", { type: "success" });
      }
      setConnModalOpen(false);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lưu kết nối AI thất bại.", { type: "error" });
    } finally {
      setSavingConn(false);
    }
  };

  const handleMoveConn = async (idx: number, delta: -1 | 1) => {
    const target = idx + delta;
    if (target < 0 || target >= aiConnections.length) return;
    const ids = aiConnections.map((c) => c.id);
    [ids[idx], ids[target]] = [ids[target], ids[idx]];
    try {
      await api.reorderAiConnections(ids);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không đổi được thứ tự ưu tiên.", { type: "error" });
    }
  };

  const handleQuickTest = async (c: AiConnection) => {
    try {
      const res = await api.testAiConnection({ connection_id: c.id });
      showAlert(`${c.name}: ${res.detail}`, { type: res.ok ? "success" : "error" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi kiểm tra khóa.", { type: "error" });
    }
  };

  const handleDeleteConn = async () => {
    if (!deleteConnTarget) return;
    try {
      await api.deleteAiConnection(deleteConnTarget.id);
      setDeleteConnTarget(null);
      showAlert("Đã xóa kết nối AI.", { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được kết nối AI.", { type: "error" });
    }
  };

  const handleCopyTvToken = async () => {
    try {
      const { tv_token } = await api.getTvToken();
      await navigator.clipboard?.writeText(tv_token);
      showAlert(`Đã sao chép TV Token (${tv_token.slice(0, 6)}...)!`, { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không lấy được TV Token", { type: "error" });
    }
  };

  const handleTestTelegram = async () => {
    try {
      const res = await api.testTelegram(tgTokenInput || undefined, draft.telegram_chat_ids);
      showAlert(res.ok ? `Đã gửi thử thành công (${res.sent} chat)!` : (res.detail ?? "Gửi thất bại"), {
        type: res.ok ? "success" : "warning",
      });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi gửi test Telegram", { type: "error" });
    }
  };

  const handleDiscoverZalo = async () => {
    setZaloDiscovering(true);
    showAlert(
      "Đang chờ 25 giây... Nhắn 'hi' vào Bot (chat riêng) hoặc '@tên_bot hi' trong Nhóm chung ngay nhé!",
      {
        type: "info",
        durationMs: 6000,
      },
    );
    try {
      const res = await api.discoverZaloChats(zaloTokenInput || undefined);
      if (res.ok && res.chats.length > 0) {
        const existingRaw = draft?.zalo_chat_ids ?? settings?.zalo_chat_ids ?? "";
        const existing = existingRaw
          .split(/[,;]+/)
          .map((x) => x.trim())
          .filter(Boolean);
        const merged = Array.from(new Set([...existing, ...res.chats.map((c) => c.chat_id)]));
        const savePayload: Record<string, unknown> = {
          zalo_chat_ids: merged.join(", "),
          zalo_enabled: true,
        };
        if (zaloTokenInput.trim()) {
          savePayload.zalo_token = zaloTokenInput.trim();
        }
        const saved = await api.patchSystemSettings(savePayload);
        setDraft(saved);
        setZaloTokenInput("");
        setIsDirty(false);
        onRefresh();
        const names = res.chats.map((c) => `${c.display_name} (${c.chat_id})`).join(", ");
        showAlert(`Đã lấy & tự lưu Zalo Chat ID (${names}) và bật Zalo Bot! Bạn có thể bấm Test ngay.`, {
          type: "success",
          durationMs: 6000,
        });
      } else {
        showAlert(res.detail, { type: "warning", durationMs: 5000 });
      }
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi lấy Zalo Chat ID", { type: "error" });
    } finally {
      setZaloDiscovering(false);
    }
  };

  const handleTestZalo = async () => {
    try {
      const res = await api.testZalo(zaloTokenInput || undefined, draft.zalo_chat_ids);
      showAlert(res.detail ?? (res.ok ? "Gửi thử Zalo thành công!" : "Gửi thất bại"), {
        type: res.ok ? "success" : "warning",
      });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi gửi test Zalo", { type: "error" });
    }
  };

  const handleChangePwd = async () => {
    try {
      await api.changePassword(curPwd, newPwd);
      setCurPwd("");
      setNewPwd("");
      setPwdOpen(false);
      showAlert("Đã đổi mật khẩu đăng nhập Web PWA!", { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Đổi mật khẩu thất bại", { type: "error" });
    }
  };

  const handleLogout = async () => {
    await api.logout();
    onLoggedOut();
  };

  return (
    <>
      {/* 7-Day Report */}
      {analytics ? (
        <div className="pipo-card">
          <div className="card-title">
            <span>Báo cáo 7 ngày qua</span>
            <span className="badge badge-green">Đúng {analytics.accuracy_pct}%</span>
          </div>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(7, 1fr)",
              gap: 6,
              alignItems: "end",
              height: 110,
              paddingTop: 10,
            }}
          >
            {analytics.daily_series.map((day) => (
              <div
                key={day.date}
                style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4, height: "100%", justifyContent: "flex-end" }}
              >
                <div style={{ display: "flex", alignItems: "flex-end", gap: 3, height: 76 }}>
                  {analytics.profiles.map((p) => {
                    const mins = day.by_child[p.id] ?? 0;
                    const h = mins > 0 ? Math.max(6, Math.round((mins / maxDailyMin) * 76)) : 3;
                    return (
                      <div
                        key={p.id}
                        title={`${p.name}: ${mins} phút`}
                        style={{
                          width: 8,
                          height: h,
                          borderRadius: "4px 4px 0 0",
                          background: mins > 0 ? p.color : "#E2E8F0",
                        }}
                      />
                    );
                  })}
                </div>
                <span style={{ fontSize: "0.68rem", color: "var(--text-muted)", fontWeight: 700 }}>
                  {day.date.slice(5)}
                </span>
              </div>
            ))}
          </div>
          <div className="row-between" style={{ marginTop: 10, paddingTop: 10, borderTop: "1px solid var(--readonly-bg)", fontSize: "0.74rem", flexWrap: "wrap" }}>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              {analytics.profiles.map((p) => (
                <span key={p.id} style={{ fontWeight: 700, color: "var(--text-muted)" }}>
                  <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 99, background: p.color, marginRight: 4 }} />
                  {p.name}
                </span>
              ))}
            </div>
            {analytics.weakest_topics[0] ? (
              <span style={{ fontWeight: 800, color: "var(--pipo-orange)" }}>
                Hay sai: {analytics.weakest_topics[0].topic}
              </span>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Warnings & HDMI-CEC */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          Âm thanh, Cảnh báo & HDMI-CEC
        </h2>
        <div className="grid-3">
          <div className="grid-item">
            <label className="field-label">Cảnh báo 1 (phút)</label>
            <input
              type="number"
              className="pipo-input"
              value={draft.warn1_min}
              onChange={(e) => patchDraft({ warn1_min: Number(e.target.value) || 5 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Cảnh báo 2 (phút)</label>
            <input
              type="number"
              className="pipo-input"
              value={draft.warn2_min}
              onChange={(e) => patchDraft({ warn2_min: Number(e.target.value) || 1 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Standby (giây)</label>
            <input
              type="number"
              className="pipo-input"
              value={draft.standby_sec}
              onChange={(e) => patchDraft({ standby_sec: Number(e.target.value) || 60 })}
            />
          </div>
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Hiện Mini-timer góc màn hình TV</span>
          <button type="button" className={`toggle ${draft.show_mini_timer ? "on" : ""}`} onClick={() => patchDraft({ show_mini_timer: !draft.show_mini_timer })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Hiệu ứng âm thanh vui nhộn trên TV (SFX)</span>
          <button type="button" className={`toggle ${draft.sfx_enabled ? "on" : ""}`} onClick={() => patchDraft({ sfx_enabled: !draft.sfx_enabled })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Tự động đọc câu hỏi bài tập (TTS)</span>
          <button type="button" className={`toggle ${draft.tts_read_questions ? "on" : ""}`} onClick={() => patchDraft({ tts_read_questions: !draft.tts_read_questions })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Đọc cảnh báo bằng giọng nói (TTS)</span>
          <button type="button" className={`toggle ${draft.tts_warning ? "on" : ""}`} onClick={() => patchDraft({ tts_warning: !draft.tts_warning })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Tự tắt TV qua HDMI-CEC</span>
          <button type="button" className={`toggle ${draft.hdmi_cec_enabled ? "on" : ""}`} onClick={() => patchDraft({ hdmi_cec_enabled: !draft.hdmi_cec_enabled })} />
        </div>
      </div>

      {/* Security & Parent PIN */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          Bảo mật & Chế độ Bố Mẹ
        </h2>
        <div>
          <label className="field-label">Đổi mã PIN Bố Mẹ (4–6 số, để trống nếu giữ nguyên)</label>
          <input
            type="password"
            maxLength={6}
            className="pipo-input"
            value={newPin}
            onChange={(e) => setNewPin(e.target.value)}
            placeholder="Nhập PIN mới..."
          />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Tự khóa lại Adult Mode</span>
          <select
            className="pipo-select"
            style={{ width: 150 }}
            value={draft.adult_auto_lock}
            onChange={(e) => patchDraft({ adult_auto_lock: e.target.value })}
          >
            <option value="standby">Khi tắt TV</option>
            <option value="60">Sau 60 phút</option>
            <option value="120">Sau 120 phút</option>
            <option value="240">Sau 240 phút</option>
          </select>
        </div>
        <div className="grid-2">
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPwdOpen(true)}>
            <KeyRound size={14} /> Đổi mật khẩu PWA
          </button>
          <button type="button" className="btn btn-sm btn-danger-soft" onClick={() => void handleLogout()}>
            <LogOut size={14} /> Đăng xuất
          </button>
        </div>
      </div>

      {/* Integrations & Box Info */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          Telegram Bot, AI & FPT Play 650
        </h2>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>✈️ Bật Telegram Bot duyệt từ xa</span>
          <button type="button" className={`toggle ${draft.telegram_enabled ? "on" : ""}`} onClick={() => patchDraft({ telegram_enabled: !draft.telegram_enabled })} />
        </div>
        <div>
          <label className="field-label">
            Telegram Bot Token {draft.telegram_token_set ? `(${draft.telegram_token_masked})` : ""}
          </label>
          <input
            className="pipo-input"
            value={tgTokenInput}
            onChange={(e) => setTgTokenInput(e.target.value)}
            placeholder="Để trống nếu giữ token cũ"
          />
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="pipo-input"
            style={{ flex: 1 }}
            value={draft.telegram_chat_ids}
            onChange={(e) => patchDraft({ telegram_chat_ids: e.target.value })}
            placeholder="Chat ID (cách nhau dấu phẩy)"
          />
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void handleTestTelegram()}>
            <Send size={13} /> Test
          </button>
        </div>

        {/* Zalo Bot Manager */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="row-between">
            <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>💬 Bật Zalo Bot duyệt từ xa</span>
            <button
              type="button"
              className={`toggle ${draft.zalo_enabled ? "on" : ""}`}
              aria-label="Bật tắt Zalo Bot"
              onClick={() => patchDraft({ zalo_enabled: !draft.zalo_enabled })}
            />
          </div>
          <div>
            <label className="field-label">
              Zalo Bot Token {draft.zalo_token_set ? `(${draft.zalo_token_masked})` : ""}
            </label>
            <input
              type="password"
              className="pipo-input"
              value={zaloTokenInput}
              onChange={(e) => setZaloTokenInput(e.target.value)}
              placeholder="Để trống nếu giữ token cũ"
            />
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              className="pipo-input"
              style={{ flex: 1, minWidth: 160 }}
              value={draft.zalo_chat_ids}
              onChange={(e) => patchDraft({ zalo_chat_ids: e.target.value })}
              placeholder="Zalo Chat ID (cách nhau dấu phẩy)"
            />
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={zaloDiscovering}
              onClick={() => void handleDiscoverZalo()}
            >
              {zaloDiscovering ? "Đang dò..." : "Lấy ID"}
            </button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => void handleTestZalo()}>
              <Send size={13} /> Test
            </button>
          </div>
          <p className="onboard-hint" style={{ marginTop: -2 }}>
            Chat riêng: bấm <strong>Lấy ID</strong> → nhắn <em>hi</em> cho Bot. Dùng <strong>Nhóm chung (Bố + Mẹ + Bot)</strong>: mời Bot vào nhóm → bấm <strong>Lấy ID</strong> → gõ <em>@tên_bot hi</em> trong nhóm lúc nút hiện <em>Đang dò...</em> (Nếu chỉ muốn dùng nhóm, xóa Chat ID cũ chỉ giữ lại Group ID rồi bấm Lưu).
          </p>
        </div>

        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>
            🔔 Web Push ({draft.web_push_subscribers} thiết bị)
          </span>
          <button type="button" className={`toggle ${draft.web_push_enabled ? "on" : ""}`} onClick={() => patchDraft({ web_push_enabled: !draft.web_push_enabled })} />
        </div>

        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="row-between">
            <div>
              <div style={{ fontSize: "0.86rem", fontWeight: 800 }}>Kết nối AI (API Key)</div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 600 }}>
                Gemini, OpenAI, Claude • tự dự phòng theo thứ tự ưu tiên
              </div>
            </div>
            <button type="button" className="btn btn-sm btn-ghost" onClick={openAddConn}>
              <Plus size={14} /> Thêm kết nối
            </button>
          </div>

          {aiConnections.length === 0 ? (
            <div className="list-item" style={{ textAlign: "center", fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Chưa có kết nối AI nào. Bấm <strong>Thêm kết nối</strong> để nhập API Key (Gemini / OpenAI / Claude).
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {aiConnections.map((c, idx) => (
                <div key={c.id} className="list-item" style={{ opacity: c.enabled ? 1 : 0.6 }}>
                  <div className="row-between" style={{ flexWrap: "wrap", gap: 6 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", minWidth: 0 }}>
                      <span className="badge badge-blue">{idx + 1}. {PROVIDER_SHORT[c.provider]}</span>
                      <span style={{ fontSize: "0.82rem", fontWeight: 800 }}>{c.name}</span>
                      {c.last_test_status === "ok" ? (
                        <span className="badge badge-green">✓ Hợp lệ</span>
                      ) : c.last_test_status ? (
                        <span className="badge badge-pink">✕ Lỗi khóa</span>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      className={`toggle ${c.enabled ? "on" : ""}`}
                      aria-label={`Bật tắt ${c.name}`}
                      onClick={() => {
                        void api.updateAiConnection(c.id, { enabled: !c.enabled }).then(onRefresh);
                      }}
                    />
                  </div>
                  <div style={{ fontSize: "0.73rem", color: "var(--text-muted)", fontWeight: 600 }}>
                    {c.model} • Suy nghĩ: <strong>{THINKING_LABEL[c.thinking_level] ?? "Mặc định"}</strong> • {c.key_masked}
                  </div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ padding: "5px 8px" }}
                      disabled={idx === 0}
                      aria-label="Ưu tiên cao hơn"
                      onClick={() => void handleMoveConn(idx, -1)}
                    >
                      <ArrowUp size={13} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ padding: "5px 8px" }}
                      disabled={idx === aiConnections.length - 1}
                      aria-label="Ưu tiên thấp hơn"
                      onClick={() => void handleMoveConn(idx, 1)}
                    >
                      <ArrowDown size={13} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ padding: "5px 10px" }}
                      onClick={() => void handleQuickTest(c)}
                    >
                      <RefreshCw size={12} /> Kiểm tra
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ padding: "5px 10px" }}
                      onClick={() => openEditConn(c)}
                    >
                      <Edit3 size={12} /> Sửa
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger-soft"
                      style={{ padding: "5px 8px" }}
                      aria-label={`Xóa kết nối ${c.name}`}
                      onClick={() => setDeleteConnTarget(c)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="list-item">
          <div className="row-between">
            <div>
              <div style={{ fontSize: "0.82rem", fontWeight: 800 }}>FPT Play 650 • {draft.tv_device_ip}</div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 600 }}>
                OTA APK v{draft.tv_apk_version_name} (code {draft.tv_apk_version_code})
              </div>
            </div>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => void handleCopyTvToken()}>
              <Copy size={13} /> TV Token
            </button>
          </div>
        </div>

        <button type="button" className="btn btn-pink" disabled={saving} onClick={() => void saveSettings()}>
          <Save size={15} />
          {saving ? "Đang lưu..." : "Lưu cấu hình hệ thống"}
        </button>
      </div>

      {/* Add / Edit AI Connection Modal */}
      <Modal
        open={connModalOpen}
        title={editingConn ? "Sửa kết nối AI" : "Thêm kết nối AI (API Key)"}
        onClose={() => setConnModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConnModalOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={savingConn}
              onClick={() => void handleSaveConn()}
            >
              {savingConn ? "Đang lưu..." : "Lưu kết nối"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên kết nối</label>
          <input
            className="pipo-input"
            value={connName}
            onChange={(e) => setConnName(e.target.value)}
            placeholder="VD: Gemini nhà (miễn phí), OpenAI dự phòng..."
          />
        </div>
        <div>
          <label className="field-label">Nhà cung cấp AI</label>
          <select
            className="pipo-select"
            value={connProvider}
            onChange={(e) => {
              const p = e.target.value as AiProvider;
              setConnProvider(p);
              const cat = catalog[p] ?? FALLBACK_CATALOG[p];
              setConnModel(cat.default_model);
              setLoadedModels([]);
              setCustomModelMode(false);
              if (!cat.thinking_levels.includes(connThinking)) setConnThinking("");
            }}
          >
            {(["gemini", "openai", "claude"] as AiProvider[]).map((p) => (
              <option key={p} value={p}>
                {(catalog[p] ?? FALLBACK_CATALOG[p]).label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="field-label">
            API Key {editingConn ? `(đang dùng ${editingConn.key_masked})` : ""}
          </label>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              type="password"
              className="pipo-input"
              style={{ flex: 1 }}
              value={connApiKey}
              onChange={(e) => setConnApiKey(e.target.value)}
              placeholder={editingConn ? "Để trống nếu giữ khóa cũ" : "Dán API Key..."}
            />
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={testingConn}
              onClick={() => void handleTestInModal()}
            >
              {testingConn ? "Đang kiểm..." : "Kiểm tra & tải Model"}
            </button>
          </div>
        </div>
        <div>
          <div className="row-between" style={{ marginBottom: 4 }}>
            <label className="field-label" style={{ marginBottom: 0 }}>AI Model</label>
            <button
              type="button"
              style={{ border: "none", background: "transparent", color: "var(--pipo-pink)", fontSize: "0.72rem", fontWeight: 700, cursor: "pointer" }}
              onClick={() => setCustomModelMode((v) => !v)}
            >
              {customModelMode ? "Chọn từ danh sách" : "Nhập tên model thủ công"}
            </button>
          </div>
          {customModelMode ? (
            <input
              className="pipo-input"
              value={connModel}
              onChange={(e) => setConnModel(e.target.value)}
              placeholder="VD: gemini-2.5-flash"
            />
          ) : (
            <select
              className="pipo-select"
              value={connModel}
              onChange={(e) => setConnModel(e.target.value)}
            >
              {modelChoices.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          )}
          {loadedModels.length > 0 ? (
            <p className="onboard-hint">Đã tải {loadedModels.length} model khả dụng trực tiếp từ tài khoản API của bạn.</p>
          ) : null}
        </div>
        <div>
          <label className="field-label">Mức suy nghĩ (Thinking / Reasoning)</label>
          <select
            className="pipo-select"
            value={connThinking}
            onChange={(e) => setConnThinking(e.target.value as ThinkingLevel)}
          >
            {activeCatalogItem.thinking_levels.map((lvl) => (
              <option key={lvl || "default"} value={lvl}>
                {THINKING_LABEL[lvl] ?? lvl}
              </option>
            ))}
          </select>
          <p className="onboard-hint">
            Mức suy nghĩ càng cao thì giải Toán/chuyển đề tự luận càng chuẩn, nhưng tiêu thụ nhiều token hơn.
          </p>
        </div>
      </Modal>

      <ConfirmModal
        open={Boolean(deleteConnTarget)}
        title="Xóa kết nối AI?"
        message={`Bạn muốn xóa kết nối "${deleteConnTarget?.name ?? ""}"?`}
        confirmLabel="Xóa kết nối"
        onConfirm={() => void handleDeleteConn()}
        onCancel={() => setDeleteConnTarget(null)}
      />

      {/* Change Password Modal */}
      <Modal
        open={pwdOpen}
        title="Đổi mật khẩu Web PWA"
        onClose={() => setPwdOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPwdOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleChangePwd()}>
              Cập nhật
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Mật khẩu hiện tại</label>
          <input type="password" className="pipo-input" value={curPwd} onChange={(e) => setCurPwd(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Mật khẩu mới (tối thiểu 6 ký tự)</label>
          <input type="password" className="pipo-input" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} />
        </div>
      </Modal>
    </>
  );
}
