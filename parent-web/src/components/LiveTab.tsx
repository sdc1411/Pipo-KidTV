import { useState } from "react";
import { Bell, Check, Flame, Lock, Plus, Power, ShieldCheck, Star, Tv, Users, X } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type { ChildProfile, LiveState, OvertimeRequest } from "../types";
import { Modal } from "./Modal";
import { NumberInput } from "./NumberInput";

interface LiveTabProps {
  live: LiveState;
  profiles: ChildProfile[];
  pendingRequests: OvertimeRequest[];
  onRefresh: () => void;
  onOpenProfiles?: () => void;
}

const MODE_LABELS: Record<string, string> = {
  lock: "Đang khóa",
  quiz: "Làm bài tập",
  watch: "Đang xem TV",
  timeout: "Hết giờ",
  bedtime: "Giờ đi ngủ",
  adult: "Không giới hạn",
};

export function LiveTab({ live, profiles, pendingRequests, onRefresh, onOpenProfiles }: LiveTabProps) {
  const { showAlert } = useAlert();
  const [customMinutesMap, setCustomMinutesMap] = useState<Record<string, number>>({});
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addChildId, setAddChildId] = useState(profiles[0]?.id ?? "");
  const [addMinutesVal, setAddMinutesVal] = useState(15);

  const activeProfile = profiles.find((p) => p.id === live.active_child_id) ?? profiles[0];
  const sessionMinLeft = Math.max(0, Math.round((live.session_remaining_sec || 0) / 60));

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
        await api.lockTv();
        showAlert("Đã gửi lệnh khóa FPT Play 650!", { type: "success" });
      } else if (action === "adult") {
        const next = !live.adult_mode;
        await api.setAdultMode(next, 120);
        showAlert(next ? "Đã bật Chế độ Bố Mẹ (120 phút)." : "Đã tắt Chế độ Bố Mẹ.", {
          type: "success",
        });
      } else {
        await api.standbyTv();
        showAlert("Đã gửi lệnh đưa TV về Standby (HDMI-CEC).", { type: "info" });
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi điều khiển TV", { type: "error" });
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
      {/* Hero Live Status Card */}
      <div className="pipo-card pipo-card-hero">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div className="row-left">
            <div
              style={{
                width: 46,
                height: 46,
                borderRadius: 15,
                background: activeProfile?.bg_soft ?? "#FCE7F3",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: "1.55rem",
                flexShrink: 0,
              }}
            >
              {live.adult_mode ? "👨‍👩‍👧" : (activeProfile?.avatar ?? "📺")}
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span style={{ fontSize: "0.96rem", fontWeight: 900, color: "var(--text-strong)" }}>
                  {live.adult_mode
                    ? "Chế độ Bố Mẹ"
                    : (live.active_child_name ?? activeProfile?.name ?? "FPT Play 650")}
                </span>
                <span className={`badge ${live.adult_mode ? "badge-blue" : live.mode === "watch" ? "badge-green" : "badge-muted"}`}>
                  {MODE_LABELS[live.mode] ?? live.mode}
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
                {live.adult_mode ? "Tự khóa sau khi hết phiên" : (live.active_app_label || "Chưa mở ứng dụng")}
              </div>
            </div>
          </div>
          <div style={{ textAlign: "right", flexShrink: 0 }}>
            <div
              style={{
                fontSize: "1.32rem",
                fontWeight: 900,
                lineHeight: 1,
                color: live.adult_mode
                  ? "var(--pipo-blue)"
                  : sessionMinLeft <= 5
                    ? "var(--pipo-orange)"
                    : "var(--pipo-green)",
              }}
            >
              {live.adult_mode ? "∞" : `${sessionMinLeft}p`}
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

      {/* Pending Overtime Requests (hidden cleanly when empty) */}
      {pendingRequests.map((req) => {
        const curVal = customMinutesMap[req.id] ?? 5;
        return (
          <div key={req.id} className="ot-card">
            <div className="row-between" style={{ marginBottom: 7 }}>
              <span className="badge badge-orange">
                <Bell size={11} /> Yêu cầu xin thêm giờ
              </span>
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
              setAddChildId(live.active_child_id || profiles[0]?.id || "");
              setAddMinutesVal(15);
              setAddModalOpen(true);
            }}
          >
            <Plus size={17} />
            <span>Cộng phút</span>
          </button>
          <button
            type="button"
            className={`qa-btn adult ${live.adult_mode ? "is-on" : ""}`}
            onClick={() => void runQuickAction("adult")}
          >
            <ShieldCheck size={17} />
            <span>{live.adult_mode ? "Tắt Adult" : "Bố Mẹ"}</span>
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
                      <span style={{ fontSize: "1.3rem", flexShrink: 0 }}>{p.avatar}</span>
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
