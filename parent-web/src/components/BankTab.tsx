import { useState } from "react";
import { Pin, Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import { ALL_GRADES } from "../constants/grades";
import type {
  AiConnection,
  AiGeneratedQuestion,
  AiUsageSummary,
  ChildProfile,
  ExamPackSummary,
  Question,
  Subject,
  ThinkingLevel,
} from "../types";
import { ConfirmModal, Modal } from "./Modal";
import { SmartImportModal } from "./SmartImportModal";

interface BankTabProps {
  subjects: Subject[];
  questions: Question[];
  profiles: ChildProfile[];
  examPacks: ExamPackSummary[];
  aiConnections: AiConnection[];
  aiConfigured: boolean;
  onRefresh: () => void;
}

const COLOR_PRESETS = [
  { label: "Tím nổi bật", color: "#8B5CF6", bg: "#EDE9FE" },
  { label: "Xanh lá PIPO", color: "#48B158", bg: "#DCFCE7" },
  { label: "Cam PIPO", color: "#F97316", bg: "#FFEDD5" },
  { label: "Hồng PIPO", color: "#E41E66", bg: "#FCE7F3" },
  { label: "Xanh dương", color: "#0284C7", bg: "#E0F2FE" },
];

export function BankTab({
  subjects,
  questions,
  profiles,
  examPacks,
  aiConnections,
  aiConfigured,
  onRefresh,
}: BankTabProps) {
  const { showAlert } = useAlert();
  const [filterSub, setFilterSub] = useState("all");
  const [filterGrade, setFilterGrade] = useState("all");
  const [filterPack, setFilterPack] = useState("all");
  const [search, setSearch] = useState("");
  const [deletePackTarget, setDeletePackTarget] = useState<string | null>(null);

  // Add Subject Modal
  const [subModalOpen, setSubModalOpen] = useState(false);
  const [subName, setSubName] = useState("");
  const [subIcon, setSubIcon] = useState("🔬");
  const [subColorIdx, setSubColorIdx] = useState(0);
  const [subTts, setSubTts] = useState(false);
  const [deleteSubTarget, setDeleteSubTarget] = useState<Subject | null>(null);

  // Add Question Modal
  const [qModalOpen, setQModalOpen] = useState(false);
  const [qSubId, setQSubId] = useState(subjects[0]?.id ?? "math");
  const [qGrade, setQGrade] = useState("Lớp 4");
  const [qTopic, setQTopic] = useState("Bố mẹ tự thêm");
  const [qPrompt, setQPrompt] = useState("");
  const [qOpts, setQOpts] = useState(["", "", "", ""]);
  const [qAns, setQAns] = useState(0);
  const [qExplain, setQExplain] = useState("");
  const [qTts, setQTts] = useState("");

  // Smart Import Modal
  const [impOpen, setImpOpen] = useState(false);

  // AI Generate Modal
  const [aiOpen, setAiOpen] = useState(false);
  const [aiSubId, setAiSubId] = useState(subjects[0]?.id ?? "geo");
  const [aiGrade, setAiGrade] = useState("Lớp 8");
  const [aiPrompt, setAiPrompt] = useState("5 câu trắc nghiệm Địa lý vùng biển đảo Việt Nam");
  const [aiCount, setAiCount] = useState(5);
  const [aiConnId, setAiConnId] = useState("");
  const [aiThinking, setAiThinking] = useState<ThinkingLevel>("");
  const [aiUsage, setAiUsage] = useState<AiUsageSummary | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiPreview, setAiPreview] = useState<AiGeneratedQuestion[]>([]);

  const filtered = questions.filter((q) => {
    if (filterSub !== "all" && q.subject_id !== filterSub) return false;
    if (filterGrade !== "all" && q.grade_group !== filterGrade) return false;
    if (filterPack !== "all" && (q.exam_pack || "") !== filterPack) return false;
    if (search.trim()) {
      const needle = search.trim().toLowerCase();
      if (
        !q.prompt.toLowerCase().includes(needle) &&
        !q.topic.toLowerCase().includes(needle) &&
        !(q.exam_pack || "").toLowerCase().includes(needle)
      ) {
        return false;
      }
    }
    return true;
  });

  const handleCreateSubject = async () => {
    if (!subName.trim()) {
      showAlert("Vui lòng nhập tên môn học mới.", { type: "warning" });
      return;
    }
    const palette = COLOR_PRESETS[subColorIdx] ?? COLOR_PRESETS[0];
    try {
      await api.createSubject({
        name: subName.trim(),
        icon: subIcon,
        color: palette.color,
        bg: palette.bg,
        tts_enabled: subTts,
      });
      setSubName("");
      setSubModalOpen(false);
      showAlert("Đã thêm môn học mới! Vào tab Hồ sơ để chỉnh tỉ trọng %.", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi thêm môn học", { type: "error" });
    }
  };

  const handleDeleteSubject = async () => {
    if (!deleteSubTarget) return;
    try {
      await api.deleteSubject(deleteSubTarget.id);
      if (filterSub === deleteSubTarget.id) setFilterSub("all");
      setDeleteSubTarget(null);
      showAlert("Đã xóa môn học tùy chỉnh.", { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được môn", { type: "error" });
    }
  };

  const handleCreateQuestion = async () => {
    if (!qPrompt.trim() || qOpts.some((o) => !o.trim())) {
      showAlert("Vui lòng nhập câu hỏi và đủ 4 đáp án A/B/C/D.", { type: "warning" });
      return;
    }
    try {
      await api.createQuestion({
        subject_id: qSubId || subjects[0]?.id || "math",
        grade_group: qGrade,
        topic: qTopic.trim() || "Tổng hợp",
        prompt: qPrompt.trim(),
        options: qOpts.map((o) => o.trim()),
        answer_index: qAns,
        explain: qExplain.trim(),
        tts_text: qTts.trim() || null,
      });
      setQPrompt("");
      setQOpts(["", "", "", ""]);
      setQExplain("");
      setQTts("");
      setQModalOpen(false);
      showAlert("Đã lưu câu hỏi mới vào ngân hàng!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi lưu câu hỏi", { type: "error" });
    }
  };

  const handleDeleteExamPack = async () => {
    if (!deletePackTarget) return;
    try {
      const res = await api.deleteExamPack(deletePackTarget);
      if (filterPack === deletePackTarget) setFilterPack("all");
      setDeletePackTarget(null);
      showAlert(`Đã xóa bộ đề (${res.deleted} câu hỏi).`, { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được bộ đề", { type: "error" });
    }
  };

  const handleAiGenerate = async (save: boolean) => {
    setAiLoading(true);
    try {
      const res = await api.aiGenerateQuestions({
        subject_id: aiSubId || subjects[0]?.id || "math",
        grade_group: aiGrade,
        prompt: aiPrompt,
        count: aiCount,
        save,
        connection_id: aiConnId || undefined,
        thinking_level: aiThinking || undefined,
      });
      setAiUsage(res.ai_usage ?? null);
      if (save) {
        showAlert(`Đã lưu ${res.saved_count} câu hỏi AI vào kho offline!`, { type: "success" });
        setAiPreview([]);
        setAiOpen(false);
        onRefresh();
      } else {
        setAiPreview(res.generated);
        showAlert(`AI đã sinh ${res.generated.length} câu xem trước!`, { type: "info" });
      }
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi AI sinh đề", { type: "error" });
    } finally {
      setAiLoading(false);
    }
  };

  const getSub = (id: string) => subjects.find((s) => s.id === id);

  return (
    <>
      {/* Subject Cards */}
      <div className="pipo-card">
        <div className="card-title">
          <span>Môn học ({subjects.length})</span>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSubModalOpen(true)}>
            <Plus size={14} /> Thêm môn mới
          </button>
        </div>
        <div className="grid-2">
          {subjects.map((s) => (
            <div
              key={s.id}
              className="grid-item"
              onClick={() => setFilterSub((cur) => (cur === s.id ? "all" : s.id))}
              style={{
                padding: 12,
                borderRadius: 18,
                border: filterSub === s.id ? "2px solid var(--pipo-pink)" : "1.5px solid var(--border)",
                background: "var(--surface)",
                cursor: "pointer",
              }}
            >
              <div className="row-between">
                <span
                  style={{
                    width: 34,
                    height: 34,
                    borderRadius: 12,
                    background: s.bg,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: "1.1rem",
                  }}
                >
                  {s.icon}
                </span>
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <span style={{ fontSize: "0.74rem", fontWeight: 800, color: s.color }}>
                    {s.question_count} câu
                  </span>
                  {!s.is_builtin ? (
                    <button
                      type="button"
                      aria-label={`Xóa môn ${s.name}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setDeleteSubTarget(s);
                      }}
                      style={{ border: "none", background: "transparent", color: "var(--text-muted)", cursor: "pointer", padding: 2 }}
                    >
                      <Trash2 size={13} />
                    </button>
                  ) : null}
                </div>
              </div>
              <div style={{ fontSize: "0.84rem", fontWeight: 800, marginTop: 8 }}>{s.name}</div>
              <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", fontWeight: 600 }}>
                {s.has_generator ? "Thuật toán + Ngân hàng" : s.tts_enabled ? "Ngân hàng + TTS" : "Môn tùy chỉnh"}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Action Buttons */}
      <div className="grid-3">
        <button
          type="button"
          className="btn btn-sm btn-pink"
          onClick={() => {
            setQSubId(filterSub !== "all" ? filterSub : (subjects[0]?.id ?? "math"));
            setQModalOpen(true);
          }}
        >
          <Plus size={14} /> Câu hỏi
        </button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setImpOpen(true)}>
          <Upload size={14} /> Import đề thi
        </button>
        <button type="button" className="btn btn-sm btn-green" onClick={() => setAiOpen(true)}>
          <Sparkles size={14} /> AI Sinh đề
        </button>
      </div>

      {/* Imported Exam Packs */}
      {examPacks.length > 0 ? (
        <div className="pipo-card" style={{ padding: 14, display: "flex", flexDirection: "column", gap: 8 }}>
          <div className="row-between">
            <span style={{ fontSize: "0.84rem", fontWeight: 800, display: "inline-flex", alignItems: "center", gap: 6 }}>
              <Pin size={14} color="var(--pipo-orange)" /> Bộ đề ôn thi đã import ({examPacks.length})
            </span>
            {filterPack !== "all" ? (
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                style={{ padding: "4px 8px" }}
                onClick={() => setFilterPack("all")}
              >
                Bỏ lọc
              </button>
            ) : null}
          </div>
          <div className="scroll-x">
            {examPacks.map((ep) => {
              const active = filterPack === ep.exam_pack;
              return (
                <div
                  key={`${ep.exam_pack}_${ep.subject_id}_${ep.grade_group}`}
                  className={`chip ${active ? "chip-active" : ""}`}
                  style={{ gap: 8, paddingRight: 8 }}
                >
                  <span
                    onClick={() => setFilterPack((cur) => (cur === ep.exam_pack ? "all" : ep.exam_pack))}
                    style={{ cursor: "pointer" }}
                  >
                    {ep.exam_pack} • {ep.question_count} câu
                    {ep.image_count > 0 ? ` (${ep.image_count} ảnh)` : ""}
                  </span>
                  <button
                    type="button"
                    aria-label={`Xóa bộ đề ${ep.exam_pack}`}
                    onClick={() => setDeletePackTarget(ep.exam_pack)}
                    style={{
                      border: "none",
                      background: "transparent",
                      color: "var(--text-muted)",
                      cursor: "pointer",
                      padding: 2,
                      display: "inline-flex",
                    }}
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}

      {/* Filters */}
      <div className="pipo-card" style={{ padding: 14, display: "flex", flexDirection: "column", gap: 10 }}>
        <input
          className="pipo-input"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Tìm nội dung hoặc chủ đề câu hỏi..."
        />
        <div className="scroll-x">
          <button
            type="button"
            className={`chip ${filterGrade === "all" ? "chip-active" : ""}`}
            onClick={() => setFilterGrade("all")}
          >
            Tất cả lớp
          </button>
          {ALL_GRADES.map((g) => (
            <button
              key={g}
              type="button"
              className={`chip ${filterGrade === g ? "chip-active" : ""}`}
              onClick={() => setFilterGrade(g)}
            >
              {g}
            </button>
          ))}
        </div>
      </div>

      {/* Question List */}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {filtered.length === 0 ? (
          <div className="pipo-card" style={{ textAlign: "center", color: "var(--text-muted)", fontSize: "0.82rem" }}>
            Không tìm thấy câu hỏi nào khớp bộ lọc.
          </div>
        ) : (
          filtered.map((q) => {
            const sub = getSub(q.subject_id);
            return (
              <div key={q.id} className="pipo-card" style={{ padding: 14, opacity: q.enabled ? 1 : 0.6 }}>
                <div className="row-between" style={{ marginBottom: 6, flexWrap: "wrap", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <span
                      className="badge"
                      style={{ background: sub?.bg ?? "#F1F5F9", color: sub?.color ?? "#334155" }}
                    >
                      {sub?.icon} {sub?.name ?? q.subject_id} • {q.grade_group}
                    </span>
                    {q.exam_pack ? (
                      <span className="badge badge-orange">
                        📌 {q.exam_pack}
                      </span>
                    ) : null}
                  </div>
                  <div style={{ display: "flex", gap: 8 }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ padding: "4px 8px" }}
                      onClick={() => {
                        void api.updateQuestion(q.id, { enabled: !q.enabled }).then(onRefresh);
                      }}
                    >
                      {q.enabled ? "Bật" : "Tắt"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger-soft"
                      style={{ padding: "4px 8px" }}
                      onClick={() => {
                        void api.deleteQuestion(q.id).then(() => {
                          showAlert("Đã xóa câu hỏi.", { type: "info" });
                          onRefresh();
                        });
                      }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
                {q.image_url ? (
                  <div style={{ margin: "6px 0" }}>
                    <img src={q.image_url} alt="Minh họa câu hỏi" className="question-thumb" />
                  </div>
                ) : null}
                <div style={{ fontSize: "0.86rem", fontWeight: 800, marginBottom: 4 }}>{q.prompt}</div>
                <div style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--pipo-green)" }}>
                  ✓ Đáp án đúng: {q.options[q.answer_index]}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Add Subject Modal */}
      <Modal
        open={subModalOpen}
        title="Thêm môn học mới"
        onClose={() => setSubModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSubModalOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleCreateSubject()}>
              Lưu môn học
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên môn học</label>
          <input
            className="pipo-input"
            value={subName}
            onChange={(e) => setSubName(e.target.value)}
            placeholder="Ví dụ: Khoa học tự nhiên, Tin học, Kỹ năng sống..."
          />
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Biểu tượng</label>
            <select className="pipo-select" value={subIcon} onChange={(e) => setSubIcon(e.target.value)}>
              <option value="🔬">🔬 Khoa học</option>
              <option value="💻">💻 Tin học</option>
              <option value="🎵">🎵 Âm nhạc</option>
              <option value="🌱">🌱 Kỹ năng sống</option>
              <option value="📚">📚 Văn học</option>
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label">Màu nhãn</label>
            <select className="pipo-select" value={subColorIdx} onChange={(e) => setSubColorIdx(Number(e.target.value))}>
              {COLOR_PRESETS.map((c, i) => (
                <option key={c.label} value={i}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="row-between">
          <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>Hỗ trợ đọc TTS câu hỏi</span>
          <button type="button" className={`toggle ${subTts ? "on" : ""}`} onClick={() => setSubTts((v) => !v)} />
        </div>
        <p className="onboard-hint">Môn học mới sẽ tự động xuất hiện ở thanh tỉ trọng % trong tab Hồ sơ.</p>
      </Modal>

      {/* Add Question Modal */}
      <Modal
        open={qModalOpen}
        title="Thêm câu hỏi trắc nghiệm"
        onClose={() => setQModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setQModalOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleCreateQuestion()}>
              Lưu câu hỏi
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Môn học</label>
            <select className="pipo-select" value={qSubId} onChange={(e) => setQSubId(e.target.value)}>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.icon} {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label">Cấp lớp</label>
            <select className="pipo-select" value={qGrade} onChange={(e) => setQGrade(e.target.value)}>
              {ALL_GRADES.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div>
          <label className="field-label">Chủ đề</label>
          <input className="pipo-input" value={qTopic} onChange={(e) => setQTopic(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Nội dung câu hỏi</label>
          <textarea rows={2} className="pipo-textarea" value={qPrompt} onChange={(e) => setQPrompt(e.target.value)} />
        </div>
        <div className="grid-2">
          {["A", "B", "C", "D"].map((lbl, idx) => (
            <div key={lbl} className="grid-item">
              <label className="field-label">Đáp án {lbl}</label>
              <input
                className="pipo-input"
                value={qOpts[idx]}
                onChange={(e) => {
                  const next = [...qOpts];
                  next[idx] = e.target.value;
                  setQOpts(next);
                }}
              />
            </div>
          ))}
        </div>
        <div>
          <label className="field-label">Đáp án đúng</label>
          <select className="pipo-select" value={qAns} onChange={(e) => setQAns(Number(e.target.value))}>
            <option value={0}>A</option>
            <option value={1}>B</option>
            <option value={2}>C</option>
            <option value={3}>D</option>
          </select>
        </div>
        <div>
          <label className="field-label">Giải thích ngắn khi bé chọn sai</label>
          <input className="pipo-input" value={qExplain} onChange={(e) => setQExplain(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Nội dung đọc TTS (tùy chọn)</label>
          <input className="pipo-input" value={qTts} onChange={(e) => setQTts(e.target.value)} placeholder="Từ/câu tiếng Anh để loa đọc" />
        </div>
      </Modal>

      {/* Smart Import Modal */}
      <SmartImportModal
        open={impOpen}
        subjects={subjects}
        profiles={profiles}
        aiConnections={aiConnections}
        aiConfigured={aiConfigured}
        onClose={() => setImpOpen(false)}
        onImported={onRefresh}
      />

      {/* AI Generate Modal */}
      <Modal
        open={aiOpen}
        title="AI Sinh bộ đề tự động"
        onClose={() => setAiOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAiOpen(false)}>
              Đóng
            </button>
            <button type="button" className="btn btn-sm btn-ghost" disabled={aiLoading} onClick={() => void handleAiGenerate(false)}>
              {aiLoading ? "Đang sinh..." : "Xem trước"}
            </button>
            <button type="button" className="btn btn-sm btn-green" disabled={aiLoading} onClick={() => void handleAiGenerate(true)}>
              Sinh & Lưu kho
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Môn học</label>
            <select className="pipo-select" value={aiSubId} onChange={(e) => setAiSubId(e.target.value)}>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.icon} {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label">Cấp lớp</label>
            <select className="pipo-select" value={aiGrade} onChange={(e) => setAiGrade(e.target.value)}>
              {ALL_GRADES.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div>
          <label className="field-label">Số lượng câu (1–30)</label>
          <input type="number" min={1} max={30} className="pipo-input" value={aiCount} onChange={(e) => setAiCount(Number(e.target.value) || 5)} />
        </div>
        <div>
          <label className="field-label">Yêu cầu sinh đề (Prompt)</label>
          <textarea rows={2} className="pipo-textarea" value={aiPrompt} onChange={(e) => setAiPrompt(e.target.value)} />
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Kết nối AI</label>
            <select className="pipo-select" value={aiConnId} onChange={(e) => setAiConnId(e.target.value)}>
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
              className="pipo-select"
              value={aiThinking}
              onChange={(e) => setAiThinking(e.target.value as ThinkingLevel)}
            >
              <option value="">Theo kết nối</option>
              <option value="low">Thấp (low)</option>
              <option value="medium">Trung bình (medium)</option>
              <option value="high">Cao (high)</option>
              <option value="xhigh">Rất cao (xhigh)</option>
              <option value="max">Tối đa (max)</option>
            </select>
          </div>
        </div>
        <p className="onboard-hint">Quản lý API Key (Gemini / OpenAI / Claude) ở tab Hệ thống. Đề lưu xong sẽ chạy 100% offline.</p>
        {aiUsage ? (
          <div
            style={{
              background: "#F0F9FF",
              border: "1px solid #BAE6FD",
              color: "#0369A1",
              borderRadius: 12,
              padding: "7px 10px",
              fontSize: "0.73rem",
              fontWeight: 700,
            }}
          >
            {aiUsage.model} • {aiUsage.input_tokens}/{aiUsage.output_tokens} tokens
            {aiUsage.cost_usd !== null && aiUsage.cost_usd !== undefined
              ? ` • ~$${aiUsage.cost_usd.toFixed(4)} (~${(aiUsage.cost_vnd ?? 0).toLocaleString("vi-VN")}đ)`
              : ""}
          </div>
        ) : null}
        {aiPreview.map((item, idx) => (
          <div key={idx} className="list-item">
            <div style={{ fontSize: "0.8rem", fontWeight: 800 }}>{item.prompt}</div>
            <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "var(--pipo-green)" }}>
              ✓ {item.options[item.answer_index]}
            </div>
          </div>
        ))}
      </Modal>

      <ConfirmModal
        open={Boolean(deleteSubTarget)}
        title="Xóa môn học?"
        message={`Xóa môn "${deleteSubTarget?.name ?? ""}" sẽ xóa luôn các câu hỏi thuộc môn này.`}
        confirmLabel="Xóa môn"
        onConfirm={() => void handleDeleteSubject()}
        onCancel={() => setDeleteSubTarget(null)}
      />

      <ConfirmModal
        open={Boolean(deletePackTarget)}
        title="Xóa bộ đề ôn thi?"
        message={`Xóa bộ đề "${deletePackTarget ?? ""}" sẽ xóa toàn bộ câu hỏi trong bộ đề này và tự động bỏ ghim khỏi hồ sơ các bé.`}
        confirmLabel="Xóa bộ đề"
        onConfirm={() => void handleDeleteExamPack()}
        onCancel={() => setDeletePackTarget(null)}
      />
    </>
  );
}
