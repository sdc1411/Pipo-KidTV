import { useCallback, useEffect, useState } from "react";
import { ScrollText } from "lucide-react";
import { api } from "../../lib/api";
import type { AuditActor, AuditItem } from "../../types";

interface AuditCardProps {
  refreshKey?: number;
}

const CATEGORIES: Array<{ key: string; label: string }> = [
  { key: "", label: "Tất cả" },
  { key: "overtime", label: "Xin giờ" },
  { key: "reward", label: "Quà & Sao" },
  { key: "message", label: "Tin nhắn TV" },
  { key: "control", label: "Điều khiển" },
  { key: "profile", label: "Hồ sơ" },
  { key: "member", label: "Thành viên" },
  { key: "ai", label: "AI" },
  { key: "settings", label: "Cài đặt" },
];

const CAT_LABEL: Record<string, string> = Object.fromEntries(
  CATEGORIES.filter((c) => c.key).map((c) => [c.key, c.label]),
);

export function AuditCard({ refreshKey = 0 }: AuditCardProps) {
  const [items, setItems] = useState<AuditItem[]>([]);
  const [actors, setActors] = useState<AuditActor[]>([]);
  const [actorFilter, setActorFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [hasMore, setHasMore] = useState(false);

  const load = useCallback(
    async (append: boolean, beforeCursor?: string) => {
      setLoading(true);
      try {
        const res = await api.listFamilyAudit({
          actor_user_id: actorFilter || undefined,
          category: categoryFilter || undefined,
          before: append ? beforeCursor : undefined,
          limit: 30,
        });
        setActors(res.actors ?? []);
        const nextItems = res.items ?? [];
        setHasMore(nextItems.length === 30);
        setItems((prev) => {
          if (!append) return nextItems;
          const seen = new Set(prev.map((x) => x.id));
          return [...prev, ...nextItems.filter((x) => !seen.has(x.id))];
        });
      } catch {
        if (!append) setItems([]);
      } finally {
        setLoading(false);
      }
    },
    [actorFilter, categoryFilter],
  );

  useEffect(() => {
    void load(false);
  }, [load, refreshKey]);

  return (
    <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="card-title" style={{ marginBottom: 0 }}>
        <span className="card-title-inline">
          <ScrollText size={15} color="var(--text-muted)" />
          Nhật ký hoạt động gia đình
        </span>
        <span className="badge badge-muted">{items.length} mục</span>
      </div>

      {/* Actor filters */}
      {actors.length > 0 ? (
        <div className="swipe-hint-row">
          <div className="scroll-x" style={{ paddingRight: 16 }}>
            <button
              type="button"
              className={`chip ${actorFilter === "" ? "chip-active" : ""}`}
              style={{ padding: "4px 9px", fontSize: "0.7rem" }}
              onClick={() => setActorFilter("")}
            >
              Mọi người
            </button>
            {actors.map((a) => (
              <button
                key={a.id}
                type="button"
                className={`chip ${actorFilter === a.id ? "chip-active" : ""}`}
                style={{ padding: "4px 9px", fontSize: "0.7rem" }}
                onClick={() => setActorFilter((cur) => (cur === a.id ? "" : a.id))}
              >
                {a.label}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* Category filters */}
      <div className="swipe-hint-row">
        <div className="scroll-x" style={{ paddingRight: 16 }}>
          {CATEGORIES.map((c) => (
            <button
              key={c.key || "all"}
              type="button"
              className={`chip ${categoryFilter === c.key ? "chip-active" : ""}`}
              style={{ padding: "4px 9px", fontSize: "0.7rem" }}
              onClick={() => setCategoryFilter(c.key)}
            >
              {c.label}
            </button>
          ))}
        </div>
      </div>

      {items.length === 0 ? (
        <div style={{ fontSize: "0.76rem", color: "var(--text-muted)", textAlign: "center", padding: "8px 0" }}>
          {loading ? "Đang tải nhật ký..." : "Chưa có hoạt động nào khớp bộ lọc."}
        </div>
      ) : (
        <div>
          {items.map((item) => (
            <div key={item.id} className="audit-row">
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontSize: "0.79rem", fontWeight: 700, color: "var(--text-strong)", lineHeight: 1.35 }}>
                  {item.summary}
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
                  <span style={{ fontSize: "0.68rem", color: "var(--text-muted)", fontWeight: 600 }}>
                    {item.created_at.replace("T", " ").slice(0, 16)}
                  </span>
                  <span className="badge badge-muted" style={{ fontSize: "0.63rem" }}>
                    {CAT_LABEL[item.category] ?? item.category}
                  </span>
                  {item.actor_kind === "bot" ? (
                    <span className="badge badge-blue" style={{ fontSize: "0.63rem" }}>Bot</span>
                  ) : null}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {hasMore ? (
        <button
          type="button"
          className="btn btn-xs btn-ghost"
          disabled={loading}
          onClick={() => {
            const last = items[items.length - 1];
            if (last) void load(true, last.created_at);
          }}
        >
          {loading ? "Đang tải..." : "Xem thêm nhật ký cũ hơn"}
        </button>
      ) : null}
    </div>
  );
}
