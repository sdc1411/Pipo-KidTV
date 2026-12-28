import { useState } from "react";
import { Plus, Send, Trash2, Volume2 } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type { MessageTemplate, TvMessage } from "../types";
import { Modal } from "./Modal";

interface MessagesTabProps {
  messages: TvMessage[];
  templates: MessageTemplate[];
  onRefresh: () => void;
}

export function MessagesTab({ messages, templates, onRefresh }: MessagesTabProps) {
  const { showAlert } = useAlert();
  const [text, setText] = useState("");
  const [displayType, setDisplayType] = useState<"banner" | "popup">("banner");
  const [tts, setTts] = useState(true);
  const [durationSec, setDurationSec] = useState(20);
  const [sending, setSending] = useState(false);

  const [tplOpen, setTplOpen] = useState(false);
  const [tplEmoji, setTplEmoji] = useState("🍽️");
  const [tplText, setTplText] = useState("");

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
      });
      setText("");
      showAlert("Đã phát thông báo lên màn hình TV FPT Play 650!", { type: "success" });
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
      <div className="pipo-card">
        <h2 className="card-title">Gửi thông báo lên màn hình TV</h2>
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div>
            <label className="field-label" htmlFor="tv-msg-input">
              Nội dung tin nhắn
            </label>
            <textarea
              id="tv-msg-input"
              rows={2}
              className="pipo-textarea"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Ví dụ: 15 phút nữa tắt TV đi tắm nhé con!"
            />
          </div>

          <div className="grid-2">
            <button
              type="button"
              className={`chip ${displayType === "banner" ? "chip-active" : ""}`}
              style={{ justifyContent: "center", padding: "10px 12px" }}
              onClick={() => setDisplayType("banner")}
            >
              💬 Banner mép trên
            </button>
            <button
              type="button"
              className={`chip ${displayType === "popup" ? "chip-active" : ""}`}
              style={{ justifyContent: "center", padding: "10px 12px" }}
              onClick={() => setDisplayType("popup")}
            >
              📢 Popup bắt OK
            </button>
          </div>

          <div className="row-between">
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.82rem", fontWeight: 700 }}>
              <Volume2 size={16} color="var(--pipo-pink)" />
              Đọc to bằng giọng nói (TTS)
            </span>
            <button
              type="button"
              className={`toggle ${tts ? "on" : ""}`}
              onClick={() => setTts((v) => !v)}
              aria-label="Bật tắt TTS"
            />
          </div>

          {displayType === "banner" ? (
            <div className="row-between">
              <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-muted)" }}>
                Thời gian hiện Banner
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                {[10, 20, 30].map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={`btn btn-sm ${durationSec === s ? "btn-dark" : "btn-ghost"}`}
                    onClick={() => setDurationSec(s)}
                  >
                    {s}s
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          <button type="button" className="btn btn-pink" disabled={sending} onClick={() => void handleSend()}>
            <Send size={15} />
            {sending ? "Đang gửi..." : "Gửi lên TV ngay"}
          </button>
        </div>
      </div>

      {/* Quick Templates */}
      <div className="pipo-card">
        <div className="card-title">
          <span>Mẫu tin nhắn 1 chạm</span>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setTplOpen(true)}>
            <Plus size={14} /> Thêm mẫu
          </button>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {templates.map((t) => (
            <div key={t.id} style={{ display: "inline-flex", alignItems: "center", gap: 2 }}>
              <button type="button" className="chip" onClick={() => setText(t.text)}>
                {t.emoji} {t.text}
              </button>
              <button
                type="button"
                aria-label="Xóa mẫu"
                onClick={() => void handleDeleteTemplate(t.id)}
                style={{
                  border: "none",
                  background: "transparent",
                  color: "var(--text-muted)",
                  cursor: "pointer",
                  padding: 4,
                }}
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* History */}
      <div className="pipo-card">
        <h2 className="card-title">Lịch sử & Biên nhận đã đọc</h2>
        {messages.length === 0 ? (
          <p className="onboard-hint">Chưa có tin nhắn nào được gửi.</p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {messages.map((m) => (
              <div key={m.id} className="list-item">
                <div className="row-between">
                  <span className={`badge ${m.display_type === "popup" ? "badge-pink" : "badge-blue"}`}>
                    {m.display_type === "popup" ? "Popup OK" : `Banner ${m.duration_sec}s`}
                  </span>
                  <span style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 600 }}>
                    {m.created_at.slice(11, 16)}
                  </span>
                </div>
                <div style={{ fontSize: "0.84rem", fontWeight: 700 }}>{m.text}</div>
                <div
                  style={{
                    fontSize: "0.74rem",
                    fontWeight: 700,
                    color: m.status === "acked" ? "var(--pipo-green)" : "var(--text-muted)",
                  }}
                >
                  {m.status === "acked"
                    ? `✅ ${m.acked_by ?? "Bé"} đã bấm OK lúc ${m.acked_at?.slice(11, 16) ?? ""}`
                    : m.display_type === "popup"
                      ? "⏳ Đang chờ bé bấm OK..."
                      : "📺 Đã gửi lên TV"}
                </div>
              </div>
            ))}
          </div>
        )}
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
