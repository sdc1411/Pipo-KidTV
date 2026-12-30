import { useState } from "react";
import { Check, ChevronDown, ChevronUp, Link2, Rocket } from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import type { FamilySummary, SystemSettings } from "../../types";

interface OnboardingCardProps {
  summary: FamilySummary;
  settings: SystemSettings | null;
}

const STORAGE_KEY = "pipo_kidtv_onboarding_collapsed";

export function OnboardingCard({ summary, settings }: OnboardingCardProps) {
  const { showAlert } = useAlert();
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [sharing, setSharing] = useState(false);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(STORAGE_KEY, next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const step1Done = summary.usage.children >= 1;
  const step2Done = summary.usage.devices >= 1;
  const step3Done =
    summary.usage.members >= 2 ||
    Boolean(settings?.telegram_enabled) ||
    Boolean(settings?.zalo_enabled);
  const doneCount = [step1Done, step2Done, step3Done].filter(Boolean).length;

  const handleCopyApk = async () => {
    setSharing(true);
    try {
      const res = await api.createApkShareLink();
      const url = `${window.location.origin}${res.url_path}`;
      await navigator.clipboard?.writeText(url).catch(() => undefined);
      showAlert(`Đã sao chép link tải APK v${res.version_name} (15 phút)!`, { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Chưa có file APK trên server", {
        type: "warning",
      });
    } finally {
      setSharing(false);
    }
  };

  return (
    <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-title" style={{ marginBottom: 0 }}>
        <span className="card-title-inline">
          <Rocket size={15} color="var(--pipo-pink)" />
          Hướng dẫn bắt đầu nhanh ({doneCount}/3)
        </span>
        <button type="button" className="btn btn-xs btn-ghost" onClick={toggleCollapsed}>
          {collapsed ? <ChevronDown size={13} /> : <ChevronUp size={13} />}
          {collapsed ? "Mở rộng" : "Thu gọn"}
        </button>
      </div>

      {!collapsed ? (
        <div className="guide-steps">
          <div className="guide-step">
            <span className={`guide-step-num ${step1Done ? "done" : ""}`}>
              {step1Done ? <Check size={13} /> : "1"}
            </span>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: "0.8rem", fontWeight: 800, color: "var(--text-strong)" }}>
                Tạo hồ sơ bé{" "}
                <span className="badge badge-green" style={{ marginLeft: 4 }}>
                  {summary.usage.children} / {summary.limits.unlimited_children ? "∞" : summary.limits.max_children} bé
                </span>
              </div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: 2 }}>
                Vào tab <strong>Hồ sơ</strong> để thêm tên, lớp học và hạn mức giờ xem cho từng bé.
              </div>
            </div>
          </div>

          <div className="guide-step">
            <span className={`guide-step-num ${step2Done ? "done" : ""}`}>
              {step2Done ? <Check size={13} /> : "2"}
            </span>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: "0.8rem", fontWeight: 800, color: "var(--text-strong)" }}>
                Cài App APK lên Android TV / TV Box / Điện thoại bé
              </div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: 2 }}>
                Tải APK bên dưới mục <strong>Bảo mật &amp; Thiết bị</strong>, rồi bấm <strong>Mã 6 số</strong> để ghép nối nhanh.
              </div>
              {settings?.tv_apk_available ? (
                <button
                  type="button"
                  className="btn btn-xs btn-ghost"
                  style={{ marginTop: 7 }}
                  disabled={sharing}
                  onClick={() => void handleCopyApk()}
                >
                  <Link2 size={12} /> {sharing ? "Đang tạo..." : "Chép link tải APK (15p)"}
                </button>
              ) : null}
            </div>
          </div>

          <div className="guide-step">
            <span className={`guide-step-num ${step3Done ? "done" : ""}`}>
              {step3Done ? <Check size={13} /> : "3"}
            </span>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: "0.8rem", fontWeight: 800, color: "var(--text-strong)" }}>
                Mời Vợ/Chồng &amp; cài Bot thông báo riêng
              </div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: 2 }}>
                Thêm tài khoản thành viên bên dưới để biết rõ ai duyệt giờ/trao quà, rồi bật Bot Telegram hoặc Zalo riêng.
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
