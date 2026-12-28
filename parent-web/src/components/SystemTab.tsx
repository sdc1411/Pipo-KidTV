import { useEffect, useState } from "react";
import { Copy, KeyRound, LogOut, Save, Send } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type { AnalyticsSummary, SystemSettings } from "../types";
import { Modal } from "./Modal";

interface SystemTabProps {
  analytics: AnalyticsSummary | null;
  settings: SystemSettings | null;
  onRefresh: () => void;
  onLoggedOut: () => void;
}

export function SystemTab({ analytics, settings, onRefresh, onLoggedOut }: SystemTabProps) {
  const { showAlert } = useAlert();
  const [draft, setDraft] = useState<SystemSettings | null>(settings);
  const [newPin, setNewPin] = useState("");
  const [tgTokenInput, setTgTokenInput] = useState("");
  const [aiKeyInput, setAiKeyInput] = useState("");
  const [saving, setSaving] = useState(false);

  const [pwdOpen, setPwdOpen] = useState(false);
  const [curPwd, setCurPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");

  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  if (!draft) {
    return <div className="pipo-card">Đang tải cấu hình hệ thống...</div>;
  }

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
        web_push_enabled: draft.web_push_enabled,
        ai_provider: draft.ai_provider,
        ai_model: draft.ai_model,
        tv_device_ip: draft.tv_device_ip,
      };
      if (newPin.trim()) payload.new_parent_pin = newPin.trim();
      if (tgTokenInput.trim()) payload.telegram_token = tgTokenInput.trim();
      if (aiKeyInput.trim()) payload.ai_api_key = aiKeyInput.trim();

      await api.patchSystemSettings(payload);
      setNewPin("");
      setTgTokenInput("");
      setAiKeyInput("");
      showAlert("Đã lưu cấu hình hệ thống!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi lưu cài đặt", { type: "error" });
    } finally {
      setSaving(false);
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
              onChange={(e) => setDraft({ ...draft, warn1_min: Number(e.target.value) || 5 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Cảnh báo 2 (phút)</label>
            <input
              type="number"
              className="pipo-input"
              value={draft.warn2_min}
              onChange={(e) => setDraft({ ...draft, warn2_min: Number(e.target.value) || 1 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Standby (giây)</label>
            <input
              type="number"
              className="pipo-input"
              value={draft.standby_sec}
              onChange={(e) => setDraft({ ...draft, standby_sec: Number(e.target.value) || 60 })}
            />
          </div>
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Hiện Mini-timer góc màn hình TV</span>
          <button type="button" className={`toggle ${draft.show_mini_timer ? "on" : ""}`} onClick={() => setDraft({ ...draft, show_mini_timer: !draft.show_mini_timer })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Hiệu ứng âm thanh vui nhộn trên TV (SFX)</span>
          <button type="button" className={`toggle ${draft.sfx_enabled ? "on" : ""}`} onClick={() => setDraft({ ...draft, sfx_enabled: !draft.sfx_enabled })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Tự động đọc câu hỏi bài tập (TTS)</span>
          <button type="button" className={`toggle ${draft.tts_read_questions ? "on" : ""}`} onClick={() => setDraft({ ...draft, tts_read_questions: !draft.tts_read_questions })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Đọc cảnh báo bằng giọng nói (TTS)</span>
          <button type="button" className={`toggle ${draft.tts_warning ? "on" : ""}`} onClick={() => setDraft({ ...draft, tts_warning: !draft.tts_warning })} />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Tự tắt TV qua HDMI-CEC</span>
          <button type="button" className={`toggle ${draft.hdmi_cec_enabled ? "on" : ""}`} onClick={() => setDraft({ ...draft, hdmi_cec_enabled: !draft.hdmi_cec_enabled })} />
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
            onChange={(e) => setDraft({ ...draft, adult_auto_lock: e.target.value })}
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
          <button type="button" className={`toggle ${draft.telegram_enabled ? "on" : ""}`} onClick={() => setDraft({ ...draft, telegram_enabled: !draft.telegram_enabled })} />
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
            onChange={(e) => setDraft({ ...draft, telegram_chat_ids: e.target.value })}
            placeholder="Chat ID (cách nhau dấu phẩy)"
          />
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void handleTestTelegram()}>
            <Send size={13} /> Test
          </button>
        </div>

        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>
            🔔 Web Push ({draft.web_push_subscribers} thiết bị)
          </span>
          <button type="button" className={`toggle ${draft.web_push_enabled ? "on" : ""}`} onClick={() => setDraft({ ...draft, web_push_enabled: !draft.web_push_enabled })} />
        </div>

        <div className="grid-2" style={{ borderTop: "1px solid var(--border)", paddingTop: 12 }}>
          <div className="grid-item">
            <label className="field-label">AI Provider</label>
            <select
              className="pipo-select"
              value={draft.ai_provider}
              onChange={(e) => setDraft({ ...draft, ai_provider: e.target.value as "gemini" | "openai" })}
            >
              <option value="gemini">Google Gemini</option>
              <option value="openai">OpenAI</option>
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label">AI Model</label>
            <input className="pipo-input" value={draft.ai_model} onChange={(e) => setDraft({ ...draft, ai_model: e.target.value })} />
          </div>
        </div>
        <div>
          <label className="field-label">
            AI API Key {draft.ai_api_key_set ? `(${draft.ai_api_key_masked})` : "(chưa đặt)"}
          </label>
          <input
            type="password"
            className="pipo-input"
            value={aiKeyInput}
            onChange={(e) => setAiKeyInput(e.target.value)}
            placeholder="Để trống nếu giữ key cũ"
          />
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
