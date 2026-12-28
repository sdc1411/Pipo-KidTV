import { useState } from "react";
import { AlertTriangle, Check, Image as ImageIcon, Pin, Sparkles, Upload, Zap } from "lucide-react";
import { ALL_GRADES } from "../constants/grades";
import { useAlert } from "../contexts/AlertContext";
import { api } from "../lib/api";
import type {
  AiConnection,
  ChildProfile,
  SmartImportAnalyzeResponse,
  SmartImportDraftQuestion,
  Subject,
  ThinkingLevel,
} from "../types";
import { Modal } from "./Modal";

interface SmartImportModalProps {
  open: boolean;
  subjects: Subject[];
  profiles: ChildProfile[];
  aiConnections: AiConnection[];
  aiConfigured: boolean;
  onClose: () => void;
  onImported: () => void;
}

const THINKING_OPTIONS: Array<{ value: "" | ThinkingLevel; label: string }> = [
  { value: "", label: "Theo cấu hình kết nối" },
  { value: "low", label: "Thấp (nhanh, rẻ)" },
  { value: "medium", label: "Trung bình (cân bằng)" },
  { value: "high", label: "Cao (Toán/tự luận khó)" },
  { value: "xhigh", label: "Rất cao" },
  { value: "max", label: "Tối đa (Claude)" },
];

const NEW_SUBJECT_COLORS = [
  { label: "Xanh dương", color: "#0284C7", bg: "#E0F2FE" },
  { label: "Xanh lá PIPO", color: "#48B158", bg: "#DCFCE7" },
  { label: "Cam PIPO", color: "#F97316", bg: "#FFEDD5" },
  { label: "Hồng PIPO", color: "#E41E66", bg: "#FCE7F3" },
  { label: "Tím", color: "#8B5CF6", bg: "#EDE9FE" },
];

interface StagingItem extends SmartImportDraftQuestion {
  selected: boolean;
}

