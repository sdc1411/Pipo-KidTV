import { useEffect, useState } from "react";
import { BarChart3, Bell, BookOpen, HelpCircle, MessageCircle, Send } from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import {
  getBrowserPushSubscription,
  isBrowserPushSupported,
  subscribeThisBrowser,
  unsubscribeThisBrowser,
} from "../../lib/push";
import type { SystemSettings } from "../../types";

interface ChannelsCardProps {
  draft: SystemSettings;
  settings: SystemSettings | null;
  tgTokenInput: string;
  zaloTokenInput: string;
  setTgTokenInput: (v: string) => void;
  setZaloTokenInput: (v: string) => void;
  patchDraft: (partial: Partial<SystemSettings>) => void;
  onSettingsSaved: (saved: SystemSettings) => void;
  onClearDirty: () => void;
  onRefresh: () => void;
  canManage?: boolean;
}

export function ChannelsCard({
  draft,
  settings,
  tgTokenInput,
  zaloTokenInput,
  setTgTokenInput,
  setZaloTokenInput,
  patchDraft,
  onSettingsSaved,
  onClearDirty,
  onRefresh,
  canManage = true,
}: ChannelsCardProps) {
  const { showAlert } = useAlert();
  const [zaloDiscovering, setZaloDiscovering] = useState(false);
  const [zaloHelpOpen, setZaloHelpOpen] = useState(false);
  const [tgHelpOpen, setTgHelpOpen] = useState(false);
  const [pushSubscribedHere, setPushSubscribedHere] = useState(false);
  const [pushBusy, setPushBusy] = useState(false);
  const [pushTesting, setPushTesting] = useState(false);
  const browserPushSupported = isBrowserPushSupported();

  useEffect(() => {
    if (!browserPushSupported) return;
    let active = true;
    void getBrowserPushSubscription()
      .then((sub) => {
        if (active) setPushSubscribedHere(Boolean(sub));
      })
      .catch(() => {
        if (active) setPushSubscribedHere(false);
      });
    return () => {
      active = false;
    };
  }, [browserPushSupported]);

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
        const existingRaw = draft.zalo_chat_ids ?? settings?.zalo_chat_ids ?? "";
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
        onSettingsSaved(saved);
        setZaloTokenInput("");
        onClearDirty();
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

  const handleToggleThisDevicePush = async () => {
    setPushBusy(true);
    try {
      if (pushSubscribedHere) {
        const endpoint = await unsubscribeThisBrowser();
        if (endpoint) {
          await api.unsubscribePush(endpoint);
        }
        setPushSubscribedHere(false);
        showAlert("Đã hủy nhận Web Push trên thiết bị này.", { type: "info" });
      } else {
        const { public_key } = await api.getVapidPublicKey();
        const sub = await subscribeThisBrowser(public_key);
        await api.subscribePush(sub);
        setPushSubscribedHere(true);
        patchDraft({ web_push_enabled: true });
        onClearDirty();
        showAlert("Đã bật nhận thông báo đẩy trên thiết bị này!", { type: "success" });
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không thể cập nhật Web Push", {
        type: "error",
      });
    } finally {
      setPushBusy(false);
    }
  };

  const handleTestWebPush = async () => {
    setPushTesting(true);
    try {
      const res = await api.testWebPush();
      showAlert(res.detail, { type: res.ok ? "success" : "warning" });
      if (res.removed > 0) onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Gửi thử Web Push thất bại", {
        type: "error",
      });
    } finally {
      setPushTesting(false);
    }
  };

  return (
    <div className="pipo-card">
      <h2 className="card-title" style={{ marginBottom: 4 }}>
        <span className="card-title-inline">
          <Bell size={15} color="var(--text-muted)" />
          Duyệt từ xa &amp; Thông báo
        </span>
      </h2>

      {/* Daily Summary Report Schedule */}
      <div className="channel-box">
        <div className="row-between">
          <div className="row-left">
            <span className="icon-sq orange">
              <BarChart3 size={15} />
            </span>
            <div style={{ minWidth: 0 }}>
              <div className="row-label">Tổng kết cuối ngày tự động</div>
              <div className="row-sub">
                {draft.daily_report_enabled
                  ? `● Gửi lúc ${draft.daily_report_time ?? "21:00"} mỗi tối`
                  : "Đang tắt"}
              </div>
            </div>
          </div>
          <button
            type="button"
            className={`toggle ${draft.daily_report_enabled ? "on" : ""}`}
            aria-label="Bật tắt tổng kết cuối ngày"
            disabled={!canManage}
            onClick={() =>
              patchDraft({ daily_report_enabled: !draft.daily_report_enabled })
            }
          />
        </div>
        {draft.daily_report_enabled ? (
          <div className="channel-body">
            <div className="row-between">
              <label className="row-sub" htmlFor="daily-report-time" style={{ fontWeight: 700 }}>
                Giờ gửi hàng ngày
              </label>
              <input
                id="daily-report-time"
                type="time"
                className="pipo-input pipo-input-sm"
                style={{ width: 120 }}
                value={draft.daily_report_time ?? "21:00"}
                onChange={(e) => patchDraft({ daily_report_time: e.target.value })}
              />
            </div>
          </div>
        ) : null}
      </div>

      {/* Zalo Bot (expanded by default for quick setup & ID discovery) */}
      <div className="channel-box">
        <div className="row-between">
          <div className="row-left">
            <span className="icon-sq blue">
              <MessageCircle size={15} />
            </span>
            <div style={{ minWidth: 0 }}>
              <div className="row-label">Zalo Bot</div>
              <div
                className="row-sub"
                style={{ color: draft.zalo_enabled ? "#166534" : "var(--text-muted)" }}
              >
                {draft.zalo_enabled ? "● Đang bật" : "Đang tắt"}
                {draft.zalo_token_set ? ` · ${draft.zalo_token_masked}` : ""}
              </div>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
            <button
              type="button"
              className="btn-icon"
              style={{ width: 28, height: 28, borderRadius: 999 }}
              aria-label="Hướng dẫn Zalo Bot"
              aria-expanded={zaloHelpOpen}
              onClick={() => setZaloHelpOpen((v) => !v)}
            >
              <HelpCircle size={14} />
            </button>
            <button
              type="button"
              className={`toggle ${draft.zalo_enabled ? "on" : ""}`}
              aria-label="Bật tắt Zalo Bot"
              disabled={!canManage}
              onClick={() => patchDraft({ zalo_enabled: !draft.zalo_enabled })}
            />
          </div>
        </div>
        <div className="channel-body">
          {zaloHelpOpen ? (
            <div className="tip-box" style={{ marginTop: 0, display: "flex", flexDirection: "column", gap: 4 }}>
              <strong>Hướng dẫn tự tạo Zalo Bot (3 bước):</strong>
              <span>1. Tạo Bot riêng trên Zalo Bot Platform và sao chép Bot Token dán vào ô bên dưới.</span>
              <span>2. Mở chat riêng với Bot (hoặc mời Bot vào nhóm chung Bố + Mẹ).</span>
              <span>3. Bấm <strong>Lấy ID</strong> rồi nhắn <em>hi</em> (hoặc <em>@tên_bot hi</em> trong nhóm) để tự nhận Chat ID &amp; lưu.</span>
            </div>
          ) : null}
          <input
            type="password"
            className="pipo-input pipo-input-sm"
            disabled={!canManage}
            value={zaloTokenInput}
            onChange={(e) => setZaloTokenInput(e.target.value)}
            placeholder={
              draft.zalo_token_set
                ? `Zalo Token (đang dùng ${draft.zalo_token_masked})`
                : "Dán Zalo Bot Token..."
            }
          />
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <input
              className="pipo-input pipo-input-sm"
              style={{ flex: 1, minWidth: 140 }}
              disabled={!canManage}
              value={draft.zalo_chat_ids}
              onChange={(e) => patchDraft({ zalo_chat_ids: e.target.value })}
              placeholder="Group / Chat ID"
            />
            <button
              type="button"
              className="btn btn-xs btn-ghost"
              disabled={!canManage || zaloDiscovering}
              onClick={() => void handleDiscoverZalo()}
            >
              {zaloDiscovering ? "Đang dò..." : "Lấy ID"}
            </button>
            <button
              type="button"
              className="btn btn-xs btn-ghost"
              aria-label="Test Zalo"
              disabled={!canManage}
              onClick={() => void handleTestZalo()}
            >
              <Send size={13} />
            </button>
          </div>
          <button
            type="button"
            className="btn btn-xs btn-ghost"
            style={{ alignSelf: "flex-start" }}
            onClick={() => setZaloHelpOpen((v) => !v)}
          >
            <BookOpen size={12} /> {zaloHelpOpen ? "Ẩn hướng dẫn Zalo Bot" : "Hướng dẫn tự tạo Zalo Bot (3 bước)"}
          </button>
        </div>
      </div>

      {/* Telegram Bot (collapsed when disabled) */}
      <div className="channel-box">
        <div className="row-between">
          <div className="row-left">
            <span className="icon-sq">
              <Send size={14} />
            </span>
            <div style={{ minWidth: 0 }}>
              <div className="row-label">Telegram Bot</div>
              <div
                className="row-sub"
                style={{ color: draft.telegram_enabled ? "#166534" : "var(--text-muted)" }}
              >
                {draft.telegram_enabled ? "● Đang bật" : "Đang tắt"}
                {draft.telegram_token_set ? ` · ${draft.telegram_token_masked}` : ""}
              </div>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
            <button
              type="button"
              className="btn-icon"
              style={{ width: 28, height: 28, borderRadius: 999 }}
              aria-label="Hướng dẫn Telegram Bot"
              aria-expanded={tgHelpOpen}
              onClick={() => setTgHelpOpen((v) => !v)}
            >
              <HelpCircle size={14} />
            </button>
            <button
              type="button"
              className={`toggle ${draft.telegram_enabled ? "on" : ""}`}
              aria-label="Bật tắt Telegram Bot"
              disabled={!canManage}
              onClick={() => patchDraft({ telegram_enabled: !draft.telegram_enabled })}
            />
          </div>
        </div>
        {draft.telegram_enabled || tgHelpOpen ? (
          <div className="channel-body">
            {tgHelpOpen ? (
              <div className="tip-box" style={{ marginTop: 0, display: "flex", flexDirection: "column", gap: 4 }}>
                <strong>Hướng dẫn tự tạo Telegram Bot (3 bước — 2 phút):</strong>
                <span>1. Mở Telegram, tìm <strong>@BotFather</strong> → gửi <code>/newbot</code> để nhận Bot Token riêng.</span>
                <span>2. Thêm Bot vào nhóm bố mẹ (hoặc chat riêng), lấy Chat ID bằng <strong>@userinfobot</strong>.</span>
                <span>3. Dán Token + Chat ID vào bên dưới, bật công tắc và bấm <strong>Test</strong>.</span>
              </div>
            ) : null}
            {draft.telegram_enabled ? (
              <>
                <input
                  type="password"
                  className="pipo-input pipo-input-sm"
                  disabled={!canManage}
                  value={tgTokenInput}
                  onChange={(e) => setTgTokenInput(e.target.value)}
                  placeholder={
                    draft.telegram_token_set
                      ? `Telegram Token (đang dùng ${draft.telegram_token_masked})`
                      : "Dán Telegram Bot Token..."
                  }
                />
                <div style={{ display: "flex", gap: 6 }}>
                  <input
                    className="pipo-input pipo-input-sm"
                    style={{ flex: 1, minWidth: 0 }}
                    disabled={!canManage}
                    value={draft.telegram_chat_ids}
                    onChange={(e) => patchDraft({ telegram_chat_ids: e.target.value })}
                    placeholder="Chat ID (cách nhau dấu phẩy)"
                  />
                  <button
                    type="button"
                    className="btn btn-xs btn-ghost"
                    disabled={!canManage}
                    onClick={() => void handleTestTelegram()}
                  >
                    <Send size={13} /> Test
                  </button>
                </div>
              </>
            ) : null}
          </div>
        ) : null}
      </div>

      {/* Web Push */}
      <div className="channel-box">
        <div className="row-between">
          <div className="row-left">
            <span className="icon-sq green">
              <Bell size={15} />
            </span>
            <div style={{ minWidth: 0 }}>
              <div className="row-label">Web Push</div>
              <div
                className="row-sub"
                style={{ color: draft.web_push_enabled ? "#166534" : "var(--text-muted)" }}
              >
                {draft.web_push_supported === false
                  ? "Server chưa cài pywebpush"
                  : `${draft.web_push_enabled ? "● Đang bật" : "Đang tắt"} · ${draft.web_push_subscribers} thiết bị`}
              </div>
            </div>
          </div>
          <button
            type="button"
            className={`toggle ${draft.web_push_enabled ? "on" : ""}`}
            aria-label="Bật tắt Web Push"
            disabled={draft.web_push_supported === false}
            onClick={() => patchDraft({ web_push_enabled: !draft.web_push_enabled })}
          />
        </div>
        {draft.web_push_supported !== false ? (
          <div className="channel-body">
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {browserPushSupported ? (
                <button
                  type="button"
                  className={`btn btn-xs ${pushSubscribedHere ? "btn-danger-soft" : "btn-ghost"}`}
                  disabled={pushBusy}
                  onClick={() => void handleToggleThisDevicePush()}
                >
                  {pushBusy
                    ? "Đang xử lý..."
                    : pushSubscribedHere
                      ? "Hủy máy này"
                      : "Bật trên máy này"}
                </button>
              ) : (
                <span style={{ fontSize: "0.7rem", color: "var(--text-muted)", flex: 1 }}>
                  Cần mở qua HTTPS / Cloudflare Tunnel để đăng ký nhận thông báo trên máy này.
                </span>
              )}
              <button
                type="button"
                className="btn btn-xs btn-ghost"
                aria-label="Test Web Push"
                disabled={pushTesting}
                onClick={() => void handleTestWebPush()}
              >
                <Send size={13} /> {pushTesting ? "Đang gửi..." : "Test"}
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
