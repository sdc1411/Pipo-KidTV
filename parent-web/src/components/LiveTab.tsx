import { useState } from "react";
import { Check, Clock, Lock, Plus, Power, ShieldCheck, Tv, X } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import type { ChildProfile, LiveState, OvertimeRequest } from "../types";
import { Modal } from "./Modal";

interface LiveTabProps {
  live: LiveState;
  profiles: ChildProfile[];
  pendingRequests: OvertimeRequest[];
  onRefresh: () => void;
}

const MODE_LABELS: Record<string, string> = {
  lock: "Đang khóa",
  quiz: "Đang làm bài tập",
  watch: "Đang xem TV",
  timeout: "Hết giờ",
  bedtime: "Giờ đi ngủ",
  adult: "Chế độ Bố Mẹ",
};

export function LiveTab({ live, profiles, pendingRequests, onRefresh }: LiveTabProps) {
  const { showAlert } = useAlert();
  const [customMinutesMap, setCustomMinutesMap] = useState<Record<string, string>>({});
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addChildId, setAddChildId] = useState(profiles[0]?.id ?? "");
  const [addMinutesVal, setAddMinutesVal] = useState("15");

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
    const raw = customMinutesMap[req.id] ?? "5";
    const mins = parseInt(raw, 10);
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
    const mins = parseInt(addMinutesVal, 10);
    if (!targetId || Number.isNaN(mins) || mins < 1 || mins > 240) {
      showAlert("Chọn bé và nhập số phút từ 1 đến 240.", { type: "warning" });
      return;
    }
    try {
      await api.addMinutes(targetId, mins);
      showAlert(`Đã cộng thêm +${mins} phút lên TV!`, { type: "success" });
      setAddModalOpen(false);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi cộng phút", { type: "error" });
    }
  };

  return (
    <>
      {/* Live Status Card */}
      <div className="pipo-card pipo-card-lg">
        <div className="row-between" style={{ marginBottom: 14 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12, minWidth: 0 }}>
            <div
              style={{
                width: 48,
                height: 48,
                borderRadius: 16,
                background: activeProfile?.bg_soft ?? "#FCE7F3",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: "1.6rem",
                flexShrink: 0,
              }}
            >
              {live.adult_mode ? "👨‍👩‍👧" : (activeProfile?.avatar ?? "📺")}
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: "0.74rem", fontWeight: 600, color: "var(--text-muted)" }}>
                {MODE_LABELS[live.mode] ?? live.mode}
              </div>
              <div style={{ fontSize: "1rem", fontWeight: 900 }}>
                {live.adult_mode
                  ? "Chế độ Bố Mẹ"
                  : (live.active_child_name ?? activeProfile?.name ?? "FPT Play 650")}
              </div>
            </div>
          </div>
          <span className={`badge ${live.online ? "badge-green" : "badge-muted"}`}>
            <Tv size={12} />
            {live.online ? "Online" : "Offline"}
          </span>
        </div>

        <div className="row-between" style={{ fontSize: "0.8rem", fontWeight: 700, marginBottom: 8 }}>
          <span style={{ color: "var(--text-muted)" }}>Ứng dụng: {live.active_app_label || "—"}</span>
          <span style={{ color: sessionMinLeft <= 5 ? "var(--pipo-orange)" : "var(--pipo-green)" }}>
            <Clock size={12} style={{ verticalAlign: "-1px", marginRight: 4 }} />
            Còn {sessionMinLeft} phút
          </span>
        </div>

        {activeProfile ? (
          <>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(
                    100,
                    Math.round((activeProfile.today_used_min / Math.max(1, activeProfile.today_limit_min)) * 100),
                  )}%`,
                  background:
                    activeProfile.today_remaining_min <= 5 ? "var(--pipo-orange)" : "var(--pipo-green)",
                }}
              />
            </div>
            <div
              className="row-between"
              style={{ marginTop: 8, fontSize: "0.75rem", color: "var(--text-muted)", fontWeight: 600 }}
            >
              <span>
                Hôm nay: {activeProfile.today_used_min}/{activeProfile.today_limit_min} phút
              </span>
              <span>
                ⭐ {activeProfile.stars} • 🔥 {activeProfile.streak} ngày
              </span>
            </div>
          </>
        ) : null}
      </div>

      {/* Pending Overtime Requests */}
      {pendingRequests.length === 0 ? (
        <div
          className="pipo-card"
          style={{
            background: "#F0FDF4",
            borderColor: "#BBF7D0",
            padding: "14px 18px",
            fontSize: "0.82rem",
            fontWeight: 700,
            color: "#166534",
          }}
        >
          Chưa có yêu cầu xin thêm giờ nào đang chờ duyệt.
        </div>
      ) : (
        pendingRequests.map((req) => (
          <div
            key={req.id}
            className="pipo-card"
            style={{ background: "#FFF7ED", border: "2px solid rgba(249,115,22,0.35)" }}
          >
            <div className="row-between" style={{ marginBottom: 8 }}>
              <span className="badge badge-orange">🙏 Xin thêm giờ</span>
              <span style={{ fontSize: "0.74rem", fontWeight: 700, color: "#9A3412" }}>
                {req.created_at.slice(11, 16)}
              </span>
            </div>
            <div style={{ fontSize: "0.95rem", fontWeight: 900 }}>
              {req.child_name ?? req.child_id}{" "}
              <span style={{ color: "var(--pipo-pink)" }}>+{req.requested_minutes} phút</span>
            </div>
            <p style={{ margin: "4px 0 12px", fontSize: "0.8rem", color: "var(--text-muted)" }}>
              Lý do: “{req.reason || "Không ghi lý do"}”
            </p>

            <div className="grid-2" style={{ marginBottom: 10 }}>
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
                paddingTop: 10,
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}
            >
              <label className="field-label" htmlFor={`custom-min-${req.id}`} style={{ margin: 0, color: "#9A3412" }}>
                Hoặc duyệt số phút tùy chỉnh:
              </label>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  id={`custom-min-${req.id}`}
                  type="number"
                  min={1}
                  max={180}
                  className="pipo-input"
                  style={{ flex: 1, minWidth: 0, background: "#FFFFFF" }}
                  value={customMinutesMap[req.id] ?? "5"}
                  onChange={(e) =>
                    setCustomMinutesMap((prev) => ({ ...prev, [req.id]: e.target.value }))
                  }
                  placeholder="Nhập số phút"
                />
                <span style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--text-muted)" }}>
                  phút
                </span>
                <button
                  type="button"
                  className="btn btn-sm btn-dark"
                  onClick={() => handleCustomApprove(req)}
                >
                  Duyệt
                </button>
              </div>
            </div>
          </div>
        ))
      )}

      {/* 4 Quick Emergency Actions */}
      <div className="pipo-card">
        <h2 className="card-title">Thao tác khẩn cấp</h2>
        <div className="grid-2">
          <button
            type="button"
            className="quick-action-tile"
            style={{ background: "#FFF1F2", borderColor: "#FECDD3" }}
            onClick={() => void runQuickAction("lock")}
          >
            <Lock size={20} color="#BE123C" />
            <span style={{ fontSize: "0.84rem", fontWeight: 800, color: "#BE123C" }}>
              Khóa TV ngay
            </span>
          </button>
          <button
            type="button"
            className="quick-action-tile"
            style={{ background: "#F0FDF4", borderColor: "#BBF7D0" }}
            onClick={() => {
              setAddChildId(live.active_child_id || profiles[0]?.id || "");
              setAddMinutesVal("15");
              setAddModalOpen(true);
            }}
          >
            <Plus size={20} color="#15803D" />
            <span style={{ fontSize: "0.84rem", fontWeight: 800, color: "#15803D" }}>
              Cộng phút nhanh
            </span>
          </button>
          <button
            type="button"
            className="quick-action-tile"
            style={{ background: "#F0F9FF", borderColor: "#BAE6FD" }}
            onClick={() => void runQuickAction("adult")}
          >
            <ShieldCheck size={20} color="#0369A1" />
            <span style={{ fontSize: "0.84rem", fontWeight: 800, color: "#0369A1" }}>
              {live.adult_mode ? "Tắt Adult Mode" : "Bật Adult Mode"}
            </span>
          </button>
          <button
            type="button"
            className="quick-action-tile"
            onClick={() => void runQuickAction("standby")}
          >
            <Power size={20} color="#334155" />
            <span style={{ fontSize: "0.84rem", fontWeight: 800, color: "#334155" }}>
              Standby TV
            </span>
          </button>
        </div>
      </div>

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
          <input
            id="add-min-val"
            type="number"
            min={1}
            max={240}
            className="pipo-input"
            value={addMinutesVal}
            onChange={(e) => setAddMinutesVal(e.target.value)}
          />
        </div>
      </Modal>
    </>
  );
}
