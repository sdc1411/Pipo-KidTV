import { useState } from "react";
import { Check, Edit3, Gift, History, Plus, Star, Trash2, X } from "lucide-react";
import { useAlert } from "../contexts/AlertContext";
import { api } from "../lib/api";
import type { ChildBadge, ChildProfile, RewardItem, RewardsOverview, RewardType } from "../types";
import { ChildAvatar } from "./ChildAvatar";
import { ConfirmModal, Modal } from "./Modal";
import { NumberInput } from "./NumberInput";

interface RewardsSectionProps {
  overview: RewardsOverview | null;
  profiles: ChildProfile[];
  isFamilyActive?: boolean;
  onRefresh: () => void;
}

const STAR_PRESETS = [
  { label: "+10 ⭐ Dọn đồ chơi", delta: 10, reason: "Dọn đồ chơi gọn gàng", minus: false },
  { label: "+15 ⭐ Phụ việc nhà", delta: 15, reason: "Phụ bố mẹ việc nhà", minus: false },
  { label: "+20 ⭐ Đọc sách hay", delta: 20, reason: "Tự giác đọc sách", minus: false },
  { label: "−10 ⭐ Nhắc nhở", delta: -10, reason: "Nhắc nhở chưa ngoan", minus: true },
];

export function RewardsSection({ overview, profiles, isFamilyActive = true, onRefresh }: RewardsSectionProps) {
  const { showAlert } = useAlert();
  const [starChildId, setStarChildId] = useState(profiles[0]?.id ?? "");
  const [customDelta, setCustomDelta] = useState(5);
  const [customReason, setCustomReason] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const [itemModalOpen, setItemModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<RewardItem | null>(null);
  const [formIcon, setFormIcon] = useState("🧸");
  const [formTitle, setFormTitle] = useState("");
  const [formDesc, setFormDesc] = useState("");
  const [formCost, setFormCost] = useState(60);
  const [formType, setFormType] = useState<RewardType>("physical");
  const [formMinutes, setFormMinutes] = useState(15);
  const [formScope, setFormScope] = useState("");
  const [savingItem, setSavingItem] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<RewardItem | null>(null);
  const [expandedBadgesChildId, setExpandedBadgesChildId] = useState<string | null>(null);

  const items = overview?.items ?? [];
  const pendingRedemptions = (overview?.redemptions ?? []).filter((r) => r.status === "pending");
  const recentHandledRedemptions = (overview?.redemptions ?? [])
    .filter((r) => r.status !== "pending")
    .slice(0, 5);
  const starStats = overview?.star_stats ?? [];
  const transactions = overview?.transactions ?? [];
  const effectiveStarChildId = profiles.some((p) => p.id === starChildId)
    ? starChildId
    : (profiles[0]?.id ?? "");

  const findNextGoal = (childId: string, stars: number): RewardItem | undefined => {
    const eligible = items
      .filter((i) => i.enabled && (!i.child_id || i.child_id === childId))
      .sort((a, b) => a.star_cost - b.star_cost);
    return eligible.find((i) => i.star_cost > stars) ?? eligible[eligible.length - 1];
  };

  const openAddItem = () => {
    setEditingItem(null);
    setFormIcon("🧸");
    setFormTitle("");
    setFormDesc("");
    setFormCost(60);
    setFormType("physical");
    setFormMinutes(15);
    setFormScope("");
    setItemModalOpen(true);
  };

  const openEditItem = (item: RewardItem) => {
    setEditingItem(item);
    setFormIcon(item.icon || "🎁");
    setFormTitle(item.title);
    setFormDesc(item.description || "");
    setFormCost(item.star_cost);
    setFormType(item.reward_type);
    setFormMinutes(item.minutes_value || 15);
    setFormScope(item.child_id || "");
    setItemModalOpen(true);
  };

  const handleSaveItem = async () => {
    if (!formTitle.trim()) {
      showAlert("Vui lòng nhập tên món quà.", { type: "warning" });
      return;
    }
    if (formCost < 1) {
      showAlert("Giá đổi sao phải lớn hơn 0.", { type: "warning" });
      return;
    }
    if (formType === "tv_minutes" && formMinutes < 1) {
      showAlert("Quà cộng phút TV phải có số phút >= 1.", { type: "warning" });
      return;
    }
    setSavingItem(true);
    try {
      const payload = {
        title: formTitle.trim(),
        icon: formIcon.trim() || "🎁",
        description: formDesc.trim(),
        star_cost: formCost,
        reward_type: formType,
        minutes_value: formType === "tv_minutes" ? formMinutes : 0,
        child_id: formScope,
      };
      if (editingItem) {
        await api.updateRewardItem(editingItem.id, payload);
        showAlert(`Đã cập nhật món quà "${payload.title}"!`, { type: "success" });
      } else {
        await api.createRewardItem({ ...payload, enabled: true });
        showAlert(`Đã thêm món quà "${payload.title}" lên TV & điện thoại!`, { type: "success" });
      }
      setItemModalOpen(false);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không lưu được món quà", { type: "error" });
    } finally {
      setSavingItem(false);
    }
  };

  const handleToggleEnabled = async (item: RewardItem) => {
    setBusyId(item.id);
    try {
      await api.updateRewardItem(item.id, { enabled: !item.enabled });
      showAlert(item.enabled ? "Đã tạm ẩn món quà khỏi TV." : "Đã hiện món quà trên TV.", {
        type: "info",
      });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không cập nhật được trạng thái quà", {
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleDeleteItem = async () => {
    if (!deleteTarget) return;
    try {
      await api.deleteRewardItem(deleteTarget.id);
      setDeleteTarget(null);
      showAlert("Đã xóa món quà khỏi cửa hàng.", { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được món quà", { type: "error" });
    }
  };

  const handleDecide = async (id: string, decision: "fulfill" | "reject", title: string) => {
    setBusyId(id);
    try {
      const res = await api.decideRewardRedemption(id, decision);
      if (decision === "fulfill") {
        showAlert(`Đã xác nhận trao quà "${title}"!`, { type: "success" });
      } else {
        showAlert(`Đã hủy và hoàn +${res.refunded_stars} ⭐ về ví bé.`, { type: "info" });
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xử lý được yêu cầu đổi quà", {
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleAdjustStars = async (delta: number, reason: string) => {
    if (!effectiveStarChildId) {
      showAlert("Chưa có hồ sơ bé để điều chỉnh sao.", { type: "warning" });
      return;
    }
    if (!delta || Number.isNaN(delta)) {
      showAlert("Số sao phải khác 0.", { type: "warning" });
      return;
    }
    setBusyId("star_adj");
    try {
      const res = await api.adjustChildStars(effectiveStarChildId, delta, reason);
      const child = profiles.find((p) => p.id === effectiveStarChildId);
      const sign = res.delta > 0 ? "+" : "";
      showAlert(
        `${child?.name ?? "Bé"} ${sign}${res.delta} ⭐ (${reason || "Điều chỉnh thủ công"}). Tổng ví: ${res.stars} ⭐`,
        { type: "success" },
      );
      setCustomReason("");
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không điều chỉnh được sao", { type: "error" });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      {/* Block 0: Star stats per child */}
      <div className="pipo-card">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <span className="section-title" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Star size={15} color="#D97706" fill="#FDE68A" />
            Thống kê sao từng bé
          </span>
          <span className="badge badge-green">Không giới hạn/ngày</span>
        </div>
        {starStats.length === 0 ? (
          <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>Chưa có dữ liệu sao.</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {starStats.map((st) => {
              const goal = findNextGoal(st.child_id, st.stars);
              const pct = goal ? Math.min(100, Math.round((st.stars / Math.max(1, goal.star_cost)) * 100)) : 100;
              return (
                <div
                  key={st.child_id}
                  style={{
                    background: "var(--background)",
                    border: "1px solid var(--border)",
                    borderRadius: 16,
                    padding: "10px 12px",
                    display: "flex",
                    flexDirection: "column",
                    gap: 7,
                  }}
                >
                  <div className="row-between">
                    <div className="row-left">
                      <ChildAvatar
                        emoji={st.avatar}
                        avatarUrl={st.avatar_url}
                        bg={st.bg_soft || "#FCE7F3"}
                        size={36}
                        radius={999}
                        alt={st.name}
                      />
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: "0.84rem", fontWeight: 900, color: "var(--text-strong)" }}>
                          {st.name}{" "}
                          <span style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--text-muted)" }}>
                            · {st.grade}
                          </span>
                        </div>
                        <div style={{ fontSize: "0.69rem", fontWeight: 700, color: "var(--text-muted)", marginTop: 1 }}>
                          🔥 {st.streak} ngày · Đã kiếm{" "}
                          <span style={{ color: "var(--pipo-green)" }}>{st.total_earned}</span> · Đã đổi{" "}
                          <span style={{ color: "var(--pipo-pink)" }}>{st.total_spent}</span>
                        </div>
                      </div>
                    </div>
                    <span
                      style={{
                        background: "#FEF3C7",
                        color: "#92400E",
                        fontSize: "0.78rem",
                        fontWeight: 900,
                        padding: "4px 10px",
                        borderRadius: 999,
                        whiteSpace: "nowrap",
                      }}
                    >
                      ⭐ {st.stars}
                    </span>
                  </div>
                  {goal ? (
                    <div>
                      <div
                        className="row-between"
                        style={{ fontSize: "0.68rem", fontWeight: 700, color: "var(--text-muted)", marginBottom: 4 }}
                      >
                        <span>
                          Mục tiêu gần nhất: {goal.icon} {goal.title}
                        </span>
                        <span>
                          {st.stars}/{goal.star_cost} ⭐
                        </span>
                      </div>
                      <div className="progress-track" style={{ height: 6 }}>
                        <div
                          className="progress-fill"
                          style={{
                            width: `${pct}%`,
                            background: "linear-gradient(90deg, #F59E0B, #F97316)",
                          }}
                        />
                      </div>
                    </div>
                  ) : null}
                  {st.badges && st.badges.length > 0 ? (() => {
                    const badges: ChildBadge[] = st.badges;
                    const unlockedCount = st.badges_unlocked ?? badges.filter((b) => b.unlocked).length;
                    const expanded = expandedBadgesChildId === st.child_id;
                    return (
                      <div style={{ borderTop: "1px solid var(--divider)", paddingTop: 6 }}>
                        <div className="row-between" style={{ gap: 6, flexWrap: "wrap" }}>
                          <span style={{ fontSize: "0.7rem", fontWeight: 800, color: "var(--text-strong)" }}>
                            🏅 Huy hiệu {unlockedCount}/{badges.length}
                          </span>
                          <div style={{ display: "inline-flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
                            {badges.slice(0, 8).map((b) => (
                              <span
                                key={b.id}
                                title={`${b.title}: ${b.description} (${b.progress}/${b.target})`}
                                style={{
                                  fontSize: "0.85rem",
                                  opacity: b.unlocked ? 1 : 0.25,
                                  filter: b.unlocked ? "none" : "grayscale(100%)",
                                }}
                              >
                                {b.icon}
                              </span>
                            ))}
                            <button
                              type="button"
                              className="btn btn-xs btn-ghost"
                              style={{ padding: "2px 7px", fontSize: "0.66rem", marginLeft: 4 }}
                              onClick={() =>
                                setExpandedBadgesChildId((cur) =>
                                  cur === st.child_id ? null : st.child_id,
                                )
                              }
                            >
                              {expanded ? "Thu gọn" : "Xem"}
                            </button>
                          </div>
                        </div>
                        {expanded ? (
                          <div
                            style={{
                              display: "grid",
                              gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                              gap: 6,
                              marginTop: 8,
                            }}
                          >
                            {badges.map((b) => {
                              const bp = Math.min(100, Math.round((b.progress / Math.max(1, b.target)) * 100));
                              return (
                                <div
                                  key={b.id}
                                  style={{
                                    borderRadius: 12,
                                    padding: "7px 8px",
                                    background: b.unlocked ? "#FEFCE8" : "#F8FAFC",
                                    border: `1px solid ${b.unlocked ? "#FDE68A" : "var(--border)"}`,
                                    opacity: b.unlocked ? 1 : 0.72,
                                  }}
                                >
                                  <div style={{ fontSize: "0.74rem", fontWeight: 800, color: "var(--text-strong)" }}>
                                    {b.icon} {b.title}
                                  </div>
                                  <div style={{ fontSize: "0.64rem", color: "var(--text-muted)", marginTop: 1 }}>
                                    {b.description}
                                  </div>
                                  <div className="progress-track" style={{ height: 4, marginTop: 5 }}>
                                    <div
                                      className="progress-fill"
                                      style={{
                                        width: `${bp}%`,
                                        background: b.unlocked ? "var(--pipo-green)" : "#94A3B8",
                                      }}
                                    />
                                  </div>
                                  <div style={{ fontSize: "0.62rem", fontWeight: 700, color: b.unlocked ? "#166534" : "var(--text-muted)", marginTop: 2 }}>
                                    {b.unlocked ? "Đã đạt!" : `${b.progress}/${b.target}`}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        ) : null}
                      </div>
                    );
                  })() : null}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Block 1: Pending physical gift redemptions */}
      <div className="pipo-card">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <span className="section-title" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Gift size={15} color="var(--pipo-pink)" />
            Yêu cầu đổi quà chờ trao
          </span>
          <span className={`badge ${pendingRedemptions.length > 0 ? "badge-pink" : "badge-green"}`}>
            {pendingRedemptions.length} chờ
          </span>
        </div>
        {pendingRedemptions.length === 0 ? (
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
            Chưa có yêu cầu đổi quà nào đang chờ trao.
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
            {pendingRedemptions.map((r) => (
              <div
                key={r.id}
                style={{
                  background: "var(--background)",
                  border: "1px solid var(--border)",
                  borderRadius: 14,
                  padding: "10px 12px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                <div className="row-between">
                  <div className="row-left">
                    <span style={{ fontSize: "1.4rem", flexShrink: 0 }}>{r.reward_icon}</span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: "0.82rem", fontWeight: 900, color: "var(--text-strong)" }}>
                        {r.child_name ?? "Bé"} · {r.reward_title}
                      </div>
                      <div style={{ fontSize: "0.68rem", color: "var(--text-muted)" }}>
                        {r.device_name ? `${r.device_name} · ` : ""}
                        {r.created_at.slice(11, 16)} · Sao đã tạm giữ
                      </div>
                    </div>
                  </div>
                  <span className="badge" style={{ background: "#FEF3C7", color: "#92400E" }}>
                    ⭐ {r.star_cost}
                  </span>
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "1.15fr 1fr", gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-sm btn-green"
                    disabled={!isFamilyActive || busyId === r.id}
                    onClick={() => void handleDecide(r.id, "fulfill", r.reward_title)}
                  >
                    <Check size={14} /> Đã trao quà
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-danger-soft"
                    disabled={!isFamilyActive || busyId === r.id}
                    onClick={() => void handleDecide(r.id, "reject", r.reward_title)}
                  >
                    <X size={14} /> Hủy &amp; hoàn sao
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
        {recentHandledRedemptions.length > 0 ? (
          <div style={{ borderTop: "1px solid var(--divider)", marginTop: 10, paddingTop: 8, display: "flex", flexDirection: "column", gap: 5 }}>
            {recentHandledRedemptions.map((r) => (
              <div key={r.id} className="row-between" style={{ fontSize: "0.71rem", color: "var(--text-muted)", gap: 6 }}>
                <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {r.reward_icon} {r.child_name ?? "Bé"} · {r.reward_title}
                </span>
                <span className={`badge ${r.status === "fulfilled" ? "badge-green" : "badge-muted"}`} style={{ fontSize: "0.62rem" }}>
                  {r.status === "fulfilled" ? "Đã trao" : "Đã hủy"}
                  {r.decided_by_name ? ` bởi ${r.decided_by_name}` : ""}
                </span>
              </div>
            ))}
          </div>
        ) : null}
      </div>

      {/* Block 2: Quick manual star adjustment */}
      <div className="pipo-card">
        <div className="row-between" style={{ marginBottom: 8 }}>
          <span className="section-title">⭐ Thưởng / Trừ sao nhanh</span>
        </div>
        <select
          className="pipo-select"
          aria-label="Chọn bé nhận sao"
          value={effectiveStarChildId}
          onChange={(e) => setStarChildId(e.target.value)}
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.avatar} {p.name} ({p.grade} — đang có {p.stars} ⭐)
            </option>
          ))}
        </select>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 7, marginTop: 9 }}>
          {STAR_PRESETS.map((pr) => (
            <button
              key={pr.label}
              type="button"
              className={`btn btn-xs ${pr.minus ? "btn-danger-soft" : "btn-ghost"}`}
              style={{ justifyContent: "flex-start", padding: "8px 10px" }}
              disabled={busyId === "star_adj"}
              onClick={() => void handleAdjustStars(pr.delta, pr.reason)}
            >
              {pr.label}
            </button>
          ))}
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "74px minmax(0, 1fr) auto", gap: 7, marginTop: 9 }}>
          <input
            type="number"
            className="pipo-input"
            aria-label="Số sao tùy chỉnh"
            min={-1000}
            max={1000}
            value={customDelta}
            onChange={(e) => setCustomDelta(parseInt(e.target.value || "0", 10))}
          />
          <input
            type="text"
            className="pipo-input"
            placeholder="Lý do (vd: tự giác học bài)"
            value={customReason}
            onChange={(e) => setCustomReason(e.target.value)}
          />
          <button
            type="button"
            className="btn btn-sm btn-pink"
            disabled={busyId === "star_adj"}
            onClick={() => void handleAdjustStars(customDelta, customReason.trim() || "Điều chỉnh sao thủ công")}
          >
            Ghi
          </button>
        </div>
      </div>

      {/* Block 3: Reward Catalog CRUD */}
      <div className="pipo-card">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <span className="section-title">🛍️ Danh mục Cửa hàng quà</span>
          <button type="button" className="btn btn-xs btn-pink" onClick={openAddItem}>
            <Plus size={13} /> Thêm món quà
          </button>
        </div>
        {items.length === 0 ? (
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Chưa có món quà nào.</div>
        ) : (
          <div className="group-rows">
            {items.map((item) => {
              const scopeLabel = item.child_id
                ? `Chỉ ${profiles.find((p) => p.id === item.child_id)?.name ?? item.child_id}`
                : "Tất cả bé";
              return (
                <div key={item.id} className="row-item" style={{ gap: 8 }}>
                  <div className="row-left" style={{ minWidth: 0, flex: 1 }}>
                    <span style={{ fontSize: "1.35rem", flexShrink: 0 }}>{item.icon}</span>
                    <div style={{ minWidth: 0 }}>
                      <div className="row-label" style={{ opacity: item.enabled ? 1 : 0.5 }}>
                        {item.title}
                      </div>
                      <div className="row-sub">
                        ⭐ {item.star_cost} ·{" "}
                        {item.reward_type === "tv_minutes" ? `+${item.minutes_value}p TV` : "Quà ngoài đời"} ·{" "}
                        {scopeLabel}
                        {item.created_by_name ? ` · Tạo bởi ${item.created_by_name}` : ""}
                      </div>
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                    <button
                      type="button"
                      className="btn-icon"
                      aria-label={`Sửa ${item.title}`}
                      onClick={() => openEditItem(item)}
                    >
                      <Edit3 size={13} />
                    </button>
                    <button
                      type="button"
                      className="btn-icon"
                      aria-label={`Xóa ${item.title}`}
                      onClick={() => setDeleteTarget(item)}
                    >
                      <Trash2 size={13} />
                    </button>
                    <button
                      type="button"
                      className={`switch ${item.enabled ? "on" : ""}`}
                      aria-label={item.enabled ? `Ẩn ${item.title}` : `Hiện ${item.title}`}
                      disabled={busyId === item.id}
                      onClick={() => void handleToggleEnabled(item)}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Block 4: Recent star transactions */}
      <div className="pipo-card">
        <div className="row-between" style={{ marginBottom: 8 }}>
          <span className="section-title" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <History size={15} color="var(--text-muted)" />
            Biến động sao gần đây
          </span>
        </div>
        {transactions.length === 0 ? (
          <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>Chưa có giao dịch sao nào.</div>
        ) : (
          <div className="group-rows">
            {transactions.slice(0, 10).map((tx) => (
              <div key={tx.id} className="row-item">
                <div style={{ minWidth: 0 }}>
                  <div className="row-label" style={{ fontSize: "0.76rem" }}>
                    {tx.child_name ?? "Bé"} — {tx.reason}
                  </div>
                  <div className="row-sub" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <span>{tx.created_at.replace("T", " ").slice(0, 16)}</span>
                    {tx.actor_name ? (
                      <span className="badge badge-muted" style={{ fontSize: "0.61rem" }}>
                        {tx.actor_name}
                      </span>
                    ) : null}
                  </div>
                </div>
                <span
                  style={{
                    fontSize: "0.78rem",
                    fontWeight: 900,
                    color: tx.delta >= 0 ? "var(--pipo-green)" : "var(--pipo-pink)",
                    whiteSpace: "nowrap",
                    flexShrink: 0,
                  }}
                >
                  {tx.delta >= 0 ? "+" : ""}
                  {tx.delta} ⭐
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Add / Edit Reward Item Modal */}
      <Modal
        open={itemModalOpen}
        title={editingItem ? "Sửa món quà" : "Thêm món quà mới"}
        onClose={() => setItemModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setItemModalOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={savingItem}
              onClick={() => void handleSaveItem()}
            >
              {savingItem ? "Đang lưu..." : editingItem ? "Lưu thay đổi" : "Thêm lên TV"}
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label" htmlFor="rw-icon">
              Biểu tượng (emoji)
            </label>
            <input
              id="rw-icon"
              className="pipo-input"
              maxLength={8}
              value={formIcon}
              onChange={(e) => setFormIcon(e.target.value)}
            />
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="rw-cost">
              Giá đổi (⭐)
            </label>
            <NumberInput
              id="rw-cost"
              min={1}
              max={10000}
              fallback={50}
              className="pipo-input"
              value={formCost}
              onChange={setFormCost}
            />
          </div>
        </div>
        <div>
          <label className="field-label" htmlFor="rw-title">
            Tên món quà
          </label>
          <input
            id="rw-title"
            className="pipo-input"
            placeholder="Ví dụ: Gấu bông mini / Đi bơi cuối tuần"
            value={formTitle}
            onChange={(e) => setFormTitle(e.target.value)}
          />
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label" htmlFor="rw-type">
              Loại quà
            </label>
            <select
              id="rw-type"
              className="pipo-select"
              value={formType}
              onChange={(e) => setFormType(e.target.value as RewardType)}
            >
              <option value="physical">Quà ngoài đời (chờ trao)</option>
              <option value="tv_minutes">Cộng phút xem TV (tự động)</option>
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="rw-scope">
              Áp dụng cho
            </label>
            <select
              id="rw-scope"
              className="pipo-select"
              value={formScope}
              onChange={(e) => setFormScope(e.target.value)}
            >
              <option value="">Tất cả bé</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  Chỉ {p.name}
                </option>
              ))}
            </select>
          </div>
        </div>
        {formType === "tv_minutes" ? (
          <div>
            <label className="field-label" htmlFor="rw-mins">
              Số phút TV cộng thêm
            </label>
            <NumberInput
              id="rw-mins"
              min={1}
              max={240}
              fallback={15}
              className="pipo-input"
              value={formMinutes}
              onChange={setFormMinutes}
            />
          </div>
        ) : null}
        <div>
          <label className="field-label" htmlFor="rw-desc">
            Mô tả ngắn
          </label>
          <input
            id="rw-desc"
            className="pipo-input"
            placeholder="Hiển thị nhỏ bên dưới tên quà trên TV"
            value={formDesc}
            onChange={(e) => setFormDesc(e.target.value)}
          />
        </div>
      </Modal>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Xóa món quà?"
        message={`Bạn chắc chắn muốn xóa món quà "${deleteTarget?.title ?? ""}" khỏi cửa hàng?`}
        confirmLabel="Xóa món quà"
        onConfirm={() => void handleDeleteItem()}
        onCancel={() => setDeleteTarget(null)}
      />
    </>
  );
}
