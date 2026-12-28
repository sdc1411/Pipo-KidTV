import { useEffect, useState } from "react";
import { Pin, Plus, Save, Star, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import { ALL_GRADES } from "../constants/grades";
import type { ChildProfile, ExamPackSummary, Subject } from "../types";
import { ConfirmModal, Modal } from "./Modal";

interface ProfilesTabProps {
  profiles: ChildProfile[];
  subjects: Subject[];
  examPacks: ExamPackSummary[];
  onRefresh: () => void;
}

const DAYS_OPTIONS = [
  { label: "Hàng ngày", mask: 127 },
  { label: "T2–T6", mask: 31 },
  { label: "T7–CN", mask: 96 },
];

function formatDaysMask(mask: number): string {
  if (mask === 127) return "Hàng ngày";
  if (mask === 31) return "T2–T6";
  if (mask === 96) return "T7–CN";
  return `Tùy chỉnh (${mask})`;
}

export function ProfilesTab({ profiles, subjects, examPacks, onRefresh }: ProfilesTabProps) {
  const { showAlert } = useAlert();
  const [selectedId, setSelectedId] = useState(profiles[0]?.id ?? "");
  const profile = profiles.find((p) => p.id === selectedId) ?? profiles[0];

  const [draft, setDraft] = useState<ChildProfile | null>(profile ?? null);
  const [saving, setSaving] = useState(false);

  // Modals
  const [addProfOpen, setAddProfOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newGrade, setNewGrade] = useState("Lớp 1");
  const [newAvatar, setNewAvatar] = useState("🧒");

  const [addSchedOpen, setAddSchedOpen] = useState(false);
  const [schedLabel, setSchedLabel] = useState("");
  const [schedStart, setSchedStart] = useState("12:30");
  const [schedEnd, setSchedEnd] = useState("13:45");
  const [schedMask, setSchedMask] = useState(127);

  const [deleteTarget, setDeleteTarget] = useState<ChildProfile | null>(null);

  useEffect(() => {
    if (profile) {
      setSelectedId(profile.id);
      setDraft({
        ...profile,
        quiz_grades: [...(profile.quiz_grades?.length ? profile.quiz_grades : [profile.grade_group])],
        pinned_exam_packs: [...(profile.pinned_exam_packs ?? [])],
        subject_weights: { ...profile.subject_weights },
      });
    }
  }, [profile]);

  if (!draft || !profile) {
    return <div className="pipo-card">Chưa có hồ sơ bé nào.</div>;
  }

  const totalWeight = subjects.reduce((sum, s) => sum + (draft.subject_weights[s.id] || 0), 0);

  const saveProfile = async () => {
    setSaving(true);
    try {
      await api.updateProfile(draft.id, {
        name: draft.name,
        grade: draft.grade,
        grade_group: draft.grade_group,
        quiz_grades: draft.quiz_grades,
        avatar: draft.avatar,
        unlock_mode: draft.unlock_mode,
        require_quiz_to_unlock: draft.require_quiz_to_unlock,
        questions_to_unlock: draft.questions_to_unlock,
        session_duration_min: draft.session_duration_min,
        wrong_penalty_extra_q: draft.wrong_penalty_extra_q,
        wrong_lock_sec: draft.wrong_lock_sec,
        weekday_limit_min: draft.weekday_limit_min,
        weekend_limit_min: draft.weekend_limit_min,
        max_overtime_per_day: draft.max_overtime_per_day,
        allow_earn_by_quiz: draft.allow_earn_by_quiz,
        child_pin_enabled: draft.child_pin_enabled,
        child_pin: draft.child_pin,
        notify_on_unlock: draft.notify_on_unlock,
        star_reward_target: draft.star_reward_target,
        star_reward_min: draft.star_reward_min,
        subject_weights: draft.subject_weights,
        pinned_exam_packs: draft.pinned_exam_packs,
      });
      showAlert(`Đã lưu cấu hình hồ sơ ${draft.name}!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi lưu hồ sơ", { type: "error" });
    } finally {
      setSaving(false);
    }
  };

  const handleCreateProfile = async () => {
    if (!newName.trim()) {
      showAlert("Vui lòng nhập tên bé.", { type: "warning" });
      return;
    }
    try {
      const created = await api.createProfile({
        name: newName.trim(),
        grade: newGrade,
        grade_group: newGrade,
        quiz_grades: [newGrade],
        avatar: newAvatar,
      });
      setAddProfOpen(false);
      setNewName("");
      setSelectedId(created.id);
      showAlert(`Đã tạo hồ sơ ${created.name}!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tạo được hồ sơ", { type: "error" });
    }
  };

  const handleDeleteProfile = async () => {
    if (!deleteTarget) return;
    try {
      await api.deleteProfile(deleteTarget.id);
      setDeleteTarget(null);
      showAlert("Đã xóa hồ sơ bé.", { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được hồ sơ", { type: "error" });
    }
  };

  const handleAddSchedule = async () => {
    if (!schedLabel.trim()) {
      showAlert("Vui lòng nhập tên khung giờ cấm.", { type: "warning" });
      return;
    }
    try {
      await api.addSchedule(profile.id, {
        label: schedLabel.trim(),
        start_hhmm: schedStart,
        end_hhmm: schedEnd,
        days_mask: schedMask,
        enabled: true,
      });
      setSchedLabel("");
      setAddSchedOpen(false);
      showAlert("Đã thêm khung giờ cấm!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi thêm khung giờ", { type: "error" });
    }
  };

  const handleToggleApp = async (packageName: string, nextAllowed: boolean) => {
    try {
      await api.setAppRule(profile.id, packageName, nextAllowed);
      showAlert(nextAllowed ? "Đã cho phép ứng dụng." : "Đã chặn ứng dụng.", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không cập nhật được app", { type: "error" });
    }
  };

  const handleRedeemStars = async () => {
    try {
      const res = await api.redeemStars(profile.id);
      showAlert(`Đã đổi sao thưởng lấy +${res.minutes} phút cho ${profile.name}!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Chưa đủ sao", { type: "warning" });
    }
  };

  return (
    <>
      {/* Profile Selector */}
      <div className="scroll-x">
        {profiles.map((p) => (
          <button
            key={p.id}
            type="button"
            className={`chip ${p.id === profile.id ? "chip-active" : ""}`}
            onClick={() => setSelectedId(p.id)}
          >
            {p.avatar} {p.name} ({p.grade})
          </button>
        ))}
        <button
          type="button"
          className="chip"
          style={{ borderStyle: "dashed", borderColor: "var(--pipo-pink)", color: "var(--pipo-pink)" }}
          onClick={() => setAddProfOpen(true)}
        >
          <Plus size={14} /> Thêm bé
        </button>
      </div>

      {/* 1. Identity & Security */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="card-title" style={{ marginBottom: 0 }}>
          <span>1. Thông tin & Bảo mật hồ sơ</span>
          {profiles.length > 1 ? (
            <button
              type="button"
              className="btn btn-sm btn-danger-soft"
              onClick={() => setDeleteTarget(profile)}
            >
              <Trash2 size={13} />
            </button>
          ) : null}
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Tên gọi</label>
            <input
              className="pipo-input"
              value={draft.name}
              onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Avatar</label>
            <select
              className="pipo-select"
              value={draft.avatar}
              onChange={(e) => setDraft({ ...draft, avatar: e.target.value })}
            >
              <option value="👧">👧 Bé gái</option>
              <option value="👦">👦 Bé trai</option>
              <option value="🧒">🧒 Em nhỏ</option>
              <option value="🦊">🦊 Cáo nhỏ</option>
              <option value="🐼">🐼 Gấu trúc</option>
            </select>
          </div>
        </div>
        <div>
          <label className="field-label">Lớp học chính (mặc định bộ câu hỏi)</label>
          <select
            className="pipo-select"
            value={ALL_GRADES.includes(draft.grade_group as (typeof ALL_GRADES)[number]) ? draft.grade_group : "Lớp 4"}
            onChange={(e) => {
              const g = e.target.value;
              const nextGrades = draft.quiz_grades.includes(g)
                ? draft.quiz_grades
                : [g, ...draft.quiz_grades];
              setDraft({ ...draft, grade: g, grade_group: g, quiz_grades: nextGrades });
            }}
          >
            {ALL_GRADES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </div>

        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Bật PIN riêng của bé</span>
          <button
            type="button"
            className={`toggle ${draft.child_pin_enabled ? "on" : ""}`}
            onClick={() => setDraft({ ...draft, child_pin_enabled: !draft.child_pin_enabled })}
          />
        </div>
        {draft.child_pin_enabled ? (
          <input
            className="pipo-input"
            maxLength={6}
            placeholder="Nhập mã PIN riêng (4–6 số)"
            value={draft.child_pin}
            onChange={(e) => setDraft({ ...draft, child_pin: e.target.value })}
          />
        ) : null}

        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Báo về ĐT khi bé mở khóa TV</span>
          <button
            type="button"
            className={`toggle ${draft.notify_on_unlock ? "on" : ""}`}
            onClick={() => setDraft({ ...draft, notify_on_unlock: !draft.notify_on_unlock })}
          />
        </div>

        <div className="list-item" style={{ background: "#FEFCE8", borderColor: "#FDE68A" }}>
          <div className="row-between">
            <span style={{ fontSize: "0.8rem", fontWeight: 800, color: "#92400E" }}>
              <Star size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              Đang có {profile.stars} sao ({draft.star_reward_target}⭐ = +{draft.star_reward_min}p)
            </span>
            <button type="button" className="btn btn-sm btn-orange" onClick={() => void handleRedeemStars()}>
              Đổi sao
            </button>
          </div>
          <div className="grid-2">
            <div className="grid-item">
              <label className="field-label">Mốc sao cần đổi</label>
              <input
                type="number"
                min={10}
                max={500}
                className="pipo-input"
                value={draft.star_reward_target}
                onChange={(e) => setDraft({ ...draft, star_reward_target: Number(e.target.value) || 50 })}
              />
            </div>
            <div className="grid-item">
              <label className="field-label">Phút thưởng</label>
              <input
                type="number"
                min={5}
                max={120}
                className="pipo-input"
                value={draft.star_reward_min}
                onChange={(e) => setDraft({ ...draft, star_reward_min: Number(e.target.value) || 15 })}
              />
            </div>
          </div>
        </div>
      </div>

      {/* 2. Unlock Rules & Dynamic Subject Weights */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          2. Chế độ mở khóa & Bài tập
        </h2>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>
            Bắt buộc làm bài tập để mở TV
          </span>
          <button
            type="button"
            className={`toggle ${draft.require_quiz_to_unlock ? "on" : ""}`}
            onClick={() =>
              setDraft({ ...draft, require_quiz_to_unlock: !draft.require_quiz_to_unlock })
            }
            aria-label="Bật tắt bắt buộc làm bài tập"
          />
        </div>
        {!draft.require_quiz_to_unlock ? (
          <p className="onboard-hint" style={{ marginTop: -4 }}>
            Bé chọn hồ sơ là vào xem TV ngay (vẫn áp dụng hạn mức thời gian, khung giờ cấm & chặn ứng dụng).
          </p>
        ) : null}
        <div className="grid-2">
          <button
            type="button"
            className={`chip ${draft.unlock_mode === "session" ? "chip-active" : ""}`}
            style={{ justifyContent: "center", padding: "10px 8px" }}
            onClick={() => setDraft({ ...draft, unlock_mode: "session" })}
          >
            Theo từng phiên
          </button>
          <button
            type="button"
            className={`chip ${draft.unlock_mode === "daily" ? "chip-active" : ""}`}
            style={{ justifyContent: "center", padding: "10px 8px" }}
            onClick={() => setDraft({ ...draft, unlock_mode: "daily" })}
          >
            1 lần đầu ngày
          </button>
        </div>

        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Số câu cần đúng</label>
            <input
              type="number"
              min={1}
              max={20}
              className="pipo-input"
              value={draft.questions_to_unlock}
              onChange={(e) => setDraft({ ...draft, questions_to_unlock: Number(e.target.value) || 5 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Thời lượng phiên (phút)</label>
            <input
              type="number"
              min={5}
              max={240}
              className="pipo-input"
              value={draft.session_duration_min}
              onChange={(e) => setDraft({ ...draft, session_duration_min: Number(e.target.value) || 30 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Phạt chọn sai (+câu bù)</label>
            <input
              type="number"
              min={0}
              max={5}
              className="pipo-input"
              value={draft.wrong_penalty_extra_q}
              onChange={(e) => setDraft({ ...draft, wrong_penalty_extra_q: Number(e.target.value) })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Khóa phím khi sai (giây)</label>
            <input
              type="number"
              min={0}
              max={15}
              className="pipo-input"
              value={draft.wrong_lock_sec}
              onChange={(e) => setDraft({ ...draft, wrong_lock_sec: Number(e.target.value) })}
            />
          </div>
        </div>

        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
          <div className="row-between">
            <span style={{ fontSize: "0.82rem", fontWeight: 800 }}>Bộ câu hỏi theo lớp</span>
            <span className="badge badge-blue">{draft.quiz_grades.length} lớp đã chọn</span>
          </div>
          <div className="grid-3">
            {ALL_GRADES.map((g) => {
              const selected = draft.quiz_grades.includes(g);
              const isPrimary = g === draft.grade_group;
              return (
                <button
                  key={g}
                  type="button"
                  className={`chip ${selected ? "chip-active" : ""}`}
                  style={{ justifyContent: "center", padding: "8px 6px" }}
                  onClick={() => {
                    if (selected) {
                      if (draft.quiz_grades.length <= 1) {
                        showAlert("Cần giữ lại ít nhất 1 lớp cho bộ câu hỏi.", { type: "warning" });
                        return;
                      }
                      setDraft({ ...draft, quiz_grades: draft.quiz_grades.filter((x) => x !== g) });
                    } else {
                      const next = ALL_GRADES.filter((item) => draft.quiz_grades.includes(item) || item === g);
                      setDraft({ ...draft, quiz_grades: next });
                    }
                  }}
                >
                  {g}{isPrimary ? " ★" : ""}
                </button>
              );
            })}
          </div>
          <p className="onboard-hint">
            Ngoài lớp chính ({draft.grade_group} ★), bố mẹ có thể chọn thêm lớp thấp hơn (ôn tập) hoặc lớp cao hơn (nâng cao).
          </p>
        </div>

        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
          <div className="row-between">
            <span style={{ fontSize: "0.82rem", fontWeight: 800, display: "inline-flex", alignItems: "center", gap: 5 }}>
              <Pin size={14} color="var(--pipo-pink)" /> Ghim bộ đề ôn thi (ưu tiên ra đề)
            </span>
            <span className="badge badge-orange">{draft.pinned_exam_packs.length} đang ghim</span>
          </div>
          {(() => {
            const allPackNames = Array.from(
              new Set([
                ...examPacks.map((ep) => ep.exam_pack),
                ...draft.pinned_exam_packs,
              ]),
            );
            if (allPackNames.length === 0) {
              return (
                <p className="onboard-hint" style={{ marginTop: 0 }}>
                  Chưa có bộ đề ôn thi nào. Bố mẹ có thể vào tab Bài tập → Import đề thi để tạo bộ đề.
                </p>
              );
            }
            return (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {allPackNames.map((packName) => {
                  const pinned = draft.pinned_exam_packs.includes(packName);
                  return (
                    <button
                      key={packName}
                      type="button"
                      className={`chip ${pinned ? "chip-active" : ""}`}
                      onClick={() =>
                        setDraft({
                          ...draft,
                          pinned_exam_packs: pinned
                            ? draft.pinned_exam_packs.filter((p) => p !== packName)
                            : [...draft.pinned_exam_packs, packName],
                        })
                      }
                    >
                      {pinned ? "📌 " : ""}{packName}
                    </button>
                  );
                })}
              </div>
            );
          })()}
          <p className="onboard-hint">
            Khi bật ghim, TV sẽ ưu tiên ra câu hỏi từ bộ đề này trước. Sau kỳ thi, hãy tắt ghim để quay về trộn bài bình thường.
          </p>
        </div>

        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="row-between">
            <span style={{ fontSize: "0.82rem", fontWeight: 800 }}>Tỉ trọng % môn học</span>
            <span className={`badge ${totalWeight === 100 ? "badge-green" : "badge-orange"}`}>
              Tổng: {totalWeight}%
            </span>
          </div>
          {subjects.map((s) => {
            const val = draft.subject_weights[s.id] ?? 0;
            return (
              <div key={s.id}>
                <div className="row-between" style={{ fontSize: "0.8rem", fontWeight: 700, marginBottom: 4 }}>
                  <span style={{ color: s.color }}>
                    {s.icon} {s.name}
                  </span>
                  <span>{val}%</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={val}
                  style={{ width: "100%", accentColor: "var(--pipo-pink)" }}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      subject_weights: {
                        ...draft.subject_weights,
                        [s.id]: Number(e.target.value),
                      },
                    })
                  }
                />
              </div>
            );
          })}
        </div>
      </div>

      {/* 3. Limits & Blocked Schedules */}
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          3. Hạn mức & Khung giờ cấm
        </h2>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Ngày thường T2–T6 (phút)</label>
            <input
              type="number"
              min={10}
              max={600}
              className="pipo-input"
              value={draft.weekday_limit_min}
              onChange={(e) => setDraft({ ...draft, weekday_limit_min: Number(e.target.value) || 60 })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Cuối tuần T7–CN (phút)</label>
            <input
              type="number"
              min={10}
              max={720}
              className="pipo-input"
              value={draft.weekend_limit_min}
              onChange={(e) => setDraft({ ...draft, weekend_limit_min: Number(e.target.value) || 120 })}
            />
          </div>
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Lượt xin thêm giờ tối đa / ngày</span>
          <input
            type="number"
            min={0}
            max={20}
            className="pipo-input"
            style={{ width: 84, textAlign: "center" }}
            value={draft.max_overtime_per_day}
            onChange={(e) => setDraft({ ...draft, max_overtime_per_day: Number(e.target.value) })}
          />
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Cho phép làm bài đổi thêm phút</span>
          <button
            type="button"
            className={`toggle ${draft.allow_earn_by_quiz ? "on" : ""}`}
            onClick={() => setDraft({ ...draft, allow_earn_by_quiz: !draft.allow_earn_by_quiz })}
          />
        </div>

        <button type="button" className="btn btn-pink" disabled={saving} onClick={() => void saveProfile()}>
          <Save size={15} />
          {saving ? "Đang lưu..." : `Lưu cấu hình ${draft.name}`}
        </button>

        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
          <div className="row-between">
            <span style={{ fontSize: "0.82rem", fontWeight: 800 }}>Khung giờ cấm (Bedtime / Giờ học)</span>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAddSchedOpen(true)}>
              <Plus size={14} /> Thêm
            </button>
          </div>
          {profile.blocked_schedules.map((s) => (
            <div key={s.id} className="list-item">
              <div className="row-between">
                <div>
                  <div style={{ fontSize: "0.82rem", fontWeight: 800 }}>{s.label}</div>
                  <div style={{ fontSize: "0.74rem", color: "var(--text-muted)", fontWeight: 600 }}>
                    {s.start_hhmm} – {s.end_hhmm} • {formatDaysMask(s.days_mask)}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <button
                    type="button"
                    className={`toggle ${s.enabled ? "on-pink" : ""}`}
                    onClick={() => {
                      void api.updateSchedule(s.id, { enabled: !s.enabled }).then(onRefresh);
                    }}
                  />
                  <button
                    type="button"
                    aria-label="Xóa khung giờ"
                    onClick={() => {
                      void api.deleteSchedule(s.id).then(onRefresh);
                    }}
                    style={{ border: "none", background: "transparent", color: "var(--text-muted)", cursor: "pointer" }}
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. Apps on FPT Play 650 */}
      <div className="pipo-card">
        <h2 className="card-title">
          <span>4. Ứng dụng FPT Play 650</span>
          <span style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 600 }}>
            Cho phép / Chặn
          </span>
        </h2>
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {profile.apps.map((app) => (
            <div key={app.package_name} className="row-between" style={{ padding: "8px 0", borderBottom: "1px solid var(--readonly-bg)" }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: "0.84rem", fontWeight: 800 }}>{app.label}</div>
                <div
                  style={{
                    fontSize: "0.72rem",
                    fontWeight: 600,
                    color: app.is_system_locked
                      ? "var(--pipo-pink)"
                      : app.allowed
                        ? "var(--pipo-green)"
                        : "var(--pipo-orange)",
                  }}
                >
                  {app.is_system_locked
                    ? "Khóa bảo vệ bắt buộc"
                    : app.allowed
                      ? "Đang cho phép"
                      : "Đang chặn"}
                </div>
              </div>
              <button
                type="button"
                disabled={app.is_system_locked}
                className={`toggle ${app.allowed ? "on" : ""}`}
                onClick={() => void handleToggleApp(app.package_name, !app.allowed)}
              />
            </div>
          ))}
        </div>
      </div>

      {/* Add Profile Modal */}
      <Modal
        open={addProfOpen}
        title="Thêm hồ sơ bé mới"
        onClose={() => setAddProfOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAddProfOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleCreateProfile()}>
              Tạo hồ sơ
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên bé</label>
          <input className="pipo-input" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Ví dụ: Bé Bông" />
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Lớp học</label>
            <select className="pipo-select" value={newGrade} onChange={(e) => setNewGrade(e.target.value)}>
              {ALL_GRADES.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label">Avatar</label>
            <select className="pipo-select" value={newAvatar} onChange={(e) => setNewAvatar(e.target.value)}>
              <option value="🧒">🧒 Em nhỏ</option>
              <option value="👧">👧 Bé gái</option>
              <option value="👦">👦 Bé trai</option>
            </select>
          </div>
        </div>
      </Modal>

      {/* Add Schedule Modal */}
      <Modal
        open={addSchedOpen}
        title="Thêm khung giờ cấm"
        onClose={() => setAddSchedOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAddSchedOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleAddSchedule()}>
              Lưu khung giờ
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên khung giờ</label>
          <input className="pipo-input" value={schedLabel} onChange={(e) => setSchedLabel(e.target.value)} placeholder="Ví dụ: Giờ ngủ trưa" />
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Bắt đầu</label>
            <input type="time" className="pipo-input" value={schedStart} onChange={(e) => setSchedStart(e.target.value)} />
          </div>
          <div className="grid-item">
            <label className="field-label">Kết thúc</label>
            <input type="time" className="pipo-input" value={schedEnd} onChange={(e) => setSchedEnd(e.target.value)} />
          </div>
        </div>
        <div>
          <label className="field-label">Áp dụng ngày</label>
          <select className="pipo-select" value={schedMask} onChange={(e) => setSchedMask(Number(e.target.value))}>
            {DAYS_OPTIONS.map((o) => (
              <option key={o.mask} value={o.mask}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
      </Modal>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Xóa hồ sơ bé?"
        message={`Bạn chắc chắn muốn xóa hồ sơ "${deleteTarget?.name ?? ""}"?`}
        confirmLabel="Xóa hồ sơ"
        onConfirm={() => void handleDeleteProfile()}
        onCancel={() => setDeleteTarget(null)}
      />
    </>
  );
}
