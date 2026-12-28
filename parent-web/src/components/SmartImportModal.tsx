import { useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  FileText,
  Image as ImageIcon,
  Pin,
  Sparkles,
  Upload,
  Zap,
} from "lucide-react";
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
import { InfoTipButton } from "./InfoTip";
import { Modal } from "./Modal";
import { NumberInput } from "./NumberInput";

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
  { value: "", label: "Theo kết nối" },
  { value: "low", label: "Thấp (nhanh, rẻ)" },
  { value: "medium", label: "Trung bình" },
  { value: "high", label: "Cao (Toán khó)" },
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
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Step & mode
  const [step, setStep] = useState<1 | 2>(1);
  const [mode, setMode] = useState<"tools" | "ai">("tools");
  const [sourceTab, setSourceTab] = useState<"file" | "paste">("file");
  const [selectedConnId, setSelectedConnId] = useState("");
  const [thinkingOverride, setThinkingOverride] = useState<ThinkingLevel>("");
  const [analyzing, setAnalyzing] = useState(false);
  const [committing, setCommitting] = useState(false);

  // On-demand (i) info popovers (replaces verbose permanent notes)
  const [infoMode, setInfoMode] = useState(false);
  const [infoSource, setInfoSource] = useState(false);
  const [infoPin, setInfoPin] = useState(false);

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
    setSourceTab("file");
    setSelectedConnId("");
    setThinkingOverride("");
    setAnalyzing(false);
    setCommitting(false);
    setInfoMode(false);
    setInfoSource(false);
    setInfoPin(false);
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
      showAlert("Chưa cấu hình AI API Key trong mục Hệ thống (hoặc chọn Offline).", {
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

      if (
        !gradeTouched &&
        res.detected_grade &&
        ALL_GRADES.includes(res.detected_grade as (typeof ALL_GRADES)[number])
      ) {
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
            ? "Chế độ Offline chưa tách được câu trắc nghiệm 4 đáp án — thử chuyển sang AI nhé!"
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
    const approved = items.filter(
      (it) => it.selected && it.prompt.trim() && it.options.every((o) => o.trim()),
    );
    if (approved.length === 0) {
      showAlert("Vui lòng chọn ít nhất 1 câu hỏi hợp lệ (đủ nội dung và 4 đáp án).", {
        type: "warning",
      });
      return;
    }
    const unreviewed = items.flatMap((it, i) => (approved.includes(it) && it.needs_answer_review ? [i + 1] : []));
    if (unreviewed.length > 0) {
      const shownList = unreviewed.slice(0, 5).join(", ") + (unreviewed.length > 5 ? "..." : "");
      showAlert(
        `Còn ${unreviewed.length} câu chưa xác nhận đáp án đúng (câu ${shownList}). Hãy bấm A/B/C/D để chọn, hoặc bỏ tick câu đó.`,
        { type: "warning", durationMs: 6000 },
      );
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
      wide={step === 2}
      title={step === 1 ? "Import đề thi" : "Duyệt câu hỏi trước khi lưu"}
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
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={committing}
              onClick={handleClose}
            >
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
          {/* Analysis mode — compact segmented control + (i) */}
          <div>
            <div className="label-row">
              <label className="field-label">Chế độ phân tích</label>
              <InfoTipButton
                open={infoMode}
                label="Giải thích chế độ phân tích"
                onToggle={() => setInfoMode((v) => !v)}
              />
            </div>
            <div className="segmented segmented-2">
              <button
                type="button"
                className={`seg-btn ${mode === "tools" ? "active-pink" : ""}`}
                onClick={() => setMode("tools")}
              >
                <Zap size={13} /> Offline
              </button>
              <button
                type="button"
                className={`seg-btn ${mode === "ai" ? "active-pink" : ""}`}
                onClick={() => setMode("ai")}
              >
                <Sparkles size={13} /> AI Multimodal
              </button>
            </div>
            {infoMode ? (
              <div className="tip-box">
                <strong>Offline:</strong> Miễn phí, nhanh, trích trắc nghiệm A/B/C/D &amp; ảnh từ
                file .docx/.pdf/.csv/.json.
                <br />
                <strong>AI Multimodal:</strong> Đọc tự luận, Đúng/Sai, điền khuyết, ảnh chụp đề và
                PDF minh họa.
              </div>
            ) : null}
            {mode === "ai" ? (
              <div className="list-item" style={{ marginTop: 8, gap: 8 }}>
                {!aiConfigured ? (
                  <div style={{ fontSize: "0.73rem", fontWeight: 700, color: "var(--pipo-orange)" }}>
                    Chưa có kết nối AI đang bật — thêm API Key ở tab Hệ thống.
                  </div>
                ) : (
                  <div className="grid-2">
                    <div className="grid-item">
                      <label className="field-label">Kết nối AI</label>
                      <select
                        className="pipo-select pipo-input-sm"
                        value={selectedConnId}
                        onChange={(e) => setSelectedConnId(e.target.value)}
                      >
                        <option value="">Tự động theo ưu tiên</option>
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
                        className="pipo-select pipo-input-sm"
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

          {/* Source — File dropzone OR Paste textarea + (i) */}
          <div>
            <div className="label-row">
              <label className="field-label">Nguồn đề thi</label>
              <InfoTipButton
                open={infoSource}
                label="Định dạng tệp hỗ trợ"
                onToggle={() => setInfoSource((v) => !v)}
              />
            </div>
            <div className="segmented segmented-2" style={{ marginBottom: 8 }}>
              <button
                type="button"
                className={`seg-btn ${sourceTab === "file" ? "active" : ""}`}
                onClick={() => setSourceTab("file")}
              >
                <Upload size={13} /> Tải tệp lên
              </button>
              <button
                type="button"
                className={`seg-btn ${sourceTab === "paste" ? "active" : ""}`}
                onClick={() => setSourceTab("paste")}
              >
                <FileText size={13} /> Dán nội dung
              </button>
            </div>
            {infoSource ? (
              <div className="tip-box" style={{ marginTop: 0, marginBottom: 8 }}>
                Hỗ trợ tệp: <code>.docx</code>, <code>.pdf</code>, <code>.jpg</code>,{" "}
                <code>.png</code>, <code>.webp</code>, <code>.csv</code>, <code>.json</code>.
              </div>
            ) : null}

            <input
              ref={fileInputRef}
              type="file"
              aria-label="Chọn file đề cương"
              accept=".docx,.pdf,.jpg,.jpeg,.png,.webp,.csv,.json"
              className="sr-only"
              onChange={(e) => {
                const picked = e.target.files?.[0] ?? null;
                setFile(picked);
                if (picked && !examPack.trim()) {
                  const base = picked.name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim();
                  setExamPack(base.slice(0, 80));
                }
              }}
            />

            {sourceTab === "file" ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <button
                  type="button"
                  className={`upload-drop ${file ? "has-file" : ""}`}
                  onClick={() => fileInputRef.current?.click()}
                >
                  {file ? <Check size={18} /> : <Upload size={18} />}
                  <span
                    style={{
                      fontSize: "0.8rem",
                      fontWeight: 800,
                      color: file ? "#166534" : "var(--text-strong)",
                      wordBreak: "break-word",
                    }}
                  >
                    {file ? file.name : "Chạm để chọn file đề cương"}
                  </span>
                  <span style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--text-muted)" }}>
                    {file ? "Chạm để đổi tệp khác" : "DOCX · PDF · Ảnh · CSV · JSON"}
                  </span>
                </button>
                {isPdf ? (
                  <div>
                    <label className="field-label">Khoảng trang PDF</label>
                    <input
                      className="pipo-input pipo-input-sm"
                      value={pageRange}
                      onChange={(e) => setPageRange(e.target.value)}
                      placeholder="Mặc định 10 trang đầu, VD: 1-5"
                    />
                  </div>
                ) : null}
              </div>
            ) : (
              <textarea
                rows={3}
                className="pipo-textarea pipo-input-sm"
                value={pastedText}
                onChange={(e) => setPastedText(e.target.value)}
                placeholder={"Câu 1: 1 + 1 = ?\nA. 1   B. 2   C. 3   D. 4"}
              />
            )}
          </div>

          {/* Classification */}
          <div className="grid-2">
            <div className="grid-item">
              <label className="field-label">Cấp lớp</label>
              <select
                className="pipo-select pipo-input-sm"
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
                className="pipo-select pipo-input-sm"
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
            <span style={{ fontSize: "0.76rem", fontWeight: 700 }}>+ Tạo nhanh môn học mới</span>
            <button
              type="button"
              className={`toggle toggle-sm ${createNewSubject ? "on" : ""}`}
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
                    className="pipo-input pipo-input-sm"
                    value={newSubName}
                    onChange={(e) => setNewSubName(e.target.value)}
                    placeholder="VD: Tin học..."
                  />
                </div>
                <div className="grid-item">
                  <label className="field-label">Biểu tượng</label>
                  <select
                    className="pipo-select pipo-input-sm"
                    value={newSubIcon}
                    onChange={(e) => setNewSubIcon(e.target.value)}
                  >
                    <option value="💻">💻 Tin học</option>
                    <option value="⚙️">⚙️ Công nghệ</option>
                    <option value="🔬">🔬 Khoa học</option>
                    <option value="📘">📘 Học tập</option>
                    <option value="🌱">🌱 Tự nhiên &amp; XH</option>
                  </select>
                </div>
              </div>
              <div className="grid-2">
                <div className="grid-item">
                  <label className="field-label">Màu nhãn</label>
                  <select
                    className="pipo-select pipo-input-sm"
                    value={newSubColorIdx}
                    onChange={(e) => setNewSubColorIdx(Number(e.target.value))}
                  >
                    {NEW_SUBJECT_COLORS.map((c, i) => (
                      <option key={c.label} value={i}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid-item row-between" style={{ alignSelf: "end", paddingBottom: 5 }}>
                  <span style={{ fontSize: "0.74rem", fontWeight: 700 }}>Đọc TTS</span>
                  <button
                    type="button"
                    className={`toggle toggle-sm ${newSubTts ? "on" : ""}`}
                    onClick={() => setNewSubTts((v) => !v)}
                  />
                </div>
              </div>
            </div>
          ) : null}

          <div className="grid-2">
            <div className="grid-item">
              <label className="field-label">Tên bộ đề</label>
              <input
                className="pipo-input pipo-input-sm"
                value={examPack}
                onChange={(e) => setExamPack(e.target.value)}
                placeholder="VD: Tin học 3 HK1"
              />
            </div>
            <div className="grid-item">
              <label className="field-label" htmlFor="imp-max-q">
                Số câu tối đa
              </label>
              <NumberInput
                id="imp-max-q"
                min={1}
                max={60}
                fallback={25}
                className="pipo-input pipo-input-sm"
                value={maxQuestions}
                onChange={setMaxQuestions}
                placeholder="1–60"
              />
            </div>
          </div>

          {/* Assign profiles + pin with (i) */}
          <div
            style={{
              borderTop: "1px solid var(--divider)",
              paddingTop: 10,
              display: "flex",
              flexDirection: "column",
              gap: 8,
            }}
          >
            <div className="row-between" style={{ flexWrap: "wrap", gap: 6 }}>
              <label className="field-label" style={{ marginBottom: 0 }}>
                Gán cho bé
              </label>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                {profiles.map((p) => {
                  const active = assignChildIds.includes(p.id);
                  return (
                    <button
                      key={p.id}
                      type="button"
                      className={`chip ${active ? "chip-active" : ""}`}
                      style={{ padding: "4px 10px", fontSize: "0.71rem" }}
                      onClick={() => toggleChild(p.id)}
                    >
                      {p.avatar} {p.name}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="row-between">
              <div style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                <Pin size={13} color="var(--pipo-pink)" />
                <span style={{ fontSize: "0.76rem", fontWeight: 700, color: "var(--text-strong)" }}>
                  Ghim ưu tiên bộ đề
                </span>
                <InfoTipButton
                  open={infoPin}
                  label="Giải thích ghim ưu tiên"
                  onToggle={() => setInfoPin((v) => !v)}
                />
              </div>
              <button
                type="button"
                disabled={assignChildIds.length === 0}
                className={`toggle toggle-sm ${assignChildIds.length > 0 && pinExamPack ? "on-pink" : ""}`}
                onClick={() => setPinExamPack((v) => !v)}
                aria-label="Ghim ưu tiên bộ đề ôn thi"
              />
            </div>
            {infoPin ? (
              <div className="tip-box" style={{ marginTop: 0 }}>
                Khi ghim, TV ưu tiên ra câu hỏi từ bộ đề này trước. Sau kỳ thi vào tab{" "}
                <strong>Hồ sơ → Bài tập</strong> để tắt ghim.
              </div>
            ) : null}
          </div>
        </>
      ) : (
        <>
          {/* Staging Summary & quick controls */}
          <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <span className="badge badge-green">
                Đã chọn {selectedCount}/{items.length} câu
              </span>
              {analysis?.page_count ? (
                <span className="badge badge-blue">
                  Trang {analysis.pages_processed.join(", ")}/{analysis.page_count}
                </span>
              ) : null}
              {missingImageCount > 0 ? (
                <span className="badge badge-orange">{missingImageCount} câu thiếu ảnh</span>
              ) : null}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-xs btn-ghost"
                onClick={() => setItems((prev) => prev.map((it) => ({ ...it, selected: true })))}
              >
                Chọn tất cả
              </button>
              {missingImageCount > 0 ? (
                <button
                  type="button"
                  className="btn btn-xs btn-ghost"
                  onClick={() =>
                    setItems((prev) =>
                      prev.map((it) =>
                        it.needs_image && !it.image_url ? { ...it, selected: false } : it,
                      ),
                    )
                  }
                >
                  Bỏ câu thiếu ảnh
                </button>
              ) : null}
            </div>
          </div>

          {analysis?.ai_usage ? (
            <div className="tip-box" style={{ marginTop: 0 }}>
              {analysis.ai_usage.connection_name ?? analysis.ai_usage.provider} (
              {analysis.ai_usage.model}
              {analysis.ai_usage.thinking_level
                ? ` · suy nghĩ: ${analysis.ai_usage.thinking_level}`
                : ""}
              ) · {analysis.ai_usage.input_tokens.toLocaleString("vi-VN")}/
              {analysis.ai_usage.output_tokens.toLocaleString("vi-VN")} tokens
              {analysis.ai_usage.cost_usd !== null && analysis.ai_usage.cost_usd !== undefined
                ? ` · ~$${analysis.ai_usage.cost_usd.toFixed(4)} (~${(analysis.ai_usage.cost_vnd ?? 0).toLocaleString("vi-VN")}đ)`
                : ""}
            </div>
          ) : null}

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
              <div style={{ fontSize: "0.82rem", fontWeight: 700 }}>
                Chế độ Offline chưa tách được trắc nghiệm 4 đáp án (có thể là tự luận hoặc ảnh scan).
              </div>
              <button
                type="button"
                className="btn btn-sm btn-pink"
                disabled={analyzing}
                onClick={() => void runAnalyze("ai")}
              >
                <Sparkles size={14} /> {analyzing ? "Đang gọi AI..." : "Thử lại bằng AI"}
              </button>
            </div>
          ) : null}

          {/* Quick classification adjustment */}
          <div className="list-item" style={{ gap: 8 }}>
            <div className="grid-2">
              <div className="grid-item">
                <label className="field-label">Tên bộ đề</label>
                <input
                  className="pipo-input pipo-input-sm"
                  value={examPack}
                  onChange={(e) => setExamPack(e.target.value)}
                />
              </div>
              <div className="grid-item">
                <label className="field-label">Lớp</label>
                <select
                  className="pipo-select pipo-input-sm"
                  value={grade}
                  onChange={(e) => setGrade(e.target.value)}
                >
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
                    className="pipo-input pipo-input-sm"
                    value={newSubName}
                    onChange={(e) => setNewSubName(e.target.value)}
                    placeholder="Tên môn mới"
                  />
                ) : (
                  <select
                    className="pipo-select pipo-input-sm"
                    value={subjectId}
                    onChange={(e) => setSubjectId(e.target.value)}
                  >
                    {subjects.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.icon} {s.name}
                      </option>
                    ))}
                  </select>
                )}
              </div>
              <div className="grid-item row-between" style={{ alignSelf: "end", paddingBottom: 5 }}>
                <span style={{ fontSize: "0.74rem", fontWeight: 700 }}>Tạo môn mới</span>
                <button
                  type="button"
                  className={`toggle toggle-sm ${createNewSubject ? "on" : ""}`}
                  onClick={() => setCreateNewSubject((v) => !v)}
                />
              </div>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
              <span style={{ fontSize: "0.72rem", fontWeight: 700, color: "var(--text-muted)" }}>
                Gán bé:
              </span>
              {profiles.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className={`chip ${assignChildIds.includes(p.id) ? "chip-active" : ""}`}
                  onClick={() => toggleChild(p.id)}
                  style={{ padding: "4px 10px", fontSize: "0.71rem" }}
                >
                  {p.avatar} {p.name}
                </button>
              ))}
              {assignChildIds.length > 0 ? (
                <button
                  type="button"
                  className={`chip ${pinExamPack ? "chip-active" : ""}`}
                  onClick={() => setPinExamPack((v) => !v)}
                  style={{ padding: "4px 10px", fontSize: "0.71rem" }}
                >
                  <Pin size={11} /> {pinExamPack ? "Đang ghim" : "Không ghim"}
                </button>
              ) : null}
            </div>
          </div>

          {/* Staging question cards */}
          <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
            {items.map((q, idx) => (
              <div key={idx} className={`staging-q-card ${q.selected ? "" : "unchecked"}`}>
                <div className="row-between" style={{ flexWrap: "wrap", gap: 6 }}>
                  <label
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 7,
                      cursor: "pointer",
                      fontSize: "0.79rem",
                      fontWeight: 800,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={q.selected}
                      onChange={(e) => updateItem(idx, { selected: e.target.checked })}
                      style={{ accentColor: "var(--pipo-pink)", width: 15, height: 15 }}
                    />
                    Câu {idx + 1}
                  </label>
                  <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                    {q.needs_answer_review ? (
                      <span className="badge badge-orange">Chưa xác nhận đáp án</span>
                    ) : null}
                    {q.needs_image && !q.image_url ? (
                      <span className="badge badge-pink">Thiếu ảnh</span>
                    ) : null}
                  </div>
                </div>

                {q.image_url ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-start" }}>
                    <img src={q.image_url} alt={`Minh họa câu ${idx + 1}`} className="question-thumb" />
                    <button
                      type="button"
                      className="btn btn-xs btn-ghost"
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
                      className="pipo-select pipo-input-sm"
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
                  className="pipo-textarea pipo-input-sm"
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
                            width: 26,
                            height: 26,
                            borderRadius: 8,
                            border: isAns ? "1.5px solid var(--pipo-green)" : "1.5px solid var(--border)",
                            background: isAns ? "var(--pipo-green)" : "var(--background)",
                            color: isAns ? "#fff" : "var(--text-main)",
                            fontSize: "0.72rem",
                            fontWeight: 900,
                            cursor: "pointer",
                            flexShrink: 0,
                          }}
                          title={`Đặt ${lbl} là đáp án đúng`}
                        >
                          {lbl}
                        </button>
                        <input
                          className="pipo-input pipo-input-sm"
                          value={q.options[oIdx] ?? ""}
                          onChange={(e) => updateOption(idx, oIdx, e.target.value)}
                        />
                      </div>
                    );
                  })}
                </div>

                <input
                  className="pipo-input pipo-input-sm"
                  placeholder="Giải thích ngắn (tùy chọn)"
                  value={q.explain}
                  onChange={(e) => updateItem(idx, { explain: e.target.value })}
                />
              </div>
            ))}
          </div>

          {items.length === 0 ? (
            <div
              style={{
                textAlign: "center",
                fontSize: "0.78rem",
                color: "var(--text-muted)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 6,
              }}
            >
              <Upload size={14} /> Chưa có câu hỏi để duyệt.
            </div>
          ) : null}
        </>
      )}
    </Modal>
  );
}
