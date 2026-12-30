import { useState } from "react";
import {
  AlertTriangle,
  Bell,
  Check,
  Flame,
  Gift,
  Lock,
  Plus,
  Power,
  ShieldCheck,
  Star,
  Tv,
  Users,
  X,
} from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type {
  ChildProfile,
  LiveState,
  ManagedDevice,
  OvertimeRequest,
  RewardsOverview,
} from "../types";
import { ChildAvatar } from "./ChildAvatar";
import { Modal } from "./Modal";
import { NumberInput } from "./NumberInput";
import { RewardsSection } from "./RewardsSection";

interface LiveTabProps {
  live: LiveState;
  devices?: ManagedDevice[];
  selectedDeviceId?: string;
  onSelectDevice?: (id: string) => void;
  profiles: ChildProfile[];
  pendingRequests: OvertimeRequest[];
  rewardsOverview?: RewardsOverview | null;
  isFamilyActive?: boolean;
  onRefresh: () => void;
  onOpenProfiles?: () => void;
}

const MODE_LABELS: Record<string, string> = {
  lock: "Đang khóa",
  quiz: "Làm bài tập",
  quiz_summary: "Xem điểm bài tập",
  reward_store: "Cửa hàng quà",
  watch: "Đang xem TV",
  timeout: "Hết giờ",
  bedtime: "Giờ đi ngủ",
  adult: "Không giới hạn",
};

