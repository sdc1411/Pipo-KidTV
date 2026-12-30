import { useCallback, useEffect, useRef, useState } from "react";
import { CheckSquare, Download, Edit3, Pin, Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { ApiError, api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import { ALL_GRADES } from "../constants/grades";
import type {
  AiConnection,
  AiGeneratedQuestion,
  AiUsageSummary,
  ChildProfile,
  ExamPackSummary,
  FamilyAiUsage,
  Question,
  QuestionScope,
  Subject,
  ThinkingLevel,
} from "../types";
import { ConfirmModal, Modal } from "./Modal";
import { NumberInput } from "./NumberInput";
import { SmartImportModal } from "./SmartImportModal";

interface BankTabProps {
  subjects: Subject[];
  refreshKey: number;
  profiles: ChildProfile[];
  examPacks: ExamPackSummary[];
  aiConnections: AiConnection[];
  aiConfigured: boolean;
  isSuperAdmin?: boolean;
  aiUsage?: FamilyAiUsage | null;
  isFamilyActive?: boolean;
  onRefresh: () => void;
}

const PAGE_SIZE = 50;
const MAX_PAGE_SIZE = 1000; // server limit for one request

const COLOR_PRESETS = [
  { label: "Tím nổi bật", color: "#8B5CF6", bg: "#EDE9FE" },
  { label: "Xanh lá PIPO", color: "#48B158", bg: "#DCFCE7" },
  { label: "Cam PIPO", color: "#F97316", bg: "#FFEDD5" },
  { label: "Hồng PIPO", color: "#E41E66", bg: "#FCE7F3" },
  { label: "Xanh dương", color: "#0284C7", bg: "#E0F2FE" },
];

export function BankTab({
  subjects,
  refreshKey,
  profiles,
  examPacks,
  aiConnections,
  aiConfigured,
  isSuperAdmin = true,
  aiUsage = null,
  isFamilyActive = true,
  onRefresh,
}: BankTabProps) {
  const { showAlert } = useAlert();
  const [filterScope, setFilterScope] = useState<QuestionScope>("all");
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
  const [lastAiUsage, setLastAiUsage] = useState<AiUsageSummary | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiPreview, setAiPreview] = useState<AiGeneratedQuestion[]>([]);
  // Subject and grade the preview was made for; the form may change afterwards.
  const [aiPreviewFor, setAiPreviewFor] = useState({ subject_id: "", grade_group: "" });

  // Questions are searched and paged on the server: the bank can hold thousands.
  const [questions, setQuestions] = useState<Question[]>([]);
  const [total, setTotal] = useState(0);
  const [sharedTotal, setSharedTotal] = useState<number | null>(null);
  const [privateTotal, setPrivateTotal] = useState<number | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState("");
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkDeleteConfirm, setBulkDeleteConfirm] = useState(false);
  const [bulkReclassOpen, setBulkReclassOpen] = useState(false);
  const [bulkReclassGrade, setBulkReclassGrade] = useState("");
  const [bulkReclassSub, setBulkReclassSub] = useState("");

  // Edit single question modal
  const [editQTarget, setEditQTarget] = useState<Question | null>(null);
  const [eqSubId, setEqSubId] = useState("math");
  const [eqGrade, setEqGrade] = useState("Lớp 4");
  const [eqTopic, setEqTopic] = useState("");
  const [eqPack, setEqPack] = useState("");
  const [eqPrompt, setEqPrompt] = useState("");
  const [eqOpts, setEqOpts] = useState(["", "", "", ""]);
  const [eqAns, setEqAns] = useState(0);
  const [eqExplain, setEqExplain] = useState("");
  const [savingEq, setSavingEq] = useState(false);

  // Edit/reclassify exam pack modal
  const [editPackOpen, setEditPackOpen] = useState(false);
  const [epNewName, setEpNewName] = useState("");
  const [epGrade, setEpGrade] = useState("");
  const [epSubId, setEpSubId] = useState("");
  const [savingEp, setSavingEp] = useState(false);
  const requestSeq = useRef(0);
  const shown = useRef({ filterKey: "", count: 0 });

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchTerm(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const loadQuestions = useCallback(
    async (offset: number, limit: number) => {
      const seq = ++requestSeq.current;
      setListLoading(true);
      try {
        const res = await api.listQuestions({
          subject_id: filterSub !== "all" ? filterSub : undefined,
          grade_group: filterGrade !== "all" ? filterGrade : undefined,
          exam_pack: filterPack !== "all" ? filterPack : undefined,
          search: searchTerm || undefined,
          scope: filterScope,
          limit,
          offset,
        });
        if (seq !== requestSeq.current) return; // a newer filter or refresh took over
        setTotal(res.total);
        setSharedTotal(typeof res.shared_total === "number" ? res.shared_total : null);
        setPrivateTotal(typeof res.private_total === "number" ? res.private_total : null);
        setQuestions((prev) => {
          const seen = new Set(prev.map((q) => q.id));
          return offset > 0 ? [...prev, ...res.questions.filter((q) => !seen.has(q.id))] : res.questions;
        });
      } catch (err) {
        if (seq !== requestSeq.current || (err instanceof ApiError && err.status === 401)) return;
        showAlert(err instanceof Error ? err.message : "Không tải được câu hỏi", { type: "error" });
      } finally {
        if (seq === requestSeq.current) setListLoading(false);
      }
    },
    [filterSub, filterGrade, filterPack, searchTerm, filterScope, showAlert],
  );

  useEffect(() => {
    shown.current.count = questions.length;
  }, [questions]);

  useEffect(() => {
    const filterKey = JSON.stringify([filterSub, filterGrade, filterPack, searchTerm, filterScope]);
    // A refresh keeps everything the parent already scrolled through; a new filter starts at the top.
    const isFilterChange = shown.current.filterKey !== filterKey;
    const keep = isFilterChange ? 0 : shown.current.count;
    if (isFilterChange) setSelectedIds([]);
    shown.current.filterKey = filterKey;
    void loadQuestions(0, Math.min(MAX_PAGE_SIZE, Math.max(PAGE_SIZE, keep)));
  }, [loadQuestions, refreshKey, filterSub, filterGrade, filterPack, searchTerm, filterScope]);

  const toggleSelectId = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const allVisibleSelected =
    questions.length > 0 && questions.every((q) => selectedIds.includes(q.id));

  const toggleSelectAllVisible = () => {
    if (allVisibleSelected) {
      setSelectedIds([]);
    } else {
      setSelectedIds(questions.map((q) => q.id));
    }
  };

  const handleBulkAction = async (action: "enable" | "disable" | "delete") => {
    if (selectedIds.length === 0) return;
    setBulkBusy(true);
    try {
      const res = await api.bulkQuestionsAction(selectedIds, action);
      setSelectedIds([]);
      setBulkDeleteConfirm(false);
      if (action === "delete") {
        showAlert(`Đã xóa ${res.affected} câu hỏi.`, { type: "info" });
      } else if (action === "enable") {
        showAlert(`Đã bật ${res.affected} câu hỏi.`, { type: "success" });
      } else {
        showAlert(`Đã tắt ${res.affected} câu hỏi.`, { type: "success" });
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Thao tác hàng loạt thất bại", {
        type: "error",
      });
    } finally {
      setBulkBusy(false);
    }
  };

  const openEditQuestion = (q: Question) => {
    setEditQTarget(q);
    setEqSubId(q.subject_id);
    setEqGrade(q.grade_group);
    setEqTopic(q.topic || "");
    setEqPack(q.exam_pack || "");
    setEqPrompt(q.prompt);
    const padded = [...(q.options ?? [])];
    while (padded.length < 4) padded.push("");
    setEqOpts(padded.slice(0, 4));
    setEqAns(q.answer_index ?? 0);
    setEqExplain(q.explain || "");
  };

  const handleSaveEditQuestion = async () => {
    if (!editQTarget) return;
    if (!eqPrompt.trim() || eqOpts.some((o) => !o.trim())) {
      showAlert("Vui lòng nhập đầy đủ câu hỏi và 4 đáp án A/B/C/D.", { type: "warning" });
      return;
    }
    setSavingEq(true);
    try {
      await api.updateQuestion(editQTarget.id, {
        subject_id: eqSubId,
        grade_group: eqGrade,
        topic: eqTopic.trim() || "Tổng hợp",
        exam_pack: eqPack.trim(),
        prompt: eqPrompt.trim(),
        options: eqOpts.map((o) => o.trim()),
        answer_index: eqAns,
        explain: eqExplain.trim(),
      });
      setEditQTarget(null);
      showAlert("Đã cập nhật câu hỏi!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không cập nhật được câu hỏi", {
        type: "error",
      });
    } finally {
      setSavingEq(false);
    }
  };

  const openEditPack = () => {
    setEpNewName(filterPack);
    setEpGrade("");
    setEpSubId("");
    setEditPackOpen(true);
  };

  const handleSaveEditPack = async () => {
    if (filterPack === "all") return;
    const payload: { grade_group?: string; subject_id?: string; new_name?: string } = {};
    if (epNewName.trim() && epNewName.trim() !== filterPack) payload.new_name = epNewName.trim();
    if (epGrade) payload.grade_group = epGrade;
    if (epSubId) payload.subject_id = epSubId;
    if (Object.keys(payload).length === 0) {
      showAlert("Chưa có thay đổi nào cho bộ đề.", { type: "warning" });
      return;
    }
    setSavingEp(true);
    try {
      const res = await api.updateExamPack(filterPack, payload);
      setEditPackOpen(false);
      if (res.exam_pack !== filterPack) setFilterPack(res.exam_pack);
      if (epGrade && filterGrade !== "all" && filterGrade !== epGrade) setFilterGrade(epGrade);
      showAlert(`Đã cập nhật bộ đề "${res.exam_pack}" (${res.updated} câu)!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không cập nhật được bộ đề", {
        type: "error",
      });
    } finally {
      setSavingEp(false);
    }
  };

  const handleBulkReclassify = async () => {
    if (selectedIds.length === 0) return;
    const extra: { grade_group?: string; subject_id?: string } = {};
    if (bulkReclassGrade) extra.grade_group = bulkReclassGrade;
    if (bulkReclassSub) extra.subject_id = bulkReclassSub;
    if (!extra.grade_group && !extra.subject_id) {
      showAlert("Vui lòng chọn lớp học hoặc môn học mới.", { type: "warning" });
      return;
    }
    setBulkBusy(true);
    try {
      const res = await api.bulkQuestionsAction(selectedIds, "reclassify", extra);
      setBulkReclassOpen(false);
      setBulkReclassGrade("");
      setBulkReclassSub("");
      setSelectedIds([]);
      showAlert(`Đã phân loại lại ${res.affected} câu hỏi!`, { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không phân loại lại được câu hỏi", {
        type: "error",
      });
    } finally {
      setBulkBusy(false);
    }
  };

  const exportFilterParams = {
    subject_id: filterSub !== "all" ? filterSub : undefined,
    grade_group: filterGrade !== "all" ? filterGrade : undefined,
    exam_pack: filterPack !== "all" ? filterPack : undefined,
    search: searchTerm || undefined,
    scope: filterScope,
  };

  const bankTotal = subjects.reduce((sum, s) => sum + s.question_count, 0);
  const activePackInfo =
    filterPack !== "all" ? examPacks.find((ep) => ep.exam_pack === filterPack) : undefined;
  const canEditActivePack =
    Boolean(filterPack !== "all") && (!activePackInfo?.is_shared || isSuperAdmin) && isFamilyActive;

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
    const reviewed = save && aiPreview.length > 0;
    const target = reviewed
      ? aiPreviewFor
      : { subject_id: aiSubId || subjects[0]?.id || "math", grade_group: aiGrade };
    try {
      const res = await api.aiGenerateQuestions({
        ...target,
        questions: reviewed ? aiPreview : undefined,
        prompt: aiPrompt,
        count: aiCount,
        save,
        connection_id: aiConnId || undefined,
        thinking_level: aiThinking || undefined,
      });
      setLastAiUsage(res.ai_usage ?? null);
      if (save) {
        showAlert(`Đã lưu ${res.saved_count} câu hỏi AI vào kho offline!`, { type: "success" });
        setAiPreview([]);
        setAiOpen(false);
        onRefresh();
      } else {
        setAiPreview(res.generated);
        setAiPreviewFor(target);
        showAlert(`AI đã sinh ${res.generated.length} câu xem trước!`, { type: "info" });
      }
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi AI sinh đề", { type: "error" });
    } finally {
      setAiLoading(false);
    }
  };

  const getSub = (id: string) => subjects.find((s) => s.id === id);
  const activeCustomSub = filterSub !== "all" ? subjects.find((s) => s.id === filterSub && !s.is_builtin) : undefined;

  return (
    <>
      {/* 50/50 Primary Action Bar */}
      <div className="grid-2">
        <button type="button" className="btn btn-sm btn-pink" onClick={() => setImpOpen(true)}>
          <Upload size={14} /> Import đề thi
        </button>
        <button type="button" className="btn btn-sm btn-green" onClick={() => setAiOpen(true)}>
          <Sparkles size={14} /> AI Sinh đề
        </button>
      </div>

      {/* Two-tier question bank scope switcher */}
      <div className="scope-tabs" role="tablist" aria-label="Phạm vi kho câu hỏi">
        <button
          type="button"
          role="tab"
          aria-selected={filterScope === "all"}
          className={`scope-tab-btn ${filterScope === "all" ? "active" : ""}`}
          onClick={() => setFilterScope("all")}
        >
          Tất cả
          {sharedTotal !== null && privateTotal !== null ? ` (${sharedTotal + privateTotal})` : ""}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={filterScope === "shared"}
          className={`scope-tab-btn ${filterScope === "shared" ? "active" : ""}`}
          onClick={() => setFilterScope("shared")}
        >
          Kho chuẩn Pipo{sharedTotal !== null ? ` (${sharedTotal})` : ""}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={filterScope === "private"}
          className={`scope-tab-btn ${filterScope === "private" ? "active" : ""}`}
          onClick={() => setFilterScope("private")}
        >
          Đề riêng nhà mình{privateTotal !== null ? ` (${privateTotal})` : ""}
        </button>
      </div>

      {/* Horizontal Subject Pill Strip */}
      <div className="swipe-hint-row">
        <div className="scroll-x" style={{ paddingRight: 20 }}>
          <button
            type="button"
            className={`chip ${filterSub === "all" ? "chip-active" : ""}`}
            onClick={() => setFilterSub("all")}
          >
            Tất cả <span style={{ opacity: 0.65, fontSize: "0.68rem" }}>({bankTotal})</span>
          </button>
          {subjects.map((s) => (
            <button
              key={s.id}
              type="button"
              className={`chip ${filterSub === s.id ? "chip-active" : ""}`}
              onClick={() => setFilterSub((cur) => (cur === s.id ? "all" : s.id))}
            >
              {s.icon} {s.name}
              <span style={{ opacity: 0.65, fontSize: "0.68rem" }}>({s.question_count})</span>
            </button>
          ))}
          <button
            type="button"
            className="chip chip-dashed"
            onClick={() => setSubModalOpen(true)}
          >
            <Plus size={13} /> Môn mới
          </button>
        </div>
      </div>

      {/* Unified Filter Card */}
      <div className="pipo-card" style={{ padding: 12, display: "flex", flexDirection: "column", gap: 8 }}>
        <input
          className="pipo-input pipo-input-sm"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Tìm câu hỏi, chủ đề hoặc bộ đề..."
        />

        {examPacks.length > 0 ? (
          <div className="swipe-hint-row">
            <div className="scroll-x" style={{ paddingRight: 20 }}>
              <button
                type="button"
                className={`chip ${filterPack === "all" ? "chip-active" : ""}`}
                style={{ padding: "4px 9px", fontSize: "0.7rem" }}
                onClick={() => setFilterPack("all")}
              >
                Tất cả bộ đề
              </button>
              {examPacks.map((ep) => {
                const active = filterPack === ep.exam_pack;
                return (
                  <button
                    key={`${ep.exam_pack}_${ep.subject_id}_${ep.grade_group}`}
                    type="button"
                    className={`chip ${active ? "chip-active" : ""}`}
                    style={{ padding: "4px 9px", fontSize: "0.7rem" }}
                    onClick={() => setFilterPack((cur) => (cur === ep.exam_pack ? "all" : ep.exam_pack))}
                  >
                    <Pin size={11} />
                    {ep.exam_pack} ({ep.question_count})
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}

        <div className="swipe-hint-row">
          <div className="scroll-x" style={{ paddingRight: 20 }}>
            <button
              type="button"
              className={`chip ${filterGrade === "all" ? "chip-active" : ""}`}
              style={{ padding: "4px 9px", fontSize: "0.7rem" }}
              onClick={() => setFilterGrade("all")}
            >
              Mọi lớp
            </button>
            {ALL_GRADES.map((g) => (
              <button
                key={g}
                type="button"
                className={`chip ${filterGrade === g ? "chip-active" : ""}`}
                style={{ padding: "4px 9px", fontSize: "0.7rem" }}
                onClick={() => setFilterGrade(g)}
              >
                {g}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Count + contextual actions */}
      <div className="row-between" style={{ padding: "0 2px", flexWrap: "wrap", gap: 6 }}>
        <div style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <span style={{ fontSize: "0.76rem", fontWeight: 800, color: "var(--text-muted)" }}>
            {total} câu hỏi
          </span>
          {canEditActivePack ? (
            <>
              <button
                type="button"
                className="btn btn-xs btn-ghost"
                onClick={openEditPack}
              >
                <Edit3 size={11} /> Sửa lớp/môn
              </button>
              <button
                type="button"
                className="btn btn-xs btn-danger-soft"
                onClick={() => setDeletePackTarget(filterPack)}
              >
                <Trash2 size={11} /> Xóa bộ đề
              </button>
            </>
          ) : null}
          {activeCustomSub && (!activeCustomSub.is_shared || isSuperAdmin) && isFamilyActive ? (
            <button
              type="button"
              className="btn btn-xs btn-danger-soft"
              aria-label={`Xóa môn ${activeCustomSub.name}`}
              onClick={() => setDeleteSubTarget(activeCustomSub)}
            >
              <Trash2 size={11} /> Xóa môn
            </button>
          ) : null}
        </div>
        <div style={{ display: "inline-flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
          <button
            type="button"
            className={`btn btn-xs ${selectMode ? "btn-pink" : "btn-ghost"}`}
            onClick={() => {
              setSelectMode((prev) => {
                if (prev) setSelectedIds([]);
                return !prev;
              });
            }}
          >
            <CheckSquare size={12} /> {selectMode ? "Xong" : "Chọn nhiều"}
          </button>
          <a
            href={api.getQuestionsExportUrl({ format: "csv", ...exportFilterParams })}
            download
            className="btn btn-xs btn-ghost"
            style={{ textDecoration: "none" }}
          >
            <Download size={12} /> Xuất CSV
          </a>
          <a
            href={api.getQuestionsExportUrl({ format: "json", ...exportFilterParams })}
            download
            className="btn btn-xs btn-ghost"
            style={{ textDecoration: "none" }}
          >
            <Download size={12} /> Xuất JSON
          </a>
          <button
            type="button"
            className="btn btn-xs btn-ghost"
            onClick={() => {
              setQSubId(filterSub !== "all" ? filterSub : (subjects[0]?.id ?? "math"));
              setQModalOpen(true);
            }}
          >
            <Plus size={13} /> Thêm câu lẻ
          </button>
        </div>
      </div>

      {/* Bulk action bar */}
      {selectMode ? (
        <div
          className="pipo-card"
          style={{
            padding: "9px 12px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 8,
            background: "#FDF2F8",
            borderColor: "#FBCFE8",
          }}
        >
          <div style={{ display: "inline-flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-xs btn-ghost"
              disabled={questions.length === 0 || bulkBusy}
              onClick={toggleSelectAllVisible}
            >
              {allVisibleSelected ? "Bỏ chọn" : "Chọn tất cả"}
            </button>
            <span style={{ fontSize: "0.75rem", fontWeight: 800, color: "var(--pipo-pink)" }}>
              Đã chọn {selectedIds.length} câu
            </span>
          </div>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-xs btn-green"
              disabled={selectedIds.length === 0 || bulkBusy}
              onClick={() => void handleBulkAction("enable")}
            >
              Bật
            </button>
            <button
              type="button"
              className="btn btn-xs btn-ghost"
              disabled={selectedIds.length === 0 || bulkBusy}
              onClick={() => void handleBulkAction("disable")}
            >
              Tắt
            </button>
            <button
              type="button"
              className="btn btn-xs btn-ghost"
              disabled={selectedIds.length === 0 || bulkBusy}
              onClick={() => {
                setBulkReclassGrade("");
                setBulkReclassSub("");
                setBulkReclassOpen(true);
              }}
            >
              <Edit3 size={11} /> Đổi lớp/môn
            </button>
            <button
              type="button"
              className="btn btn-xs btn-danger-soft"
              disabled={selectedIds.length === 0 || bulkBusy}
              onClick={() => setBulkDeleteConfirm(true)}
            >
              <Trash2 size={11} /> Xóa
            </button>
          </div>
        </div>
      ) : null}

      {/* Question List */}
      <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
        {questions.length === 0 ? (
          <div className="pipo-card" style={{ textAlign: "center", color: "var(--text-muted)", fontSize: "0.8rem" }}>
            {listLoading ? "Đang tải câu hỏi..." : "Không tìm thấy câu hỏi nào khớp bộ lọc."}
          </div>
        ) : (
          questions.map((q) => {
            const sub = getSub(q.subject_id);
            const checked = selectedIds.includes(q.id);
            const canWriteQ = (!q.is_shared || isSuperAdmin) && isFamilyActive;
            return (
              <div
                key={q.id}
                className="pipo-card"
                style={{
                  padding: 13,
                  opacity: q.enabled ? 1 : 0.58,
                  borderColor: selectMode && checked ? "var(--pipo-pink)" : undefined,
                }}
              >
                <div className="row-between" style={{ marginBottom: 6, gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 5, flexWrap: "wrap", minWidth: 0 }}>
                    {selectMode && canWriteQ ? (
                      <input
                        type="checkbox"
                        checked={checked}
                        aria-label={`Chọn câu hỏi ${q.prompt}`}
                        onChange={() => toggleSelectId(q.id)}
                        style={{ width: 16, height: 16, accentColor: "var(--pipo-pink)", cursor: "pointer" }}
                      />
                    ) : null}
                    <span
                      className="badge"
                      style={{ background: sub?.bg ?? "#F1F5F9", color: sub?.color ?? "#334155" }}
                    >
                      {sub?.icon} {sub?.name ?? q.subject_id} · {q.grade_group}
                    </span>
                    {q.is_shared ? (
                      <span className="badge badge-blue">Kho Pipo · Chỉ đọc</span>
                    ) : null}
                    {q.exam_pack ? (
                      <span className="badge badge-orange">
                        <Pin size={10} /> {q.exam_pack}
                      </span>
                    ) : null}
                  </div>
                  {canWriteQ ? (
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                      <button
                        type="button"
                        className={`toggle toggle-sm ${q.enabled ? "on" : ""}`}
                        aria-label={q.enabled ? "Ẩn câu hỏi" : "Hiện câu hỏi"}
                        title={q.enabled ? "Đang hiện trên TV" : "Đang ẩn"}
                        onClick={() => {
                          void api.updateQuestion(q.id, { enabled: !q.enabled }).then(onRefresh);
                        }}
                      />
                      <button
                        type="button"
                        className="btn-icon"
                        style={{ width: 26, height: 26 }}
                        aria-label="Sửa câu hỏi"
                        title="Sửa đáp án / phân loại câu hỏi"
                        onClick={() => openEditQuestion(q)}
                      >
                        <Edit3 size={12} />
                      </button>
                      <button
                        type="button"
                        className="btn-icon danger"
                        style={{ width: 26, height: 26 }}
                        aria-label="Xóa câu hỏi"
                        onClick={() => {
                          void api.deleteQuestion(q.id).then(() => {
                            showAlert("Đã xóa câu hỏi.", { type: "info" });
                            onRefresh();
                          });
                        }}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  ) : null}
                </div>
                {q.image_url ? (
                  <div style={{ margin: "6px 0" }}>
                    <img src={q.image_url} alt="Minh họa câu hỏi" className="question-thumb" />
                  </div>
                ) : null}
                <div style={{ fontSize: "0.82rem", fontWeight: 800, color: "var(--text-strong)", marginBottom: 4, lineHeight: 1.35 }}>
                  {q.prompt}
                </div>
                <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "#166534" }}>
                  ✓ {q.options[q.answer_index]}
                </div>
              </div>
            );
          })
        )}
        {questions.length > 0 && questions.length < total ? (
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            disabled={listLoading}
            onClick={() => void loadQuestions(questions.length, PAGE_SIZE)}
          >
            {listLoading ? "Đang tải..." : `Xem thêm (còn ${total - questions.length} câu)`}
          </button>
        ) : null}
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
              {aiPreview.length > 0 ? `Lưu ${aiPreview.length} câu này` : "Sinh & Lưu kho"}
            </button>
          </>
        }
      >
        {aiUsage ? (
          <div className="status-banner info" style={{ padding: "8px 11px", fontSize: "0.73rem" }}>
            <span>
              AI Pipo tháng {aiUsage.month}:{" "}
              <strong>
                {aiUsage.used}/{aiUsage.unlimited ? "∞" : aiUsage.quota}
              </strong>{" "}
              lượt
              {aiUsage.has_own_key ? " · Có Key riêng (không trừ lượt)" : ""}
            </span>
          </div>
        ) : null}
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
          <label className="field-label" htmlFor="ai-gen-count">
            Số lượng câu (1–30)
          </label>
          <NumberInput
            id="ai-gen-count"
            min={1}
            max={30}
            fallback={5}
            className="pipo-input"
            value={aiCount}
            onChange={setAiCount}
          />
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
        {lastAiUsage ? (
          <div className="tip-box" style={{ marginTop: 0 }}>
            {lastAiUsage.model} · {lastAiUsage.input_tokens}/{lastAiUsage.output_tokens} tokens
            {lastAiUsage.cost_usd !== null && lastAiUsage.cost_usd !== undefined
              ? ` · ~$${lastAiUsage.cost_usd.toFixed(4)} (~${(lastAiUsage.cost_vnd ?? 0).toLocaleString("vi-VN")}đ)`
              : ""}
          </div>
        ) : null}
        {aiPreview.map((item, idx) => (
          <div key={idx} className="list-item">
            <div style={{ fontSize: "0.79rem", fontWeight: 800 }}>{item.prompt}</div>
            <div style={{ fontSize: "0.73rem", fontWeight: 700, color: "#166534" }}>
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

      <ConfirmModal
        open={bulkDeleteConfirm}
        title="Xóa các câu hỏi đã chọn?"
        message={`Bạn chắc chắn muốn xóa ${selectedIds.length} câu hỏi đã chọn khỏi ngân hàng đề?`}
        confirmLabel={bulkBusy ? "Đang xóa..." : "Xóa câu đã chọn"}
        onConfirm={() => void handleBulkAction("delete")}
        onCancel={() => setBulkDeleteConfirm(false)}
      />

      {/* Edit Single Question Modal */}
      <Modal
        open={Boolean(editQTarget)}
        title="Sửa câu hỏi & đáp án đúng"
        onClose={() => setEditQTarget(null)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditQTarget(null)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={savingEq}
              onClick={() => void handleSaveEditQuestion()}
            >
              {savingEq ? "Đang lưu..." : "Lưu thay đổi"}
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label" htmlFor="eq-sub">Môn học</label>
            <select
              id="eq-sub"
              className="pipo-select"
              value={eqSubId}
              onChange={(e) => setEqSubId(e.target.value)}
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.icon} {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="eq-grade">Lớp học</label>
            <select
              id="eq-grade"
              className="pipo-select"
              value={eqGrade}
              onChange={(e) => setEqGrade(e.target.value)}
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
            <label className="field-label" htmlFor="eq-topic">Chủ đề</label>
            <input
              id="eq-topic"
              className="pipo-input"
              value={eqTopic}
              onChange={(e) => setEqTopic(e.target.value)}
            />
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="eq-pack">Bộ đề ôn thi</label>
            <input
              id="eq-pack"
              className="pipo-input"
              value={eqPack}
              onChange={(e) => setEqPack(e.target.value)}
              placeholder="(trống nếu câu lẻ)"
            />
          </div>
        </div>
        <div>
          <label className="field-label" htmlFor="eq-prompt">Nội dung câu hỏi</label>
          <textarea
            id="eq-prompt"
            rows={2}
            className="pipo-textarea"
            value={eqPrompt}
            onChange={(e) => setEqPrompt(e.target.value)}
          />
        </div>
        <div className="grid-2">
          {["A", "B", "C", "D"].map((lbl, idx) => (
            <div key={lbl} className="grid-item">
              <label className="field-label" htmlFor={`eq-opt-${idx}`}>
                Đáp án {lbl}
              </label>
              <input
                id={`eq-opt-${idx}`}
                className="pipo-input pipo-input-sm"
                value={eqOpts[idx]}
                onChange={(e) =>
                  setEqOpts((prev) => prev.map((x, i) => (i === idx ? e.target.value : x)))
                }
              />
            </div>
          ))}
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label" htmlFor="eq-answer">Đáp án đúng</label>
            <select
              id="eq-answer"
              className="pipo-select"
              value={eqAns}
              onChange={(e) => setEqAns(Number(e.target.value))}
            >
              <option value={0}>Đáp án A</option>
              <option value={1}>Đáp án B</option>
              <option value={2}>Đáp án C</option>
              <option value={3}>Đáp án D</option>
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="eq-explain">Giải thích</label>
            <input
              id="eq-explain"
              className="pipo-input"
              value={eqExplain}
              onChange={(e) => setEqExplain(e.target.value)}
              placeholder="Gợi ý khi bé trả lời sai..."
            />
          </div>
        </div>
      </Modal>

      {/* Edit / Reclassify Exam Pack Modal */}
      <Modal
        open={editPackOpen}
        title={`Phân loại lại bộ đề`}
        onClose={() => setEditPackOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditPackOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={savingEp}
              onClick={() => void handleSaveEditPack()}
            >
              {savingEp ? "Đang lưu..." : "Áp dụng cho cả bộ đề"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label" htmlFor="ep-name">Tên bộ đề</label>
          <input
            id="ep-name"
            className="pipo-input"
            value={epNewName}
            onChange={(e) => setEpNewName(e.target.value)}
          />
        </div>
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label" htmlFor="ep-grade">Chuyển sang lớp</label>
            <select
              id="ep-grade"
              className="pipo-select"
              value={epGrade}
              onChange={(e) => setEpGrade(e.target.value)}
            >
              <option value="">Giữ nguyên</option>
              {ALL_GRADES.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="ep-sub">Chuyển sang môn</label>
            <select
              id="ep-sub"
              className="pipo-select"
              value={epSubId}
              onChange={(e) => setEpSubId(e.target.value)}
            >
              <option value="">Giữ nguyên</option>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.icon} {s.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Modal>

      {/* Bulk Reclassify Modal */}
      <Modal
        open={bulkReclassOpen}
        title={`Đổi lớp / môn cho ${selectedIds.length} câu`}
        onClose={() => setBulkReclassOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setBulkReclassOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={bulkBusy}
              onClick={() => void handleBulkReclassify()}
            >
              {bulkBusy ? "Đang lưu..." : "Áp dụng"}
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label" htmlFor="bulk-grade">Lớp mới (bỏ trống nếu giữ nguyên)</label>
            <select
              id="bulk-grade"
              className="pipo-select"
              value={bulkReclassGrade}
              onChange={(e) => setBulkReclassGrade(e.target.value)}
            >
              <option value="">Giữ nguyên lớp</option>
              {ALL_GRADES.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </div>
          <div className="grid-item">
            <label className="field-label" htmlFor="bulk-sub">Môn mới (bỏ trống nếu giữ nguyên)</label>
            <select
              id="bulk-sub"
              className="pipo-select"
              value={bulkReclassSub}
              onChange={(e) => setBulkReclassSub(e.target.value)}
            >
              <option value="">Giữ nguyên môn</option>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.icon} {s.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Modal>
    </>
  );
}
