import { PackageCheck } from "lucide-react";
import type { FamilySummary } from "../../types";

interface QuotaCardProps {
  summary: FamilySummary;
}

function formatDateVi(iso: string | null): string {
  if (!iso) return "";
  const parts = iso.slice(0, 10).split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function QuotaCard({ summary }: QuotaCardProps) {
  const { family, limits, usage } = summary;
  const kidsPct = limits.unlimited_children
    ? 12
    : Math.min(100, Math.round((usage.children / Math.max(1, limits.max_children)) * 100));
  const devsPct = limits.unlimited_devices
    ? 12
    : Math.min(100, Math.round((usage.devices / Math.max(1, limits.max_devices)) * 100));
  const aiUnlimited = limits.ai_monthly_quota >= 999;
  const aiPct = aiUnlimited
    ? 10
    : Math.min(100, Math.round((usage.ai_used_month / Math.max(1, limits.ai_monthly_quota)) * 100));

  let statusBadgeClass = "badge-green";
  let statusText = "Vĩnh viễn";
  if (family.status === "suspended") {
    statusBadgeClass = "badge-pink";
    statusText = "Đang tạm khóa";
  } else if (family.status === "expired") {
    statusBadgeClass = "badge-pink";
    statusText = `Đã hết hạn${family.expires_at ? ` · ${formatDateVi(family.expires_at)}` : ""}`;
  } else if (family.expires_at) {
    statusBadgeClass = family.expiring_soon ? "badge-orange" : "badge-green";
    statusText = `Còn ${Math.max(0, family.days_left ?? 0)} ngày · ${formatDateVi(family.expires_at)}`;
  }

  return (
    <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-title" style={{ marginBottom: 0, flexWrap: "wrap" }}>
        <span className="card-title-inline">
          <PackageCheck size={15} color="var(--text-muted)" />
          Gói &amp; Hạn mức — {family.name}
        </span>
        <span className={`badge ${statusBadgeClass}`}>{statusText}</span>
      </div>

      <div className="quota-grid">
        <div className="mini-stat">
          <div className="row-between">
            <span className="mini-stat-label">Hồ sơ bé</span>
            <strong style={{ fontSize: "0.78rem", color: "var(--text-strong)" }}>
              {usage.children} / {limits.unlimited_children ? "∞" : limits.max_children}
            </strong>
          </div>
          <div className="progress-track" style={{ height: 6 }}>
            <div
              className="progress-fill"
              style={{
                width: `${kidsPct}%`,
                background: !limits.unlimited_children && usage.children >= limits.max_children ? "var(--pipo-orange)" : "var(--pipo-pink)",
              }}
            />
          </div>
        </div>

        <div className="mini-stat">
          <div className="row-between">
            <span className="mini-stat-label">Thiết bị</span>
            <strong style={{ fontSize: "0.78rem", color: "var(--text-strong)" }}>
              {usage.devices} / {limits.unlimited_devices ? "∞" : limits.max_devices}
            </strong>
          </div>
          <div className="progress-track" style={{ height: 6 }}>
            <div
              className="progress-fill"
              style={{
                width: `${devsPct}%`,
                background: !limits.unlimited_devices && usage.devices >= limits.max_devices ? "var(--pipo-orange)" : "var(--pipo-blue)",
              }}
            />
          </div>
        </div>

        <div className="mini-stat">
          <div className="row-between" style={{ gap: 4 }}>
            <span className="mini-stat-label">AI Pipo tháng</span>
            <strong style={{ fontSize: "0.78rem", color: "var(--text-strong)" }}>
              {usage.ai_used_month} / {aiUnlimited ? "∞" : limits.ai_monthly_quota}
            </strong>
          </div>
          <div className="progress-track" style={{ height: 6 }}>
            <div
              className="progress-fill"
              style={{
                width: `${aiPct}%`,
                background: !aiUnlimited && usage.ai_used_month >= limits.ai_monthly_quota ? "var(--pipo-pink)" : "var(--pipo-orange)",
              }}
            />
          </div>
          {usage.has_own_ai_key ? (
            <span className="badge badge-blue" style={{ alignSelf: "flex-start", fontSize: "0.62rem" }}>
              Có Key riêng (BYOK)
            </span>
          ) : null}
        </div>
      </div>
    </div>
  );
}