export function LiveTab({
  live,
  devices = [],
  selectedDeviceId = "",
  onSelectDevice,
  profiles,
  pendingRequests,
  rewardsOverview = null,
  isFamilyActive = true,
  onRefresh,
  onOpenProfiles,
}: LiveTabProps) {
  const { showAlert } = useAlert();
  const [liveSubtab, setLiveSubtab] = useState<"control" | "rewards">("control");
  const [customMinutesMap, setCustomMinutesMap] = useState<Record<string, number>>({});
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addChildId, setAddChildId] = useState(profiles[0]?.id ?? "");
  const [addMinutesVal, setAddMinutesVal] = useState(15);

  const pendingRewardCount = (rewardsOverview?.redemptions ?? []).filter(
    (r) => r.status === "pending",
  ).length;

  const selectedDevice =
    devices.length > 0
      ? (devices.find((d) => d.id === selectedDeviceId) ?? devices[0])
      : undefined;
  const viewLive: LiveState = selectedDevice
    ? {
        ...live,
        online: selectedDevice.online,
        mode: selectedDevice.mode,
        active_child_id: selectedDevice.active_child_id,
        active_child_name: selectedDevice.active_child_name,
        active_app_package: selectedDevice.active_app_package,
        active_app_label: selectedDevice.active_app_label,
        session_remaining_sec: selectedDevice.session_remaining_sec,
        adult_mode: selectedDevice.adult_mode,
        adult_expires_at: selectedDevice.adult_expires_at,
        apk_version: selectedDevice.apk_version,
        accessibility_enabled: selectedDevice.accessibility_enabled,
        overlay_enabled: selectedDevice.overlay_enabled,
        usage_stats_enabled: selectedDevice.usage_stats_enabled,
      }
    : live;
  const targetDeviceId = devices.length > 1 ? selectedDevice?.id : undefined;
  const deviceLabel = selectedDevice?.name || "FPT Play 650";

  const activeProfile = profiles.find((p) => p.id === viewLive.active_child_id) ?? profiles[0];
  const sessionMinLeft = Math.max(0, Math.round((viewLive.session_remaining_sec || 0) / 60));

  const handleDecide = async (req: OvertimeRequest, decision: "approve" | "deny", customMins?: number) => {
    try {
      const res = await api.decideOvertime(
        req.id,
        decision,
        decision === "approve" ? (customMins ?? req.requested_minutes) : undefined,
      );
      if (decision === "approve") {
        const diffNote =
          res.approved_minutes !== req.requested_minutes
            ? ` (thay vì ${req.requested_minutes}p)`
            : "";
        showAlert(`Đã duyệt +${res.approved_minutes} phút${diffNote} cho ${req.child_name ?? "bé"}!`, {
          type: "success",
        });
      } else {
        showAlert("Đã từ chối yêu cầu xin thêm giờ.", { type: "warning" });
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi xử lý yêu cầu", { type: "error" });
    }
  };

  const handleCustomApprove = (req: OvertimeRequest) => {
    const mins = customMinutesMap[req.id] ?? 5;
    if (Number.isNaN(mins) || mins < 1 || mins > 180) {
      showAlert("Vui lòng nhập số phút từ 1 đến 180.", { type: "warning" });
      return;
    }
    void handleDecide(req, "approve", mins);
  };

  const runQuickAction = async (action: "lock" | "adult" | "standby") => {
    try {
      if (action === "lock") {
        await api.lockTv(targetDeviceId);
        showAlert(`Đã gửi lệnh khóa ${deviceLabel}!`, { type: "success" });
      } else if (action === "adult") {
        const next = !viewLive.adult_mode;
        await api.setAdultMode(next, 120, targetDeviceId);
        showAlert(next ? "Đã bật Chế độ Bố Mẹ (120 phút)." : "Đã tắt Chế độ Bố Mẹ.", {
          type: "success",
        });
      } else {
        await api.standbyTv(targetDeviceId);
        showAlert(`Đã gửi lệnh đưa ${deviceLabel} về Standby.`, { type: "info" });
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi điều khiển thiết bị", { type: "error" });
    }
  };

  const submitAddMinutes = async () => {
    const targetId = addChildId || profiles[0]?.id;
    if (!targetId || addMinutesVal < 1 || addMinutesVal > 240) {
      showAlert("Chọn bé và nhập số phút từ 1 đến 240.", { type: "warning" });
      return;
    }
    try {
      await api.addMinutes(targetId, addMinutesVal);
      showAlert(`Đã cộng thêm +${addMinutesVal} phút lên TV!`, { type: "success" });
      setAddModalOpen(false);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi cộng phút", { type: "error" });
    }
  };

  const heroPct = activeProfile
    ? Math.min(100, Math.round((activeProfile.today_used_min / Math.max(1, activeProfile.today_limit_min)) * 100))
    : 0;

  return (
    <>
      {/* Live inner sub-tabs: keep bottom nav at 5 tabs */}
      <div
        role="tablist"
        aria-label="Mục con trong tab Live"
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
          gap: 4,
          padding: 4,
          background: "var(--readonly-bg)",
          borderRadius: 14,
          border: "1px solid var(--border)",
          marginBottom: 12,
        }}
      >
        <button
          type="button"
          role="tab"
          aria-selected={liveSubtab === "control"}
          onClick={() => setLiveSubtab("control")}
          style={{
            padding: "8px 10px",
            borderRadius: 10,
            border: "none",
            fontSize: "0.78rem",
            fontWeight: 800,
            cursor: "pointer",
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
            background: liveSubtab === "control" ? "var(--surface)" : "transparent",
            color: liveSubtab === "control" ? "var(--pipo-pink)" : "var(--text-muted)",
            boxShadow: liveSubtab === "control" ? "0 3px 10px rgba(15, 23, 42, 0.08)" : "none",
          }}
        >
          <Tv size={14} /> Điều khiển TV
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={liveSubtab === "rewards"}
          onClick={() => setLiveSubtab("rewards")}
          style={{
            padding: "8px 10px",
            borderRadius: 10,
            border: "none",
            fontSize: "0.78rem",
            fontWeight: 800,
            cursor: "pointer",
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 6,
            background: liveSubtab === "rewards" ? "var(--surface)" : "transparent",
            color: liveSubtab === "rewards" ? "var(--pipo-pink)" : "var(--text-muted)",
            boxShadow: liveSubtab === "rewards" ? "0 3px 10px rgba(15, 23, 42, 0.08)" : "none",
          }}
        >
          <Gift size={14} /> Quà tặng &amp; Sao
          {pendingRewardCount > 0 ? (
            <span
              style={{
                background: "var(--pipo-pink)",
                color: "#FFFFFF",
                fontSize: "0.64rem",
                fontWeight: 900,
                minWidth: 18,
                height: 18,
                borderRadius: 999,
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                padding: "0 5px",
              }}
            >
              {pendingRewardCount}
            </span>
          ) : null}
        </button>
      </div>

      {liveSubtab === "rewards" ? (
        <RewardsSection
          overview={rewardsOverview}
          profiles={profiles}
          isFamilyActive={isFamilyActive}
          onRefresh={onRefresh}
        />
      ) : (
        <>
      {pendingRewardCount > 0 ? (
        <button
          type="button"
          onClick={() => setLiveSubtab("rewards")}
          style={{
            width: "100%",
            textAlign: "left",
            background: "#FFFBEB",
            border: "1.5px solid #FCD34D",
            borderRadius: 16,
            padding: "10px 13px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            fontSize: "0.76rem",
            fontWeight: 800,
            color: "#92400E",
            cursor: "pointer",
            marginBottom: 12,
          }}
        >
          <span>🎁 Có {pendingRewardCount} yêu cầu đổi quà đang chờ Bố Mẹ trao</span>
          <span style={{ color: "var(--pipo-pink)", whiteSpace: "nowrap" }}>Xem ›</span>
        </button>
      ) : null}

      {/* Multi-device switcher */}
      {devices.length > 1 ? (
        <div className="scroll-x" role="tablist" aria-label="Chọn thiết bị">
          {devices.map((d) => {
            const active = selectedDevice?.id === d.id;
            const icon = d.device_type === "tv" ? "📺" : d.device_type === "tablet" ? "📲" : "📱";
            return (
              <button
                key={d.id}
                type="button"
                role="tab"
                aria-selected={active}
                className={`chip ${active ? "chip-active" : ""}`}
                onClick={() => onSelectDevice?.(d.id)}
              >
                <span
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: 99,
                    background: d.online ? "#22C55E" : "#94A3B8",
                    display: "inline-block",
                  }}
                />
                {icon} {d.name}
              </button>
            );
          })}
        </div>
      ) : null}

      {/* Hero Live Status Card */}
      <div className="pipo-card pipo-card-hero">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div className="row-left">
            {viewLive.adult_mode ? (
              <div
                style={{
                  width: 46,
                  height: 46,
                  borderRadius: 15,
                  background: "#E0F2FE",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: "1.55rem",
                  flexShrink: 0,
                }}
              >
                👨‍👩‍👧
              </div>
            ) : (
              <ChildAvatar
                emoji={activeProfile?.avatar ?? "📺"}
                avatarUrl={activeProfile?.avatar_url}
                bg={activeProfile?.bg_soft ?? "#FCE7F3"}
                size={46}
                radius={15}
                alt={activeProfile?.name ?? deviceLabel}
              />
            )}
            <div style={{ minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span style={{ fontSize: "0.96rem", fontWeight: 900, color: "var(--text-strong)" }}>
                  {viewLive.adult_mode
                    ? "Chế độ Bố Mẹ"
                    : (viewLive.active_child_name ?? activeProfile?.name ?? deviceLabel)}
                </span>
                <span className={`badge ${viewLive.adult_mode ? "badge-blue" : viewLive.mode === "watch" ? "badge-green" : "badge-muted"}`}>
                  {MODE_LABELS[viewLive.mode] ?? viewLive.mode}
                </span>
              </div>
              <div
                style={{
                  fontSize: "0.73rem",
                  fontWeight: 600,
                  color: "var(--text-muted)",
                  marginTop: 3,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                }}
              >
                <Tv size={13} />
                {viewLive.adult_mode ? "Tự khóa sau khi hết phiên" : (viewLive.active_app_label || "Chưa mở ứng dụng")}
              </div>
            </div>
          </div>
          <div style={{ textAlign: "right", flexShrink: 0 }}>
            <div
              style={{
                fontSize: "1.32rem",
                fontWeight: 900,
                lineHeight: 1,
                color: viewLive.adult_mode
                  ? "var(--pipo-blue)"
                  : sessionMinLeft <= 5
                    ? "var(--pipo-orange)"
                    : "var(--pipo-green)",
              }}
            >
              {viewLive.adult_mode ? "∞" : `${sessionMinLeft}p`}
            </div>
            <div style={{ fontSize: "0.64rem", fontWeight: 700, color: "var(--text-muted)", marginTop: 3 }}>
              còn lại
            </div>
          </div>
        </div>

        {activeProfile ? (
          <>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${heroPct}%`,
                  background: activeProfile.today_remaining_min <= 5 ? "var(--pipo-orange)" : "var(--pipo-green)",
                }}
              />
            </div>
            <div
              className="row-between"
              style={{ marginTop: 7, fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 700 }}
            >
              <span>
                Hôm nay: {activeProfile.today_used_min}/{activeProfile.today_limit_min} phút
              </span>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "#B45309" }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                  <Star size={12} fill="currentColor" /> {activeProfile.stars}
                </span>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                  <Flame size={12} /> {activeProfile.streak} ngày
                </span>
              </span>
            </div>
          </>
        ) : null}
      </div>

      {/* Guard Health Warning */}
      {viewLive.online && (viewLive.accessibility_enabled === false || viewLive.overlay_enabled === false) ? (
        <div
          role="alert"
          className="pipo-card"
          style={{
            background: "#FEF2F2",
            borderColor: "#FECACA",
            display: "flex",
            alignItems: "flex-start",
            gap: 10,
            padding: 13,
          }}
        >
          <AlertTriangle size={18} color="#DC2626" style={{ flexShrink: 0, marginTop: 1 }} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: "0.82rem", fontWeight: 900, color: "#991B1B" }}>
              Lớp bảo vệ trên {deviceLabel} đang bị tắt
            </div>
            <div style={{ fontSize: "0.73rem", color: "#B91C1C", marginTop: 2, lineHeight: 1.4 }}>
              Thiếu quyền:{" "}
              <strong>
                {[
                  viewLive.accessibility_enabled === false ? "Trợ năng (Accessibility)" : null,
                  viewLive.overlay_enabled === false ? "Lớp phủ màn hình (Overlay)" : null,
                ]
                  .filter(Boolean)
                  .join(", ")}
              </strong>
              . Hãy bật lại trong Cài đặt Box hoặc chạy lại <code>install_tv.ps1</code>.
            </div>
          </div>
        </div>
      ) : null}

      {/* Pending Overtime Requests (hidden cleanly when empty) */}
      {pendingRequests.map((req) => {
        const curVal = customMinutesMap[req.id] ?? 5;
        return (
          <div key={req.id} className="ot-card">
            <div className="row-between" style={{ marginBottom: 7 }}>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                <span className="badge badge-orange">
                  <Bell size={11} /> Yêu cầu xin thêm giờ
                </span>
                {req.device_name ? (
                  <span className="badge badge-blue">{req.device_name}</span>
                ) : null}
              </div>
              <span style={{ fontSize: "0.7rem", fontWeight: 700, color: "#9A3412" }}>
                {req.created_at.slice(11, 16)}
              </span>
            </div>
            <div style={{ fontSize: "0.92rem", fontWeight: 900, color: "var(--text-strong)" }}>
              {req.child_name ?? req.child_id}{" "}
              <span style={{ color: "var(--pipo-pink)" }}>+{req.requested_minutes} phút</span>
            </div>
            <p style={{ margin: "3px 0 11px", fontSize: "0.78rem", color: "var(--text-muted)" }}>
              “{req.reason || "Không ghi lý do"}”
            </p>

            <div className="grid-2" style={{ marginBottom: 9 }}>
              <button
                type="button"
                className="btn btn-sm btn-green"
                onClick={() => void handleDecide(req, "approve", req.requested_minutes)}
              >
                <Check size={14} />
                Duyệt +{req.requested_minutes}p
              </button>
              <button
                type="button"
                className="btn btn-sm btn-danger-soft"
                onClick={() => void handleDecide(req, "deny")}
              >
                <X size={14} />
                Từ chối
              </button>
            </div>

            <div
              style={{
                borderTop: "1px solid #FED7AA",
                paddingTop: 9,
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              <label className="sr-only" htmlFor={`custom-min-${req.id}`}>
                Hoặc duyệt số phút tùy chỉnh:
              </label>
              <div style={{ display: "flex", gap: 4 }}>
                {[5, 10, 15].map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={`chip ${curVal === m ? "chip-active" : ""}`}
                    style={{ padding: "5px 8px", fontSize: "0.7rem" }}
                    onClick={() => setCustomMinutesMap((prev) => ({ ...prev, [req.id]: m }))}
                  >
                    {m}p
                  </button>
                ))}
              </div>
              <NumberInput
                id={`custom-min-${req.id}`}
                min={1}
                max={180}
                fallback={5}
                className="pipo-input pipo-input-sm"
                style={{ flex: 1, minWidth: 48, textAlign: "center", background: "#FFFFFF" }}
                value={curVal}
                onChange={(n) => setCustomMinutesMap((prev) => ({ ...prev, [req.id]: n }))}
                placeholder="Phút"
              />
              <button
                type="button"
                className="btn btn-xs btn-dark"
                style={{ padding: "7px 11px" }}
                onClick={() => handleCustomApprove(req)}
              >
                Duyệt
              </button>
            </div>
          </div>
        );
      })}

      {/* 4 Compact Quick Emergency Actions */}
      <div className="pipo-card" style={{ padding: 14 }}>
        <h2 className="card-title" style={{ marginBottom: 9 }}>
          Thao tác nhanh
        </h2>
        <div className="grid-4">
          <button
            type="button"
            className="qa-btn lock"
            onClick={() => void runQuickAction("lock")}
          >
            <Lock size={17} />
            <span>Khóa TV</span>
          </button>
          <button
            type="button"
            className="qa-btn add"
            onClick={() => {
              setAddChildId(viewLive.active_child_id || profiles[0]?.id || "");
              setAddMinutesVal(15);
              setAddModalOpen(true);
            }}
          >
            <Plus size={17} />
            <span>Cộng phút</span>
          </button>
          <button
            type="button"
            className={`qa-btn adult ${viewLive.adult_mode ? "is-on" : ""}`}
            onClick={() => void runQuickAction("adult")}
          >
            <ShieldCheck size={17} />
            <span>{viewLive.adult_mode ? "Tắt Adult" : "Bố Mẹ"}</span>
          </button>
          <button
            type="button"
            className="qa-btn standby"
            onClick={() => void runQuickAction("standby")}
          >
            <Power size={17} />
            <span>Standby</span>
          </button>
        </div>
      </div>

      {/* Family Overview */}
      {profiles.length > 0 ? (
        <div className="pipo-card">
          <div className="card-title" style={{ marginBottom: 8 }}>
            <span className="card-title-inline">
              <Users size={15} color="var(--text-muted)" />
              Hôm nay của các bé
            </span>
            {onOpenProfiles ? (
              <button
                type="button"
                onClick={onOpenProfiles}
                style={{
                  border: "none",
                  background: "transparent",
                  color: "var(--pipo-pink)",
                  fontSize: "0.72rem",
                  fontWeight: 800,
                  cursor: "pointer",
                }}
              >
                Cấu hình ›
              </button>
            ) : null}
          </div>
          <div className="group-rows">
            {profiles.map((p) => {
              const pct = Math.min(100, Math.round((p.today_used_min / Math.max(1, p.today_limit_min)) * 100));
              return (
                <div
                  key={p.id}
                  className="row-item"
                  style={{ flexDirection: "column", alignItems: "stretch", gap: 6 }}
                >
                  <div className="row-between">
                    <div className="row-left">
                      <ChildAvatar
                        emoji={p.avatar}
                        avatarUrl={p.avatar_url}
                        bg={p.bg_soft || "#FCE7F3"}
                        size={32}
                        radius={999}
                        alt={p.name}
                      />
                      <div style={{ minWidth: 0 }}>
                        <div className="row-label">
                          {p.name}{" "}
                          <span style={{ color: "var(--text-muted)", fontWeight: 600, fontSize: "0.71rem" }}>
                            · {p.grade}
                          </span>
                        </div>
                        <div className="row-sub">
                          ⭐ {p.stars} sao · 🔥 {p.streak} ngày liên tiếp
                        </div>
                      </div>
                    </div>
                    <span style={{ fontSize: "0.78rem", fontWeight: 800, color: "var(--text-strong)", flexShrink: 0 }}>
                      {p.today_used_min}
                      <span style={{ color: "var(--text-muted)", fontWeight: 600 }}>/{p.today_limit_min}p</span>
                    </span>
                  </div>
                  <div className="progress-track" style={{ height: 5 }}>
                    <div className="progress-fill" style={{ width: `${pct}%`, background: p.color || "var(--pipo-pink)" }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
        </>
      )}

      {/* Add Bonus Minutes Modal */}
      <Modal
        open={addModalOpen}
        title="Cộng thêm phút cho bé"
        onClose={() => setAddModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAddModalOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-green" onClick={() => void submitAddMinutes()}>
              Cộng phút
            </button>
          </>
        }
      >
        <div>
          <label className="field-label" htmlFor="add-min-child">
            Chọn hồ sơ bé
          </label>
          <select
            id="add-min-child"
            className="pipo-select"
            value={addChildId}
            onChange={(e) => setAddChildId(e.target.value)}
          >
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.avatar} {p.name} ({p.grade})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="field-label" htmlFor="add-min-val">
            Số phút cộng thêm (1–240)
          </label>
          <NumberInput
            id="add-min-val"
            min={1}
            max={240}
            fallback={15}
            className="pipo-input"
            value={addMinutesVal}
            onChange={setAddMinutesVal}
          />
        </div>
      </Modal>
    </>
  );
}
