import { useEffect, useRef, useState } from "react";
import { Camera, Clock, Edit3, Pin, Plus, Save, ShieldCheck, Trash2, Tv } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import { ALL_GRADES } from "../constants/grades";
import type { ChildProfile, ExamPackSummary, Subject } from "../types";
import { ChildAvatar } from "./ChildAvatar";
import { InfoTipButton } from "./InfoTip";
import { ConfirmModal, Modal } from "./Modal";
import { NumberInput } from "./NumberInput";

interface ProfilesTabProps {
  profiles: ChildProfile[];
  subjects: Subject[];
  examPacks: ExamPackSummary[];
  maxChildren?: number;
  isFamilyActive?: boolean;
  onRefresh: () => void;
}

type ProfileSubTab = "rules" | "quiz" | "schedule" | "apps";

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

export function ProfilesTab({
  profiles,
  subjects,
  examPacks,
  maxChildren = 99,
  isFamilyActive = true,
  onRefresh,
}: ProfilesTabProps) {
  const childQuotaFull = maxChildren < 99 && profiles.length >= maxChildren;
  const { showAlert } = useAlert();
  const [selectedId, setSelectedId] = useState(profiles[0]?.id ?? "");
  const [subTab, setSubTab] = useState<ProfileSubTab>("rules");
  const profile = profiles.find((p) => p.id === selectedId) ?? profiles[0];

  const [draft, setDraft] = useState<ChildProfile | null>(profile ?? null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const [pinInfoOpen, setPinInfoOpen] = useState(false);
  const avatarInputRef = useRef<HTMLInputElement | null>(null);

  // Modals
  const [editIdentityOpen, setEditIdentityOpen] = useState(false);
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
    if (!profile) return;
    const switchedProfile = draft?.id !== profile.id;
    if (switchedProfile || !isDirty) {
      setSelectedId(profile.id);
      setIsDirty(false);
      setDraft({
        ...profile,
        quiz_grades: [...(profile.quiz_grades?.length ? profile.quiz_grades : [profile.grade_group])],
        pinned_exam_packs: [...(profile.pinned_exam_packs ?? [])],
        subject_weights: { ...profile.subject_weights },
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile]);

  if (!draft || !profile) {
    return <div className="pipo-card">Chưa có hồ sơ bé nào.</div>;
  }

  const patchDraft = (partial: Partial<ChildProfile>) => {
    setIsDirty(true);
    setDraft((prev) => (prev ? { ...prev, ...partial } : prev));
  };

  const totalWeight = subjects.reduce((sum, s) => sum + (draft.subject_weights[s.id] || 0), 0);
  const allPackNames = Array.from(
    new Set([...examPacks.map((ep) => ep.exam_pack), ...draft.pinned_exam_packs]),
  );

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
        ...(draft.child_pin.trim() || !draft.child_pin_enabled
          ? { child_pin: draft.child_pin }
          : {}),
        notify_on_unlock: draft.notify_on_unlock,
        star_reward_target: draft.star_reward_target,
        star_reward_min: draft.star_reward_min,
        subject_weights: draft.subject_weights,
        pinned_exam_packs: draft.pinned_exam_packs,
      });
      setIsDirty(false);
      setEditIdentityOpen(false);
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
      setIsDirty(false);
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
      setEditIdentityOpen(false);
      setIsDirty(false);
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

  const handleAvatarFileChange = async (file: File | null) => {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      showAlert("Ảnh đại diện vượt quá 5 MB.", { type: "warning" });
      return;
    }
    setUploadingAvatar(true);
    try {
      const updated = await api.uploadProfileAvatar(profile.id, file);
      setDraft((prev) => (prev ? { ...prev, avatar_url: updated.avatar_url } : prev));
      showAlert(`Đã cập nhật ảnh đại diện cho ${profile.name}!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tải được ảnh đại diện", { type: "error" });
    } finally {
      setUploadingAvatar(false);
      if (avatarInputRef.current) avatarInputRef.current.value = "";
    }
  };

  const handleRemoveAvatar = async () => {
    setUploadingAvatar(true);
    try {
      await api.deleteProfileAvatar(profile.id);
      setDraft((prev) => (prev ? { ...prev, avatar_url: "" } : prev));
      showAlert(`Đã xóa ảnh đại diện của ${profile.name}.`, { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được ảnh đại diện", { type: "error" });
    } finally {
      setUploadingAvatar(false);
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
            onClick={() => {
              if (p.id !== selectedId) {
                setIsDirty(false);
                setSelectedId(p.id);
              }
            }}
          >
            {p.avatar} {p.name}
          </button>
        ))}
        <button
          type="button"
          className="chip chip-dashed"
          disabled={!isFamilyActive || childQuotaFull}
          title={
            !isFamilyActive
              ? "Tài khoản gia đình đang hết hạn hoặc tạm khóa"
              : childQuotaFull
                ? `Đã đạt giới hạn ${profiles.length}/${maxChildren} hồ sơ bé`
                : undefined
          }
          onClick={() => setAddProfOpen(true)}
        >
          <Plus size={13} /> {childQuotaFull ? `Đã đủ ${profiles.length}/${maxChildren} bé` : "Thêm bé"}
        </button>
      </div>

      {/* Compact Profile Summary Header */}
      <input
        ref={avatarInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/gif"
        aria-label="Chọn ảnh đại diện cho bé"
        style={{ display: "none" }}
        onChange={(e) => void handleAvatarFileChange(e.target.files?.[0] ?? null)}
      />
      <div className="pipo-card" style={{ padding: "12px 14px" }}>
        <div className="row-between">
          <div className="row-left">
            <ChildAvatar
              emoji={draft.avatar}
              avatarUrl={profile.avatar_url}
              bg={profile.bg_soft || "#FCE7F3"}
              size={46}
              radius={14}
              alt={draft.name}
            />
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: "0.92rem", fontWeight: 900, color: "var(--text-strong)" }}>
                {draft.name}{" "}
                <span style={{ fontSize: "0.73rem", fontWeight: 600, color: "var(--text-muted)" }}>
                  · {draft.grade}
                </span>
              </div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
            <button
              type="button"
              className="btn-icon"
              aria-label="Sửa thông tin hồ sơ"
              onClick={() => setEditIdentityOpen(true)}
            >
              <Edit3 size={14} />
            </button>
          </div>
        </div>
      </div>

      {/* 4 Sub-tabs */}
      <div className="segmented segmented-4" role="tablist" aria-label="Nhóm cấu hình hồ sơ">
        {(
          [
            ["rules", "Quy tắc"],
            ["quiz", "Bài tập"],
            ["schedule", "Giờ giấc"],
            ["apps", "Ứng dụng"],
          ] as Array<[ProfileSubTab, string]>
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={subTab === key}
            className={`seg-btn ${subTab === key ? "active-pink" : ""}`}
            onClick={() => setSubTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Sub-tab 1: Rules & Security */}
      {subTab === "rules" ? (
        <>
          <div className="pipo-card">
            <div className="row-item" style={{ paddingTop: 0 }}>
              <div>
                <div className="row-label">Làm bài tập để mở TV</div>
                <div className="row-sub">Tắt nếu muốn bé vào xem ngay (vẫn giới hạn giờ)</div>
              </div>
              <button
                type="button"
                className={`toggle ${draft.require_quiz_to_unlock ? "on" : ""}`}
                onClick={() =>
                  patchDraft({ require_quiz_to_unlock: !draft.require_quiz_to_unlock })
                }
                aria-label="Bật tắt bắt buộc làm bài tập"
              />
            </div>

            <div
              className={draft.require_quiz_to_unlock ? "" : "dimmed"}
              style={{ paddingTop: 11, display: "flex", flexDirection: "column", gap: 10 }}
            >
              <div className="segmented segmented-2">
                <button
                  type="button"
                  className={`seg-btn ${draft.unlock_mode === "session" ? "active-pink" : ""}`}
                  onClick={() => patchDraft({ unlock_mode: "session" })}
                >
                  Theo từng phiên
                </button>
                <button
                  type="button"
                  className={`seg-btn ${draft.unlock_mode === "daily" ? "active-pink" : ""}`}
                  onClick={() => patchDraft({ unlock_mode: "daily" })}
                >
                  1 lần đầu ngày
                </button>
              </div>

                      <div className="grid-2">
                <div className="grid-item">
                  <label className="field-label" htmlFor="prof-q-count">
                    Số câu cần đúng
                  </label>
                  <NumberInput
                    id="prof-q-count"
                    min={1}
                    max={20}
                    fallback={5}
                    className="pipo-input pipo-input-sm"
                    value={draft.questions_to_unlock}
                    onChange={(n) => patchDraft({ questions_to_unlock: n })}
                  />
                </div>
                <div className="grid-item">
                  <label className="field-label" htmlFor="prof-sess-min">
                    Thời lượng phiên (phút)
                  </label>
                  <NumberInput
                    id="prof-sess-min"
                    min={5}
                    max={240}
                    fallback={30}
                    className="pipo-input pipo-input-sm"
                    value={draft.session_duration_min}
                    onChange={(n) => patchDraft({ session_duration_min: n })}
                  />
                </div>
                <div className="grid-item">
                  <label className="field-label" htmlFor="prof-penalty">
                    Phạt chọn sai (+câu)
                  </label>
                  <NumberInput
                    id="prof-penalty"
                    min={0}
                    max={5}
                    fallback={0}
                    className="pipo-input pipo-input-sm"
                    value={draft.wrong_penalty_extra_q}
                    onChange={(n) => patchDraft({ wrong_penalty_extra_q: n })}
                  />
                </div>
                <div className="grid-item">
                  <label className="field-label" htmlFor="prof-lock-sec">
                    Khóa phím sai (giây)
                  </label>
                  <NumberInput
                    id="prof-lock-sec"
                    min={0}
                    max={15}
                    fallback={0}
                    className="pipo-input pipo-input-sm"
                    value={draft.wrong_lock_sec}
                    onChange={(n) => patchDraft({ wrong_lock_sec: n })}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="pipo-card">
            <h2 className="card-title" style={{ marginBottom: 4 }}>
              <span className="card-title-inline">
                <ShieldCheck size={15} color="var(--text-muted)" />
                Bảo mật &amp; Thông báo
              </span>
            </h2>
            <div className="group-rows">
              <div className="row-item" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
                <div className="row-between">
                  <div>
                    <div className="row-label">Mã PIN riêng của bé</div>
                    <div className="row-sub">Tránh anh/chị chọn nhầm hồ sơ</div>
                  </div>
                  <button
                    type="button"
                    className={`toggle ${draft.child_pin_enabled ? "on" : ""}`}
                    onClick={() => patchDraft({ child_pin_enabled: !draft.child_pin_enabled })}
                    aria-label="Bật tắt PIN riêng"
                  />
                </div>
                {draft.child_pin_enabled ? (
                  <input
                    type="password"
                    inputMode="numeric"
                    className="pipo-input pipo-input-sm"
                    maxLength={6}
                    placeholder={
                      draft.child_pin_set
                        ? "Đã đặt PIN riêng (để trống nếu giữ nguyên)"
                        : "Nhập mã PIN riêng (4–6 số)"
                    }
                    value={draft.child_pin}
                    onChange={(e) => patchDraft({ child_pin: e.target.value.replace(/\D/g, "") })}
                  />
                ) : null}
              </div>

              <div className="row-item">
                <div className="row-label">Báo điện thoại khi bé mở TV</div>
                <button
                  type="button"
                  className={`toggle ${draft.notify_on_unlock ? "on" : ""}`}
                  onClick={() => patchDraft({ notify_on_unlock: !draft.notify_on_unlock })}
                  aria-label="Báo khi mở TV"
                />
              </div>
            </div>
          </div>
        </>
      ) : null}

      {/* Sub-tab 2: Quiz Grades, Pinned Exam Packs & Subject Weights */}
      {subTab === "quiz" ? (
        <>
          <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 9 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <span>Lớp câu hỏi áp dụng</span>
              <span className="badge badge-blue">{draft.quiz_grades.length} lớp</span>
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
                    style={{ justifyContent: "center", padding: "7px 4px" }}
                    onClick={() => {
                      if (selected) {
                        if (draft.quiz_grades.length <= 1) {
                          showAlert("Cần giữ lại ít nhất 1 lớp cho bộ câu hỏi.", { type: "warning" });
                          return;
                        }
                        patchDraft({ quiz_grades: draft.quiz_grades.filter((x) => x !== g) });
                      } else {
                        const next = ALL_GRADES.filter(
                          (item) => draft.quiz_grades.includes(item) || item === g,
                        );
                        patchDraft({ quiz_grades: next });
                      }
                    }}
                  >
                    {g}
                    {isPrimary ? " ★" : ""}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <span className="card-title-inline">
                <Pin size={14} color="var(--pipo-pink)" />
                Ghim bộ đề ôn thi
                <InfoTipButton
                  open={pinInfoOpen}
                  label="Giải thích ghim bộ đề"
                  onToggle={() => setPinInfoOpen((v) => !v)}
                />
              </span>
              <span className="badge badge-orange">{draft.pinned_exam_packs.length} đang ghim</span>
            </div>
            {pinInfoOpen ? (
              <div className="tip-box" style={{ marginTop: 0 }}>
                Khi bật ghim, TV ưu tiên ra câu hỏi từ bộ đề này trước. Sau kỳ thi, bấm bỏ ghim để quay về trộn bài bình thường.
              </div>
            ) : null}
            {allPackNames.length === 0 ? (
              <p className="onboard-hint" style={{ margin: 0 }}>
                Chưa có bộ đề ôn thi nào. Import trong tab <strong>Bài tập</strong>.
              </p>
            ) : (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {allPackNames.map((packName) => {
                  const pinned = draft.pinned_exam_packs.includes(packName);
                  return (
                    <button
                      key={packName}
                      type="button"
                      className={`chip ${pinned ? "chip-active" : ""}`}
                      onClick={() =>
                        patchDraft({
                          pinned_exam_packs: pinned
                            ? draft.pinned_exam_packs.filter((p) => p !== packName)
                            : [...draft.pinned_exam_packs, packName],
                        })
                      }
                    >
                      {pinned ? <Pin size={11} /> : null}
                      {packName}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <span>Tỉ trọng % môn học</span>
              <span className={`badge ${totalWeight === 100 ? "badge-green" : "badge-orange"}`}>
                Tổng: {totalWeight}%
              </span>
            </div>
            {subjects.map((s) => {
              const val = draft.subject_weights[s.id] ?? 0;
              return (
                <div key={s.id}>
                  <div className="row-between" style={{ fontSize: "0.78rem", fontWeight: 700, marginBottom: 3 }}>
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
                      patchDraft({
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
        </>
      ) : null}

      {/* Sub-tab 3: Limits & Blocked Schedules */}
      {subTab === "schedule" ? (
        <>
          <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <h2 className="card-title" style={{ marginBottom: 0 }}>
              Hạn mức trong ngày
            </h2>
                  <div className="grid-2">
              <div className="grid-item">
                <label className="field-label" htmlFor="prof-weekday">
                  T2 – T6 (phút)
                </label>
                <NumberInput
                  id="prof-weekday"
                  min={10}
                  max={600}
                  fallback={60}
                  className="pipo-input pipo-input-sm"
                  value={draft.weekday_limit_min}
                  onChange={(n) => patchDraft({ weekday_limit_min: n })}
                />
              </div>
              <div className="grid-item">
                <label className="field-label" htmlFor="prof-weekend">
                  T7 – CN (phút)
                </label>
                <NumberInput
                  id="prof-weekend"
                  min={10}
                  max={720}
                  fallback={120}
                  className="pipo-input pipo-input-sm"
                  value={draft.weekend_limit_min}
                  onChange={(n) => patchDraft({ weekend_limit_min: n })}
                />
              </div>
            </div>
            <div className="group-rows">
              <div className="row-item">
                <label className="row-label" htmlFor="prof-max-ot">
                  Lượt xin thêm tối đa / ngày
                </label>
                <NumberInput
                  id="prof-max-ot"
                  min={0}
                  max={20}
                  fallback={2}
                  className="pipo-input pipo-input-sm"
                  style={{ width: 72, textAlign: "center" }}
                  value={draft.max_overtime_per_day}
                  onChange={(n) => patchDraft({ max_overtime_per_day: n })}
                />
              </div>
              <div className="row-item">
                <div>
                  <div className="row-label">Cho làm bài đổi thêm phút</div>
                  <div className="row-sub">
                    Khi hết giờ, bé làm thêm bài tập để nhận +{draft.star_reward_min} phút
                  </div>
                </div>
                <button
                  type="button"
                  className={`toggle ${draft.allow_earn_by_quiz ? "on" : ""}`}
                  onClick={() => patchDraft({ allow_earn_by_quiz: !draft.allow_earn_by_quiz })}
                />
              </div>
            </div>
          </div>

          <div className="pipo-card">
            <div className="card-title" style={{ marginBottom: 6 }}>
              <span className="card-title-inline">
                <Clock size={15} color="var(--text-muted)" />
                Khung giờ cấm
              </span>
              <button type="button" className="btn btn-xs btn-ghost" onClick={() => setAddSchedOpen(true)}>
                <Plus size={13} /> Thêm
              </button>
            </div>
            {profile.blocked_schedules.length === 0 ? (
              <p className="onboard-hint" style={{ margin: 0 }}>
                Chưa có khung giờ cấm nào.
              </p>
            ) : (
              <div className="group-rows">
                {profile.blocked_schedules.map((s) => (
                  <div key={s.id} className="row-item">
                    <div style={{ minWidth: 0 }}>
                      <div className="row-label">{s.label}</div>
                      <div className="row-sub">
                        {s.start_hhmm} – {s.end_hhmm} · {formatDaysMask(s.days_mask)}
                      </div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 7, flexShrink: 0 }}>
                      <button
                        type="button"
                        className={`toggle ${s.enabled ? "on-pink" : ""}`}
                        onClick={() => {
                          void api.updateSchedule(s.id, { enabled: !s.enabled }).then(onRefresh);
                        }}
                      />
                      <button
                        type="button"
                        className="btn-icon danger"
                        style={{ width: 28, height: 28 }}
                        aria-label="Xóa khung giờ"
                        onClick={() => {
                          void api.deleteSchedule(s.id).then(onRefresh);
                        }}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}

      {/* Sub-tab 4: Apps on FPT Play 650 */}
      {subTab === "apps" ? (
        <div className="pipo-card">
          <div className="card-title" style={{ marginBottom: 6 }}>
            <span className="card-title-inline">
              <Tv size={15} color="var(--text-muted)" />
              Ứng dụng FPT Play 650
            </span>
            <span className="badge badge-muted">
              {profile.apps.filter((a) => a.allowed).length}/{profile.apps.length} mở
            </span>
          </div>
          <div className="group-rows">
            {profile.apps.map((app) => (
              <div key={app.package_name} className="row-item">
                <div style={{ minWidth: 0 }}>
                  <div className="row-label">{app.label}</div>
                  <div
                    className="row-sub"
                    style={{
                      color: app.is_system_locked
                        ? "var(--pipo-pink)"
                        : app.allowed
                          ? "#166534"
                          : "#C2410C",
                    }}
                  >
                    {app.is_system_locked
                      ? "Khóa bảo vệ bắt buộc"
                      : app.allowed
                        ? "● Đang cho phép"
                        : "● Đang chặn"}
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
      ) : null}

      {/* Sticky Floating Save Bar */}
      <div className={`save-bar ${isDirty ? "show" : ""}`}>
        <span className="save-bar-text">
          <span className="unsaved-dot" />
          Có thay đổi chưa lưu
        </span>
        <button
          type="button"
          className="btn btn-sm btn-pink"
          disabled={saving}
          onClick={() => void saveProfile()}
        >
          <Save size={14} />
          {saving ? "Đang lưu..." : "Lưu ngay"}
        </button>
      </div>

      {/* Edit Identity & Star Rewards Modal */}
      <Modal
        open={editIdentityOpen}
        title={`Sửa hồ sơ ${draft.name}`}
        onClose={() => setEditIdentityOpen(false)}
        footer={
          <>
            {profiles.length > 1 ? (
              <button
                type="button"
                className="btn btn-sm btn-danger-soft"
                style={{ marginRight: "auto" }}
                onClick={() => setDeleteTarget(profile)}
              >
                <Trash2 size={13} /> Xóa bé
              </button>
            ) : null}
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditIdentityOpen(false)}>
              Đóng
            </button>
            <button type="button" className="btn btn-sm btn-pink" disabled={saving} onClick={() => void saveProfile()}>
              {saving ? "Đang lưu..." : "Lưu"}
            </button>
          </>
        }
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            padding: "10px 12px",
            background: "var(--background)",
            border: "1px solid var(--border)",
            borderRadius: 16,
            marginBottom: 10,
          }}
        >
          <ChildAvatar
            emoji={draft.avatar}
            avatarUrl={profile.avatar_url}
            bg={profile.bg_soft || "#FCE7F3"}
            size={56}
            radius={999}
            alt={draft.name}
          />
          <div style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
            <div style={{ fontSize: "0.75rem", fontWeight: 700, color: "var(--text-main)" }}>
              Ảnh đại diện (PNG/JPG/WebP/GIF, tối đa 5 MB)
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-xs btn-pink"
                disabled={uploadingAvatar}
                onClick={() => avatarInputRef.current?.click()}
              >
                <Camera size={13} /> {uploadingAvatar ? "Đang tải..." : "Tải ảnh đại diện"}
              </button>
              {profile.avatar_url ? (
                <button
                  type="button"
                  className="btn btn-xs btn-danger-soft"
                  disabled={uploadingAvatar}
                  onClick={() => void handleRemoveAvatar()}
                >
                  <Trash2 size={12} /> Xóa ảnh
                </button>
              ) : null}
            </div>
          </div>
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Tên gọi</label>
            <input
              className="pipo-input"
              value={draft.name}
              onChange={(e) => patchDraft({ name: e.target.value })}
            />
          </div>
          <div className="grid-item">
            <label className="field-label">Avatar</label>
            <select
              className="pipo-select"
              value={draft.avatar}
              onChange={(e) => patchDraft({ avatar: e.target.value })}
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
          <label className="field-label">Lớp học chính</label>
          <select
            className="pipo-select"
            value={
              ALL_GRADES.includes(draft.grade_group as (typeof ALL_GRADES)[number])
                ? draft.grade_group
                : "Lớp 4"
            }
            onChange={(e) => {
              const g = e.target.value;
              const nextGrades = draft.quiz_grades.includes(g)
                ? draft.quiz_grades
                : [g, ...draft.quiz_grades];
              patchDraft({ grade: g, grade_group: g, quiz_grades: nextGrades });
            }}
          >
            {ALL_GRADES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </div>
      </Modal>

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
          <input
            className="pipo-input"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Ví dụ: Bé Bông"
          />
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
          <input
            className="pipo-input"
            value={schedLabel}
            onChange={(e) => setSchedLabel(e.target.value)}
            placeholder="Ví dụ: Giờ ngủ trưa"
          />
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
