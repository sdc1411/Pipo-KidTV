import { useState } from "react";
import { Clock, MessageSquare, Plus, Send, Volume2 } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type { ManagedDevice, MessageTemplate, TvMessage } from "../types";
import { Modal } from "./Modal";

interface MessagesTabProps {
  messages: TvMessage[];
  templates: MessageTemplate[];
  devices?: ManagedDevice[];
  onRefresh: () => void;
}

export function MessagesTab({ messages, templates, devices = [], onRefresh }: MessagesTabProps) {
  const { showAlert } = useAlert();
  const [text, setText] = useState("");
  const [displayType, setDisplayType] = useState<"banner" | "popup">("banner");
  const [targetDeviceId, setTargetDeviceId] = useState("");
  const [tts, setTts] = useState(true);
  const [durationSec, setDurationSec] = useState(20);
  const [sending, setSending] = useState(false);

  const [manageTemplates, setManageTemplates] = useState(false);
  const [showAllHistory, setShowAllHistory] = useState(false);

  const [tplOpen, setTplOpen] = useState(false);
  const [tplEmoji, setTplEmoji] = useState("🍽️");
  const [tplText, setTplText] = useState("");

  const visibleMessages = showAllHistory ? messages : messages.slice(0, 5);

  const handleSend = async () => {
    const clean = text.trim();
    if (!clean) {
      showAlert("Vui lòng nhập nội dung tin nhắn gửi lên TV.", { type: "warning" });
      return;
    }
    setSending(true);
    try {
      await api.sendMessage({
        text: clean,
        display_type: displayType,
        tts,
        duration_sec: displayType === "popup" ? 0 : durationSec,
        ...(targetDeviceId ? { device_id: targetDeviceId } : {}),
      });
      setText("");
      const targetName = targetDeviceId
        ? (devices.find((d) => d.id === targetDeviceId)?.name ?? "thiết bị đã chọn")
        : devices.length > 1
          ? "tất cả thiết bị"
          : "TV FPT Play 650";
      showAlert(`Đã phát thông báo lên ${targetName}!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Gửi tin thất bại", { type: "error" });
    } finally {
      setSending(false);
    }
  };

  const handleAddTemplate = async () => {
    if (!tplText.trim()) {
      showAlert("Vui lòng nhập nội dung mẫu tin nhắn.", { type: "warning" });
      return;
    }
    try {
      await api.createTemplate(tplEmoji, tplText.trim());
      setTplText("");
      setTplOpen(false);
      showAlert("Đã lưu mẫu tin nhắn 1 chạm!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không thêm được mẫu", { type: "error" });
    }
  };

  const handleDeleteTemplate = async (id: string) => {
    try {
      await api.deleteTemplate(id);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được mẫu", { type: "error" });
    }
  };

  return (
    <>
      {/* Compose Card */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 11 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          <span className="card-title-inline">
            <MessageSquare size={15} color="var(--text-muted)" />
            Gửi thông báo lên TV
          </span>
        </h2>

        <textarea
          id="tv-msg-input"
          rows={3}
          className="pipo-textarea"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Nhập lời nhắn cho bé (VD: 10 phút nữa tắt TV đi tắm nhé)..."
          aria-label="Nội dung tin nhắn"
        />

        <div className="segmented segmented-2">
          <button
            type="button"
            className={`seg-btn ${displayType === "banner" ? "active-pink" : ""}`}
            onClick={() => setDisplayType("banner")}
          >
            Banner mép trên
          </button>
          <button
            type="button"
            className={`seg-btn ${displayType === "popup" ? "active-pink" : ""}`}
            onClick={() => setDisplayType("popup")}
          >
            Popup bắt OK
          </button>
        </div>

        {devices.length > 1 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
            <span style={{ fontSize: "0.72rem", fontWeight: 700, color: "var(--text-muted)" }}>
              Gửi tới
            </span>
            <div className="scroll-x">
              <button
                type="button"
                className={`chip ${targetDeviceId === "" ? "chip-active" : ""}`}
                onClick={() => setTargetDeviceId("")}
              >
                Tất cả thiết bị
              </button>
              {devices.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  className={`chip ${targetDeviceId === d.id ? "chip-active" : ""}`}
                  onClick={() => setTargetDeviceId(d.id)}
                >
                  {d.device_type === "tv" ? "📺" : d.device_type === "tablet" ? "📲" : "📱"} {d.name}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        <div className="row-between" style={{ padding: "2px 0" }}>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
            <span className="icon-sq pink" style={{ width: 26, height: 26, borderRadius: 8 }}>
              <Volume2 size={14} />
            </span>
            <span style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--text-strong)" }}>
              Đọc giọng nói
            </span>
            <button
              type="button"
              className={`toggle toggle-sm ${tts ? "on" : ""}`}
              onClick={() => setTts((v) => !v)}
              aria-label="Bật tắt TTS"
            />
          </div>

          {displayType === "banner" ? (
            <div style={{ display: "flex", gap: 4 }}>
              {[10, 20, 30].map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`btn btn-xs ${durationSec === s ? "btn-dark" : "btn-ghost"}`}
                  onClick={() => setDurationSec(s)}
                >
                  {s}s
                </button>
              ))}
            </div>
          ) : (
            <span className="badge badge-pink">Chờ bé bấm OK</span>
          )}
        </div>

        <button type="button" className="btn btn-pink" disabled={sending} onClick={() => void handleSend()}>
          <Send size={14} />
          {sending ? "Đang gửi..." : "Gửi lên TV ngay"}
        </button>
      </div>

      {/* Quick Templates — single horizontal swipeable row */}
      <div className="pipo-card" style={{ padding: "14px 16px" }}>
        <div className="card-title" style={{ marginBottom: 9 }}>
          <span>Mẫu tin 1 chạm</span>
          <div style={{ display: "flex", gap: 6 }}>
            {templates.length > 0 ? (
              <button
                type="button"
                className={`btn btn-xs ${manageTemplates ? "btn-soft-pink" : "btn-ghost"}`}
                onClick={() => setManageTemplates((v) => !v)}
              >
                {manageTemplates ? "Xong" : "Quản lý"}
              </button>
            ) : null}
            <button type="button" className="btn btn-xs btn-ghost" onClick={() => setTplOpen(true)}>
              <Plus size={13} /> Thêm
            </button>
          </div>
        </div>
        {templates.length === 0 ? (
          <p className="onboard-hint" style={{ margin: 0 }}>
            Chưa có mẫu nào. Bấm <strong>+ Thêm</strong> để tạo câu nhắc nhanh.
          </p>
        ) : (
          <div className="swipe-hint-row">
            <div className="scroll-x" style={{ paddingRight: 24 }}>
              {templates.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className="chip"
                  style={{ padding: "7px 12px" }}
                  onClick={() => {
                    if (!manageTemplates) setText(t.text);
                  }}
                >
                  <span>
                    {t.emoji} {t.text}
                  </span>
                  {manageTemplates ? (
                    <span
                      role="button"
                      tabIndex={0}
                      className="chip-del"
                      aria-label={`Xóa mẫu ${t.text}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDeleteTemplate(t.id);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.stopPropagation();
                          void handleDeleteTemplate(t.id);
                        }
                      }}
                    >
                      ×
                    </span>
                  ) : null}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* History */}
      <div className="pipo-card">
        <div className="card-title" style={{ marginBottom: 6 }}>
          <span className="card-title-inline">
            <Clock size={15} color="var(--text-muted)" />
            Lịch sử gần đây
          </span>
          {messages.length > 0 ? (
            <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "var(--text-muted)" }}>
              {messages.length} tin
            </span>
          ) : null}
        </div>
        {messages.length === 0 ? (
          <p className="onboard-hint" style={{ margin: 0 }}>
            Chưa có tin nhắn nào được gửi.
          </p>
        ) : (
          <div className="group-rows">
            {visibleMessages.map((m) => (
              <div
                key={m.id}
                className="row-item"
                style={{ flexDirection: "column", alignItems: "stretch", gap: 4 }}
              >
                <div className="row-between">
                  <div style={{ display: "flex", gap: 5, flexWrap: "wrap", alignItems: "center" }}>
                    <span className={`badge ${m.display_type === "popup" ? "badge-pink" : "badge-blue"}`}>
                      {m.display_type === "popup" ? "Popup OK" : `Banner ${m.duration_sec}s`}
                    </span>
                    {m.device_id ? (
                      <span className="badge badge-muted">
                        {devices.find((d) => d.id === m.device_id)?.name ?? m.device_id}
                      </span>
                    ) : null}
                    {m.sender ? (
                      <span className="badge badge-muted">{m.sender}</span>
                    ) : null}
                  </div>
                  <span style={{ fontSize: "0.7rem", color: "var(--text-muted)", fontWeight: 700 }}>
                    {m.created_at.slice(11, 16)}
                  </span>
                </div>
                <div style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--text-strong)" }}>
                  {m.text}
                </div>
                <div
                  style={{
                    fontSize: "0.71rem",
                    fontWeight: 700,
                    color: m.status === "acked" ? "#166534" : "var(--text-muted)",
                  }}
                >
                  {m.status === "acked"
                    ? `✓ ${m.acked_by ?? "Bé"} đã bấm OK lúc ${m.acked_at?.slice(11, 16) ?? ""}`
                    : m.display_type === "popup"
                      ? "Đang chờ bé bấm OK..."
                      : "Đã gửi lên TV"}
                </div>
              </div>
            ))}
          </div>
        )}
        {messages.length > 5 ? (
          <button
            type="button"
            className="btn btn-xs btn-ghost"
            style={{ width: "100%", marginTop: 10 }}
            onClick={() => setShowAllHistory((v) => !v)}
          >
            {showAllHistory ? "Thu gọn" : `Xem thêm ${messages.length - 5} tin`}
          </button>
        ) : null}
      </div>

      <Modal
        open={tplOpen}
        title="Thêm mẫu tin nhắn nhanh"
        onClose={() => setTplOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setTplOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleAddTemplate()}>
              Lưu mẫu
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Biểu tượng</label>
            <select className="pipo-select" value={tplEmoji} onChange={(e) => setTplEmoji(e.target.value)}>
              <option value="🍽️">🍽️</option>
              <option value="🚿">🚿</option>
              <option value="📚">📚</option>
              <option value="🌙">🌙</option>
              <option value="🦷">🦷</option>
              <option value="💬">💬</option>
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label">Nội dung mẫu</label>
            <input
              className="pipo-input"
              value={tplText}
              onChange={(e) => setTplText(e.target.value)}
              placeholder="Ví dụ: Đánh răng đi ngủ!"
            />
          </div>
        </div>
      </Modal>
    </>
  );
}