export function SmartImportModal({
  open,
  subjects,
  profiles,
  aiConnections,
  aiConfigured,
  onClose,
  onImported,
}: SmartImportModalProps) {
  const { showAlert } = useAlert();

  // Step & mode
  const [step, setStep] = useState<1 | 2>(1);
  const [mode, setMode] = useState<"tools" | "ai">("tools");
  const [selectedConnId, setSelectedConnId] = useState("");
  const [thinkingOverride, setThinkingOverride] = useState<ThinkingLevel>("");
  const [analyzing, setAnalyzing] = useState(false);
  const [committing, setCommitting] = useState(false);

  // Input source
  const [file, setFile] = useState<File | null>(null);
  const [pastedText, setPastedText] = useState("");
  const [pageRange, setPageRange] = useState("");
  const [maxQuestions, setMaxQuestions] = useState(25);

  // Classification
  const [grade, setGrade] = useState("Lớp 3");
  const [gradeTouched, setGradeTouched] = useState(false);
  const [subjectId, setSubjectId] = useState(subjects[0]?.id ?? "");
  const [createNewSubject, setCreateNewSubject] = useState(false);
  const [newSubName, setNewSubName] = useState("");
  const [newSubIcon, setNewSubIcon] = useState("💻");
  const [newSubColorIdx, setNewSubColorIdx] = useState(0);
  const [newSubTts, setNewSubTts] = useState(false);
  const [examPack, setExamPack] = useState("");

  // Assign & pin
  const [assignChildIds, setAssignChildIds] = useState<string[]>([]);
  const [pinExamPack, setPinExamPack] = useState(true);

  // Analysis result / staging
  const [analysis, setAnalysis] = useState<SmartImportAnalyzeResponse | null>(null);
  const [items, setItems] = useState<StagingItem[]>([]);

  const isPdf = Boolean(file?.name.toLowerCase().endsWith(".pdf"));
  const extractedImageEntries = Object.entries(analysis?.extracted_images ?? {});
  const selectedCount = items.filter((it) => it.selected).length;
  const missingImageCount = items.filter((it) => it.needs_image && !it.image_url).length;

  const resetAll = () => {
    setStep(1);
    setMode("tools");
    setSelectedConnId("");
    setThinkingOverride("");
    setAnalyzing(false);
    setCommitting(false);
    setFile(null);
    setPastedText("");
    setPageRange("");
    setMaxQuestions(25);
    setGrade("Lớp 3");
    setGradeTouched(false);
    setSubjectId(subjects[0]?.id ?? "");
    setCreateNewSubject(false);
    setNewSubName("");
    setNewSubIcon("💻");
    setNewSubColorIdx(0);
    setNewSubTts(false);
    setExamPack("");
    setAssignChildIds([]);
    setPinExamPack(true);
    setAnalysis(null);
    setItems([]);
  };

  const handleClose = () => {
    resetAll();
    onClose();
  };

  const runAnalyze = async (overrideMode?: "tools" | "ai") => {
    const activeMode = overrideMode ?? mode;
    if (!file && !pastedText.trim()) {
      showAlert("Vui lòng chọn tệp đề thi hoặc dán nội dung câu hỏi.", { type: "warning" });
      return;
    }
    if (activeMode === "ai" && !aiConfigured) {
      showAlert("Chưa cấu hình AI API Key trong mục Hệ thống (hoặc chọn Công cụ Offline).", {
        type: "warning",
      });
      return;
    }
    setMode(activeMode);
    setAnalyzing(true);
    try {
      const fd = new FormData();
      if (file) fd.append("file", file);
      if (pastedText.trim()) fd.append("pasted_text", pastedText.trim());
      fd.append("mode", activeMode);
      if (!createNewSubject && subjectId) fd.append("subject_id", subjectId);
      if (createNewSubject && newSubName.trim()) fd.append("subject_name", newSubName.trim());
      if (gradeTouched) fd.append("grade_group", grade);
      if (examPack.trim()) fd.append("exam_pack", examPack.trim());
      if (isPdf && pageRange.trim()) fd.append("page_range", pageRange.trim());
      fd.append("max_questions", String(Math.min(60, Math.max(1, maxQuestions || 25))));
      if (activeMode === "ai") {
        if (selectedConnId) fd.append("connection_id", selectedConnId);
        if (thinkingOverride) fd.append("thinking_level", thinkingOverride);
      }

      const res = await api.smartImportAnalyze(fd);
      setAnalysis(res);
      setItems(
        res.questions.map((q) => ({
          ...q,
          options: [...q.options],
          selected: true,
        })),
      );

      if (!gradeTouched && res.detected_grade && ALL_GRADES.includes(res.detected_grade as (typeof ALL_GRADES)[number])) {
        setGrade(res.detected_grade);
      } else if (!gradeTouched && res.resolved_grade) {
        setGrade(res.resolved_grade);
      }
      if (!examPack.trim() && res.suggested_exam_pack) {
        setExamPack(res.suggested_exam_pack);
      }
      if (!createNewSubject) {
        if (res.matched_subject_id) {
          setSubjectId(res.matched_subject_id);
        } else if (res.detected_subject_name) {
          setCreateNewSubject(true);
          setNewSubName(res.detected_subject_name);
          setNewSubTts(res.detected_subject_name.toLowerCase() === "tiếng anh");
          const lowerName = res.detected_subject_name.toLowerCase();
          if (lowerName.includes("tin")) setNewSubIcon("💻");
          else if (lowerName.includes("công nghệ")) setNewSubIcon("⚙️");
          else if (lowerName.includes("khoa")) setNewSubIcon("🔬");
          else setNewSubIcon("📘");
        }
      }

      setStep(2);
      if (res.questions.length === 0) {
        showAlert(
          activeMode === "tools"
            ? "Công cụ offline chưa tách được câu trắc nghiệm 4 đáp án — thử chuyển sang AI nhé!"
            : "AI không tạo được câu hỏi nào từ đoạn nội dung này.",
          { type: "warning" },
        );
      } else {
        showAlert(`Đã phân tích được ${res.questions.length} câu hỏi! Hãy duyệt lại trước khi lưu.`, {
          type: "success",
        });
      }
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Phân tích đề thi thất bại.", { type: "error" });
    } finally {
      setAnalyzing(false);
    }
  };

  const handleCommit = async () => {
    const approved = items.filter((it) => it.selected && it.prompt.trim() && it.options.every((o) => o.trim()));
    if (approved.length === 0) {
      showAlert("Vui lòng chọn ít nhất 1 câu hỏi hợp lệ (đủ nội dung và 4 đáp án).", {
        type: "warning",
      });
      return;
    }
    if (createNewSubject && !newSubName.trim()) {
      showAlert("Vui lòng nhập tên môn học mới.", { type: "warning" });
      return;
    }
    if (!createNewSubject && !subjectId) {
      showAlert("Vui lòng chọn môn học hoặc bật Tạo môn nhanh.", { type: "warning" });
      return;
    }
    if (!examPack.trim()) {
      showAlert("Vui lòng đặt tên bộ đề ôn thi.", { type: "warning" });
      return;
    }

    setCommitting(true);
    try {
      const palette = NEW_SUBJECT_COLORS[newSubColorIdx] ?? NEW_SUBJECT_COLORS[0];
      const res = await api.smartImportCommit({
        subject_id: createNewSubject ? undefined : subjectId,
        new_subject: createNewSubject
          ? {
              name: newSubName.trim(),
              icon: newSubIcon,
              color: palette.color,
              bg: palette.bg,
              tts_enabled: newSubTts,
            }
          : undefined,
        grade_group: grade,
        exam_pack: examPack.trim(),
        source: analysis?.mode === "ai" ? "ai" : "import",
        assign_child_ids: assignChildIds,
        pin_exam_pack: assignChildIds.length > 0 && pinExamPack,
        questions: approved.map((q) => ({
          topic: q.topic || "Ôn thi",
          prompt: q.prompt.trim(),
          options: q.options.map((o) => o.trim()),
          answer_index: q.answer_index,
          explain: q.explain.trim(),
          tts_text: q.tts_text,
          image_url: q.image_url,
        })),
      });
      showAlert(
        `Đã lưu ${res.saved_count} câu vào bộ đề "${res.exam_pack}"${res.pinned ? " và ghim ưu tiên cho bé!" : "!"}`,
        { type: "success", durationMs: 4500 },
      );
      resetAll();
      onImported();
      onClose();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không lưu được bộ đề.", { type: "error" });
    } finally {
      setCommitting(false);
    }
  };

  const toggleChild = (cid: string) => {
    setAssignChildIds((prev) =>
      prev.includes(cid) ? prev.filter((x) => x !== cid) : [...prev, cid],
    );
  };

  const updateItem = (idx: number, patch: Partial<StagingItem>) => {
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)));
  };

  const updateOption = (idx: number, optIdx: number, val: string) => {
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== idx) return it;
        const nextOpts = [...it.options];
        nextOpts[optIdx] = val;
        return { ...it, options: nextOpts };
      }),
    );
  };

  return (
    <Modal
      open={open}
      wide
      title={step === 1 ? "Import đề thi thông minh (Tools + AI)" : "Duyệt câu hỏi trước khi lưu"}
      onClose={handleClose}
      footer={
        step === 1 ? (
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={handleClose}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={analyzing}
              onClick={() => void runAnalyze()}
            >
              {analyzing ? "Đang phân tích..." : "Phân tích đề thi →"}
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={committing}
              onClick={() => setStep(1)}
            >
              ← Sửa thiết lập
            </button>
            <button type="button" className="btn btn-sm btn-ghost" disabled={committing} onClick={handleClose}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-green"
              disabled={committing || selectedCount === 0}
              onClick={() => void handleCommit()}
            >
              <Check size={14} />
              {committing ? "Đang lưu..." : `Lưu ${selectedCount} câu vào kho`}
            </button>
          </>
        )
      }
    >
      {step === 1 ? (
        <>
          {/* Mode selector */}
          <div>
            <label className="field-label">Chế độ đọc & tạo câu hỏi</label>
            <div className="import-mode-grid">
              <button
                type="button"
                className={`import-mode-card ${mode === "tools" ? "active" : ""}`}
                onClick={() => setMode("tools")}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 800, fontSize: "0.82rem", color: "var(--pipo-pink)" }}>
                  <Zap size={14} /> Công cụ Offline
                </div>
                <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: 4, fontWeight: 600 }}>
                  Miễn phí, nhanh, trích trắc nghiệm A/B/C/D & ảnh từ .docx/.pdf/.csv/.json
                </div>
              </button>
              <button
                type="button"
                className={`import-mode-card ${mode === "ai" ? "active" : ""}`}
                onClick={() => setMode("ai")}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 800, fontSize: "0.82rem", color: "var(--pipo-blue)" }}>
                  <Sparkles size={14} /> AI Multimodal
                </div>
                <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: 4, fontWeight: 600 }}>
                  Đọc đề tự luận, Đúng/Sai, điền khuyết, ảnh chụp, PDF minh họa
                </div>
              </button>
            </div>
            {mode === "ai" ? (
              <div className="list-item" style={{ marginTop: 8, gap: 8 }}>
                {!aiConfigured ? (
                  <p className="onboard-hint" style={{ color: "var(--pipo-orange)", margin: 0 }}>
                    Chưa có kết nối AI nào đang bật — vui lòng thêm API Key trong tab Hệ thống.
                  </p>
                ) : (
                  <div className="grid-2">
                    <div className="grid-item">
                      <label className="field-label">Kết nối AI</label>
                      <select
                        className="pipo-select"
                        value={selectedConnId}
                        onChange={(e) => setSelectedConnId(e.target.value)}
                      >
                        <option value="">Tự động theo thứ tự ưu tiên</option>
                        {aiConnections
                          .filter((c) => c.enabled)
                          .map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name} ({c.model})
                            </option>
                          ))}
                      </select>
                    </div>
                    <div className="grid-item">
                      <label className="field-label">Mức suy nghĩ</label>
                      <select
                        className="pipo-select"
                        value={thinkingOverride}
                        onChange={(e) => setThinkingOverride(e.target.value as ThinkingLevel)}
                      >
                        {THINKING_OPTIONS.map((opt) => (
                          <option key={opt.value || "default"} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                )}
              </div>
            ) : null}
          </div>

          {/* File & text input */}
          <div>
            <label className="field-label">Chọn file đề cương (.docx, .pdf, .jpg, .png, .webp, .csv, .json)</label>
            <input
              type="file"
              aria-label="Chọn file đề cương"
              accept=".docx,.pdf,.jpg,.jpeg,.png,.webp,.csv,.json"
              className="pipo-input"
              onChange={(e) => {
                const picked = e.target.files?.[0] ?? null;
                setFile(picked);
                if (picked && !examPack.trim()) {
                  const base = picked.name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim();
                  setExamPack(base.slice(0, 80));
                }
              }}
            />
          </div>

          <div>
            <label className="field-label">Hoặc dán trực tiếp nội dung đề / CSV / JSON</label>
            <textarea
              rows={3}
              className="pipo-textarea"
              value={pastedText}
              onChange={(e) => setPastedText(e.target.value)}
              placeholder="Câu 1: 1 + 1 = ?&#10;A. 1   B. 2   C. 3   D. 4"
            />
          </div>

          <div className="grid-2">
            {isPdf ? (
              <div className="grid-item">
                <label className="field-label">Khoảng trang PDF</label>
                <input
                  className="pipo-input"
                  value={pageRange}
                  onChange={(e) => setPageRange(e.target.value)}
                  placeholder="Mặc định 10 trang đầu, VD: 1-5"
                />
              </div>
            ) : null}
            <div className="grid-item">
              <label className="field-label">Số câu tối đa (1–60)</label>
              <input
                type="number"
                min={1}
                max={60}
                className="pipo-input"
                value={maxQuestions}
                onChange={(e) => setMaxQuestions(Number(e.target.value) || 25)}
              />
            </div>
          </div>

          {/* Classification */}
          <div className="grid-2">
            <div className="grid-item">
              <label className="field-label">Cấp lớp</label>
              <select
                className="pipo-select"
                value={grade}
                onChange={(e) => {
                  setGrade(e.target.value);
                  setGradeTouched(true);
                }}
              >
                {ALL_GRADES.map((g) => (
                  <option key={g} value={g}>
                    {g}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid-item">
              <label className="field-label">Môn học</label>
              <select
                className="pipo-select"
                disabled={createNewSubject}
                value={subjectId}
                onChange={(e) => setSubjectId(e.target.value)}
              >
                {subjects.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.icon} {s.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="row-between">
            <span style={{ fontSize: "0.78rem", fontWeight: 700 }}>+ Tạo nhanh môn học mới khi lưu</span>
            <button
              type="button"
              className={`toggle ${createNewSubject ? "on" : ""}`}
              onClick={() => setCreateNewSubject((v) => !v)}
              aria-label="Tạo nhanh môn học mới"
            />
          </div>
          {createNewSubject ? (
            <div className="list-item" style={{ gap: 8 }}>
              <div className="grid-2">
                <div className="grid-item">
                  <label className="field-label">Tên môn mới</label>
                  <input
                    className="pipo-input"
                    value={newSubName}
                    onChange={(e) => setNewSubName(e.target.value)}
                    placeholder="VD: Tin học, Công nghệ..."
                  />
                </div>
                <div className="grid-item">
                  <label className="field-label">Biểu tượng</label>
                  <select className="pipo-select" value={newSubIcon} onChange={(e) => setNewSubIcon(e.target.value)}>
                    <option value="💻">💻 Tin học</option>
                    <option value="⚙️">⚙️ Công nghệ</option>
                    <option value="🔬">🔬 Khoa học</option>
                    <option value="📘">📘 Học tập</option>
                    <option value="🌱">🌱 Tự nhiên & XH</option>
                  </select>
                </div>
              </div>
              <div className="grid-2">
                <div className="grid-item">
                  <label className="field-label">Màu nhãn</label>
                  <select className="pipo-select" value={newSubColorIdx} onChange={(e) => setNewSubColorIdx(Number(e.target.value))}>
                    {NEW_SUBJECT_COLORS.map((c, i) => (
                      <option key={c.label} value={i}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid-item row-between" style={{ alignSelf: "end", paddingBottom: 6 }}>
                  <span style={{ fontSize: "0.76rem", fontWeight: 700 }}>Bật đọc TTS</span>
                  <button
                    type="button"
                    className={`toggle ${newSubTts ? "on" : ""}`}
                    onClick={() => setNewSubTts((v) => !v)}
                  />
                </div>
              </div>
            </div>
          ) : null}

          <div>
            <label className="field-label">Tên bộ đề ôn thi</label>
            <input
              className="pipo-input"
              value={examPack}
              onChange={(e) => setExamPack(e.target.value)}
              placeholder="VD: Đề cương HK1 Tin học 3"
            />
          </div>

          {/* Assign profiles + pin */}
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10, display: "flex", flexDirection: "column", gap: 8 }}>
            <label className="field-label" style={{ marginBottom: 0 }}>
              Gán ngay cho hồ sơ bé (tùy chọn)
            </label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {profiles.map((p) => {
                const active = assignChildIds.includes(p.id);
                return (
                  <button
                    key={p.id}
                    type="button"
                    className={`chip ${active ? "chip-active" : ""}`}
                    onClick={() => toggleChild(p.id)}
                  >
                    {p.avatar} {p.name} ({p.grade})
                  </button>
                );
              })}
            </div>
            <div className="row-between">
              <span style={{ fontSize: "0.78rem", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: 5 }}>
                <Pin size={13} /> Ghim ưu tiên bộ đề ôn thi này cho bé
              </span>
              <button
                type="button"
                disabled={assignChildIds.length === 0}
                className={`toggle ${assignChildIds.length > 0 && pinExamPack ? "on-pink" : ""}`}
                onClick={() => setPinExamPack((v) => !v)}
                aria-label="Ghim ưu tiên bộ đề ôn thi"
              />
            </div>
            <p className="onboard-hint">
              Khi ghim, TV sẽ ưu tiên ra câu hỏi từ bộ đề này trước. Sau kỳ thi bố mẹ tắt ghim trong tab Hồ sơ.
            </p>
          </div>
        </>
      ) : (
        <>
          {/* Staging Summary & quick controls */}
          <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span className="badge badge-green">
                Đã chọn {selectedCount}/{items.length} câu
              </span>
              {analysis?.page_count ? (
                <span className="badge badge-blue">
                  Trang {analysis.pages_processed.join(", ")}/{analysis.page_count}
                </span>
              ) : null}
              {missingImageCount > 0 ? (
                <span className="badge badge-orange">
                  {missingImageCount} câu thiếu ảnh
                </span>
              ) : null}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                onClick={() => setItems((prev) => prev.map((it) => ({ ...it, selected: true })))}
              >
                Chọn tất cả
              </button>
              {missingImageCount > 0 ? (
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  onClick={() =>
                    setItems((prev) =>
                      prev.map((it) => (it.needs_image && !it.image_url ? { ...it, selected: false } : it)),
                    )
                  }
                >
                  Bỏ chọn câu thiếu ảnh
                </button>
              ) : null}
            </div>
          </div>

          {/* AI Usage & Cost summary */}
          {analysis?.ai_usage ? (
            <div
              style={{
                background: "#F0F9FF",
                border: "1px solid #BAE6FD",
                color: "#0369A1",
                borderRadius: 14,
                padding: "8px 12px",
                fontSize: "0.75rem",
                fontWeight: 700,
              }}
            >
              ✨ {analysis.ai_usage.connection_name ?? analysis.ai_usage.provider} ({analysis.ai_usage.model}
              {analysis.ai_usage.thinking_level ? ` • suy nghĩ: ${analysis.ai_usage.thinking_level}` : ""}) •{" "}
              {analysis.ai_usage.input_tokens.toLocaleString("vi-VN")}/
              {analysis.ai_usage.output_tokens.toLocaleString("vi-VN")} tokens
              {analysis.ai_usage.cost_usd !== null && analysis.ai_usage.cost_usd !== undefined
                ? ` • ~$${analysis.ai_usage.cost_usd.toFixed(4)} (~${(analysis.ai_usage.cost_vnd ?? 0).toLocaleString("vi-VN")}đ)`
                : " • (chưa có giá model)"}
            </div>
          ) : null}

          {/* Warnings */}
          {analysis && analysis.warnings.length > 0 ? (
            <div className="import-warning-box">
              {analysis.warnings.map((w, i) => (
                <div key={i} style={{ display: "flex", gap: 6, alignItems: "flex-start" }}>
                  <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          ) : null}

          {analysis?.mode === "tools" && items.length === 0 ? (
            <div className="list-item" style={{ alignItems: "center", textAlign: "center", gap: 10 }}>
              <div style={{ fontSize: "0.84rem", fontWeight: 700 }}>
                Chế độ Offline không tách được câu trắc nghiệm 4 đáp án từ tệp này (có thể là tự luận, Đúng/Sai hoặc ảnh scan).
              </div>
              <button
                type="button"
                className="btn btn-sm btn-pink"
                disabled={analyzing}
                onClick={() => void runAnalyze("ai")}
              >
                <Sparkles size={14} /> {analyzing ? "Đang gọi AI..." : "Thử phân tích lại bằng AI"}
              </button>
            </div>
          ) : null}

          {/* Quick classification adjustment */}
          <div className="list-item" style={{ gap: 8 }}>
            <div className="grid-2">
              <div className="grid-item">
                <label className="field-label">Tên bộ đề</label>
                <input
                  className="pipo-input"
                  value={examPack}
                  onChange={(e) => setExamPack(e.target.value)}
                />
              </div>
              <div className="grid-item">
                <label className="field-label">Lớp</label>
                <select className="pipo-select" value={grade} onChange={(e) => setGrade(e.target.value)}>
                  {ALL_GRADES.map((g) => (
                    <option key={g} value={g}>
                      {g}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="grid-2">
              <div className="grid-item">
                <label className="field-label">
                  Môn học {createNewSubject ? "(tạo mới)" : ""}
                </label>
                {createNewSubject ? (
                  <input
                    className="pipo-input"
                    value={newSubName}
                    onChange={(e) => setNewSubName(e.target.value)}
                    placeholder="Tên môn mới"
                  />
                ) : (
                  <select className="pipo-select" value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
                    {subjects.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.icon} {s.name}
                      </option>
                    ))}
                  </select>
                )}
              </div>
              <div className="grid-item row-between" style={{ alignSelf: "end", paddingBottom: 6 }}>
                <span style={{ fontSize: "0.75rem", fontWeight: 700 }}>Tạo môn mới</span>
                <button
                  type="button"
                  className={`toggle ${createNewSubject ? "on" : ""}`}
                  onClick={() => setCreateNewSubject((v) => !v)}
                />
              </div>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
              <span style={{ fontSize: "0.74rem", fontWeight: 700, color: "var(--text-muted)" }}>Gán bé:</span>
              {profiles.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className={`chip ${assignChildIds.includes(p.id) ? "chip-active" : ""}`}
                  onClick={() => toggleChild(p.id)}
                  style={{ padding: "4px 10px", fontSize: "0.72rem" }}
                >
                  {p.avatar} {p.name}
                </button>
              ))}
              {assignChildIds.length > 0 ? (
                <button
                  type="button"
                  className={`chip ${pinExamPack ? "chip-active" : ""}`}
                  onClick={() => setPinExamPack((v) => !v)}
                  style={{ padding: "4px 10px", fontSize: "0.72rem" }}
                >
                  <Pin size={12} /> {pinExamPack ? "Đang ghim" : "Không ghim"}
                </button>
              ) : null}
            </div>
          </div>

          {/* Staging question cards */}
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {items.map((q, idx) => (
              <div key={idx} className={`staging-q-card ${q.selected ? "" : "unchecked"}`}>
                <div className="row-between" style={{ flexWrap: "wrap", gap: 6 }}>
                  <label style={{ display: "inline-flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: "0.8rem", fontWeight: 800 }}>
                    <input
                      type="checkbox"
                      checked={q.selected}
                      onChange={(e) => updateItem(idx, { selected: e.target.checked })}
                      style={{ accentColor: "var(--pipo-pink)", width: 16, height: 16 }}
                    />
                    Câu {idx + 1}
                  </label>
                  <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                    {q.needs_answer_review ? (
                      <span className="badge badge-orange">⚠️ Kiểm tra đáp án</span>
                    ) : null}
                    {q.needs_image && !q.image_url ? (
                      <span className="badge badge-pink">🖼️ Thiếu ảnh</span>
                    ) : null}
                  </div>
                </div>

                {/* Image preview / picker */}
                {q.image_url ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-start" }}>
                    <img src={q.image_url} alt={`Minh họa câu ${idx + 1}`} className="question-thumb" />
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ padding: "4px 8px", fontSize: "0.7rem" }}
                      onClick={() => updateItem(idx, { image_url: null })}
                    >
                      Gỡ ảnh
                    </button>
                  </div>
                ) : null}

                {extractedImageEntries.length > 0 ? (
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <ImageIcon size={13} color="var(--text-muted)" />
                    <select
                      className="pipo-select"
                      style={{ padding: "6px 10px", fontSize: "0.74rem" }}
                      value={q.image_url ?? ""}
                      onChange={(e) => updateItem(idx, { image_url: e.target.value || null })}
                    >
                      <option value="">Không gắn ảnh</option>
                      {extractedImageEntries.map(([ref, url]) => (
                        <option key={ref} value={url}>
                          Ảnh {ref}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : null}

                <textarea
                  rows={2}
                  className="pipo-textarea"
                  value={q.prompt}
                  onChange={(e) => updateItem(idx, { prompt: e.target.value })}
                  aria-label={`Nội dung câu ${idx + 1}`}
                />

                <div className="grid-2">
                  {["A", "B", "C", "D"].map((lbl, oIdx) => {
                    const isAns = q.answer_index === oIdx;
                    return (
                      <div key={lbl} className="grid-item" style={{ display: "flex", gap: 5, alignItems: "center" }}>
                        <button
                          type="button"
                          onClick={() => updateItem(idx, { answer_index: oIdx, needs_answer_review: false })}
                          style={{
                            width: 28,
                            height: 28,
                            borderRadius: 8,
                            border: isAns ? "1.5px solid var(--pipo-green)" : "1.5px solid var(--border)",
                            background: isAns ? "var(--pipo-green)" : "var(--background)",
                            color: isAns ? "#fff" : "var(--text-main)",
                            fontSize: "0.74rem",
                            fontWeight: 900,
                            cursor: "pointer",
                            flexShrink: 0,
                          }}
                          title={`Đặt ${lbl} là đáp án đúng`}
                        >
                          {lbl}
                        </button>
                        <input
                          className="pipo-input"
                          style={{ padding: "7px 10px", fontSize: "0.78rem" }}
                          value={q.options[oIdx] ?? ""}
                          onChange={(e) => updateOption(idx, oIdx, e.target.value)}
                        />
                      </div>
                    );
                  })}
                </div>

                <input
                  className="pipo-input"
                  style={{ padding: "7px 10px", fontSize: "0.76rem" }}
                  placeholder="Giải thích ngắn (tùy chọn)"
                  value={q.explain}
                  onChange={(e) => updateItem(idx, { explain: e.target.value })}
                />
              </div>
            ))}
          </div>

          {items.length === 0 ? (
            <div style={{ textAlign: "center", fontSize: "0.78rem", color: "var(--text-muted)", display: "flex", alignItems: "center", justifyContent: "center", gap: 6 }}>
              <Upload size={14} /> Chưa có câu hỏi để duyệt.
            </div>
          ) : null}
        </>
      )}
    </Modal>
  );
}
