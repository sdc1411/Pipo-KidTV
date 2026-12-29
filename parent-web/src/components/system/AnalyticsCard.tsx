import { useState } from "react";
import { BarChart3, Send } from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import type { AnalyticsSummary } from "../../types";

interface AnalyticsCardProps {
  analytics: AnalyticsSummary | null;
  analyticsDays: number;
  analyticsChildId: string;
  onAnalyticsFilterChange?: (days: number, childId: string) => void;
}

export function AnalyticsCard({
  analytics,
  analyticsDays,
  analyticsChildId,
  onAnalyticsFilterChange,
}: AnalyticsCardProps) {
  const { showAlert } = useAlert();
  const [sendingReport, setSendingReport] = useState(false);

  if (!analytics) return null;

  const maxDailyMin = Math.max(
    60,
    ...analytics.daily_series.flatMap((d) => Object.values(d.by_child)),
  );

  const handleSendDailyReportNow = async () => {
    setSendingReport(true);
    try {
      await api.sendDailyReport();
      showAlert("Đã gửi báo cáo tổng kết hôm nay tới Telegram / Zalo / Web Push!", {
        type: "success",
      });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không gửi được báo cáo tổng kết", {
        type: "error",
      });
    } finally {
      setSendingReport(false);
    }
  };

  return (
    <div className="pipo-card">
      <div className="card-title" style={{ marginBottom: 8 }}>
        <span className="card-title-inline">
          <BarChart3 size={15} color="var(--text-muted)" />
          Báo cáo {analytics.days} ngày
        </span>
        <span className="badge badge-green">Đúng {analytics.accuracy_pct}%</span>
      </div>
      {onAnalyticsFilterChange ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 8 }}>
          <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
            {[7, 14, 30].map((d) => (
              <button
                key={d}
                type="button"
                className={`chip ${analyticsDays === d ? "chip-active" : ""}`}
                style={{ padding: "4px 9px", fontSize: "0.7rem" }}
                onClick={() => onAnalyticsFilterChange(d, analyticsChildId)}
              >
                {d} ngày
              </button>
            ))}
          </div>
          <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
            <button
              type="button"
              className={`chip ${analyticsChildId === "" ? "chip-active" : ""}`}
              style={{ padding: "4px 9px", fontSize: "0.7rem" }}
              onClick={() => onAnalyticsFilterChange(analyticsDays, "")}
            >
              Tất cả
            </button>
            {analytics.profiles.map((p) => (
              <button
                key={p.id}
                type="button"
                className={`chip ${analyticsChildId === p.id ? "chip-active" : ""}`}
                style={{ padding: "4px 9px", fontSize: "0.7rem" }}
                onClick={() => onAnalyticsFilterChange(analyticsDays, p.id)}
              >
                {p.name}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: `repeat(${analytics.daily_series.length}, 1fr)`,
          gap: analytics.daily_series.length > 14 ? 2 : 6,
          alignItems: "end",
          height: 102,
          paddingTop: 8,
        }}
      >
        {analytics.daily_series.map((day, idx) => {
          const visibleProfiles = analyticsChildId
            ? analytics.profiles.filter((p) => p.id === analyticsChildId)
            : analytics.profiles;
          const showLabel =
            analytics.daily_series.length <= 10 ||
            idx === 0 ||
            idx === analytics.daily_series.length - 1 ||
            idx % 5 === 0;
          return (
            <div
              key={day.date}
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 4,
                height: "100%",
                justifyContent: "flex-end",
              }}
            >
              <div style={{ display: "flex", alignItems: "flex-end", gap: 2, height: 74 }}>
                {visibleProfiles.map((p) => {
                  const mins = day.by_child[p.id] ?? 0;
                  const h = mins > 0 ? Math.max(6, Math.round((mins / maxDailyMin) * 74)) : 3;
                  return (
                    <div
                      key={p.id}
                      title={`${p.name} (${day.date}): ${mins} phút`}
                      style={{
                        width: analytics.daily_series.length > 14 ? 4 : 7,
                        height: h,
                        borderRadius: "4px 4px 2px 2px",
                        background: mins > 0 ? p.color : "#E2E8F0",
                      }}
                    />
                  );
                })}
              </div>
              <span style={{ fontSize: "0.62rem", color: "var(--text-muted)", fontWeight: 700, minHeight: 12 }}>
                {showLabel ? day.date.slice(8) : ""}
              </span>
            </div>
          );
        })}
      </div>
      <div
        className="row-between"
        style={{
          marginTop: 8,
          paddingTop: 8,
          borderTop: "1px solid var(--divider)",
          fontSize: "0.71rem",
          flexWrap: "wrap",
          gap: 6,
        }}
      >
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {analytics.profiles.map((p) => (
            <span key={p.id} style={{ fontWeight: 700, color: "var(--text-muted)" }}>
              <span
                style={{
                  display: "inline-block",
                  width: 7,
                  height: 7,
                  borderRadius: 99,
                  background: p.color,
                  marginRight: 4,
                }}
              />
              {p.name}
            </span>
          ))}
        </div>
        <button
          type="button"
          className="btn btn-xs btn-ghost"
          disabled={sendingReport}
          onClick={() => void handleSendDailyReportNow()}
        >
          <Send size={12} /> {sendingReport ? "Đang gửi..." : "Gửi tổng kết ngay"}
        </button>
      </div>
      {analytics.weakest_topics.length > 0 ? (
        <div style={{ marginTop: 8, fontSize: "0.72rem", color: "var(--pipo-orange)", fontWeight: 700 }}>
          Hay sai:{" "}
          {analytics.weakest_topics
            .slice(0, 3)
            .map((t) => `${t.topic} (${t.wrong}/${t.total})`)
            .join(" · ")}
        </div>
      ) : null}
      {analytics.app_usage && analytics.app_usage.length > 0 ? (
        <div
          style={{
            marginTop: 8,
            paddingTop: 8,
            borderTop: "1px solid var(--divider)",
            display: "flex",
            flexDirection: "column",
            gap: 4,
          }}
        >
          <div style={{ fontSize: "0.71rem", fontWeight: 800, color: "var(--text-muted)" }}>
            Ứng dụng xem nhiều nhất
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {analytics.app_usage.slice(0, 5).map((appItem) => (
              <span key={appItem.package_name} className="badge badge-blue">
                {appItem.app_label}: {appItem.used_minutes}p
              </span>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
