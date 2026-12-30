import { useState } from "react";
import { ArrowDown, ArrowUp, Cpu, Edit3, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import type {
  AiConnection,
  AiProvider,
  AiProviderCatalogItem,
  AiRoutingMode,
  FamilyAiUsage,
  ThinkingLevel,
} from "../../types";
import { ConfirmModal, Modal } from "../Modal";

const THINKING_LABEL: Record<string, string> = {
  "": "Mặc định",
  low: "Thấp (low)",
  medium: "Trung bình (medium)",
  high: "Cao (high)",
  xhigh: "Rất cao (xhigh)",
  max: "Tối đa (max)",
};

const PROVIDER_SHORT: Record<AiProvider, string> = {
  gemini: "Gemini",
  openai: "OpenAI",
  claude: "Claude",
};

const FALLBACK_CATALOG: Record<AiProvider, AiProviderCatalogItem> = {
  gemini: {
    id: "gemini",
    label: "Google Gemini API",
    default_model: "gemini-2.5-flash",
    thinking_levels: ["", "low", "medium", "high", "xhigh"],
    suggested_models: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
  },
  openai: {
    id: "openai",
    label: "OpenAI API",
    default_model: "gpt-4o-mini",
    thinking_levels: ["", "low", "medium", "high", "xhigh"],
    suggested_models: ["gpt-4o-mini", "gpt-4o", "o4-mini"],
  },
  claude: {
    id: "claude",
    label: "Anthropic Claude API",
    default_model: "claude-sonnet-4-6",
    thinking_levels: ["", "low", "medium", "high", "xhigh", "max"],
    suggested_models: ["claude-sonnet-4-6", "claude-haiku-4-5", "claude-opus-4-6"],
  },
};

interface AiConnectionsCardProps {
  aiConnections: AiConnection[];
  aiCatalog: Record<AiProvider, AiProviderCatalogItem>;
  aiUsage?: FamilyAiUsage | null;
  canManage?: boolean;
  isSuperAdmin?: boolean;
  onRefresh: () => void;
}

export function AiConnectionsCard({
  aiConnections,
  aiCatalog,
  aiUsage = null,
  canManage = true,
  isSuperAdmin = false,
  onRefresh,
}: AiConnectionsCardProps) {
  const { showAlert } = useAlert();
  const catalog = Object.keys(aiCatalog).length > 0 ? aiCatalog : FALLBACK_CATALOG;

  const [connModalOpen, setConnModalOpen] = useState(false);
  const [editingConn, setEditingConn] = useState<AiConnection | null>(null);
  const [connName, setConnName] = useState("");
  const [connProvider, setConnProvider] = useState<AiProvider>("gemini");
  const [connApiKey, setConnApiKey] = useState("");
  const [connModel, setConnModel] = useState("gemini-2.5-flash");
  const [customModelMode, setCustomModelMode] = useState(false);
  const [connThinking, setConnThinking] = useState<ThinkingLevel>("");
  const [connIsPool, setConnIsPool] = useState(false);
  const [routingBusy, setRoutingBusy] = useState(false);
  const [loadedModels, setLoadedModels] = useState<string[]>([]);
  const [testingConn, setTestingConn] = useState(false);
  const [savingConn, setSavingConn] = useState(false);
  const [deleteConnTarget, setDeleteConnTarget] = useState<AiConnection | null>(null);

  const activeCatalogItem = catalog[connProvider] ?? FALLBACK_CATALOG[connProvider];
  const modelChoices = Array.from(
    new Set([
      ...(loadedModels.length ? loadedModels : []),
      ...activeCatalogItem.suggested_models,
      ...(connModel ? [connModel] : []),
    ]),
  );

  const openAddConn = () => {
    setEditingConn(null);
    setConnName("");
    setConnProvider("gemini");
    setConnApiKey("");
    setConnModel(catalog.gemini?.default_model ?? "gemini-2.5-flash");
    setCustomModelMode(false);
    setConnThinking("medium");
    setConnIsPool(false);
    setLoadedModels([]);
    setConnModalOpen(true);
  };

  const openEditConn = (c: AiConnection) => {
    setEditingConn(c);
    setConnName(c.name);
    setConnProvider(c.provider);
    setConnApiKey("");
    setConnModel(c.model);
    const inSuggested = (catalog[c.provider]?.suggested_models ?? []).includes(c.model);
    setCustomModelMode(!inSuggested);
    setConnThinking(c.thinking_level);
    setConnIsPool(Boolean(c.is_system_pool));
    setLoadedModels([]);
    setConnModalOpen(true);
  };

  const handleRoutingChange = async (next: AiRoutingMode) => {
    setRoutingBusy(true);
    try {
      await api.updateFamilyAiSettings(next);
      showAlert("Đã cập nhật thứ tự ưu tiên AI!", { type: "success" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không đổi được thứ tự ưu tiên AI", {
        type: "error",
      });
    } finally {
      setRoutingBusy(false);
    }
  };

  const handleTestInModal = async () => {
    if (!connApiKey.trim() && !editingConn) {
      showAlert("Vui lòng nhập API Key trước khi kiểm tra.", { type: "warning" });
      return;
    }
    setTestingConn(true);
    try {
      const res = await api.testAiConnection({
        connection_id: editingConn?.id,
        provider: connProvider,
        api_key: connApiKey.trim() || undefined,
      });
      if (res.ok) {
        setLoadedModels(res.models);
        if (res.models.length > 0 && !res.models.includes(connModel)) {
          setConnModel(res.models[0]);
        }
        setCustomModelMode(false);
        showAlert(res.detail, { type: "success" });
      } else {
        showAlert(res.detail, { type: "error" });
      }
      if (editingConn) onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Kiểm tra kết nối thất bại.", { type: "error" });
    } finally {
      setTestingConn(false);
    }
  };

  const handleSaveConn = async () => {
    if (!connName.trim()) {
      showAlert("Vui lòng đặt tên kết nối AI.", { type: "warning" });
      return;
    }
    if (!editingConn && connApiKey.trim().length < 8) {
      showAlert("Vui lòng nhập API Key hợp lệ (tối thiểu 8 ký tự).", { type: "warning" });
      return;
    }
    if (!connModel.trim()) {
      showAlert("Vui lòng chọn hoặc nhập tên AI model.", { type: "warning" });
      return;
    }
    setSavingConn(true);
    try {
      if (editingConn) {
        await api.updateAiConnection(editingConn.id, {
          name: connName.trim(),
          provider: connProvider,
          model: connModel.trim(),
          thinking_level: connThinking,
          api_key: connApiKey.trim() || undefined,
          ...(isSuperAdmin ? { is_system_pool: connIsPool } : {}),
        });
        showAlert("Đã cập nhật kết nối AI!", { type: "success" });
      } else {
        await api.createAiConnection({
          name: connName.trim(),
          provider: connProvider,
          api_key: connApiKey.trim(),
          model: connModel.trim(),
          thinking_level: connThinking,
          enabled: true,
          ...(isSuperAdmin ? { is_system_pool: connIsPool } : {}),
        });
        showAlert("Đã thêm kết nối AI mới!", { type: "success" });
      }
      setConnModalOpen(false);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lưu kết nối AI thất bại.", { type: "error" });
    } finally {
      setSavingConn(false);
    }
  };

  const handleMoveConn = async (idx: number, delta: -1 | 1) => {
    const target = idx + delta;
    if (target < 0 || target >= aiConnections.length) return;
    const ids = aiConnections.map((c) => c.id);
    [ids[idx], ids[target]] = [ids[target], ids[idx]];
    try {
      await api.reorderAiConnections(ids);
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không đổi được thứ tự ưu tiên.", { type: "error" });
    }
  };

  const handleQuickTest = async (c: AiConnection) => {
    try {
      const res = await api.testAiConnection({ connection_id: c.id });
      showAlert(`${c.name}: ${res.detail}`, { type: res.ok ? "success" : "error" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi kiểm tra khóa.", { type: "error" });
    }
  };

  const handleDeleteConn = async () => {
    if (!deleteConnTarget) return;
    try {
      await api.deleteAiConnection(deleteConnTarget.id);
      setDeleteConnTarget(null);
      showAlert("Đã xóa kết nối AI.", { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được kết nối AI.", { type: "error" });
    }
  };

  return (
    <>
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div className="card-title" style={{ marginBottom: 0 }}>
          <span className="card-title-inline">
            <Cpu size={15} color="var(--text-muted)" />
            AI Sinh đề &amp; Smart Import (Hybrid)
          </span>
          {canManage ? (
            <button type="button" className="btn btn-xs btn-ghost" onClick={openAddConn}>
              <Plus size={13} /> Thêm kết nối
            </button>
          ) : null}
        </div>

        {/* Part 1: Shared Pipo AI Quota + Routing Mode */}
        {aiUsage ? (
          <div className="list-item" style={{ background: "rgba(139, 92, 246, 0.05)", borderColor: "rgba(139, 92, 246, 0.2)" }}>
            <div className="row-between" style={{ gap: 6, flexWrap: "wrap" }}>
              <span style={{ fontSize: "0.79rem", fontWeight: 800, color: "var(--text-strong)" }}>
                AI Pipo dùng chung ({aiUsage.month})
              </span>
              <span className={`badge ${!aiUsage.unlimited && aiUsage.used >= aiUsage.quota ? "badge-pink" : "badge-blue"}`}>
                {aiUsage.used} / {aiUsage.unlimited ? "∞" : aiUsage.quota} lượt
              </span>
            </div>
            <div className="progress-track" style={{ height: 6 }}>
              <div
                className="progress-fill"
                style={{
                  width: `${
                    aiUsage.unlimited
                      ? 12
                      : Math.min(100, Math.round((aiUsage.used / Math.max(1, aiUsage.quota)) * 100))
                  }%`,
                  background: !aiUsage.unlimited && aiUsage.used >= aiUsage.quota ? "var(--pipo-pink)" : "#7C3AED",
                }}
              />
            </div>
            <div style={{ fontSize: "0.69rem", color: "var(--text-muted)" }}>
              Tự làm mới vào ngày 01 hàng tháng. Key riêng của nhà không bị trừ lượt.
            </div>
            <div>
              <label className="field-label" htmlFor="ai-routing-select" style={{ marginTop: 4 }}>
                Thứ tự ưu tiên khi gọi AI
              </label>
              <select
                id="ai-routing-select"
                className="pipo-select pipo-input-sm"
                disabled={!canManage || routingBusy}
                value={aiUsage.ai_routing}
                onChange={(e) => void handleRoutingChange(e.target.value as AiRoutingMode)}
              >
                <option value="own_first">Ưu tiên Key riêng → hết/lỗi mới dùng AI Pipo</option>
                <option value="pool_first">Ưu tiên AI Pipo dùng chung → hết lượt mới dùng Key riêng</option>
              </select>
            </div>
          </div>
        ) : null}

        {aiConnections.length === 0 ? (
          <div className="list-item" style={{ textAlign: "center", fontSize: "0.77rem", color: "var(--text-muted)" }}>
            Chưa có API Key riêng nào.{" "}
            {canManage ? (
              <>
                Bấm <strong>Thêm kết nối</strong> để nhập API Key (Gemini / OpenAI / Claude).
              </>
            ) : (
              "Chủ gia đình có thể thêm Key riêng trong mục này."
            )}
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {aiConnections.map((c, idx) => (
              <div key={c.id} className="list-item" style={{ opacity: c.enabled ? 1 : 0.6 }}>
                <div className="row-between" style={{ gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", minWidth: 0 }}>
                    <span className="badge badge-blue">
                      {idx + 1}. {PROVIDER_SHORT[c.provider]}
                    </span>
                    {c.is_system_pool ? <span className="badge badge-orange">Pool Pipo</span> : null}
                    <span style={{ fontSize: "0.8rem", fontWeight: 800, color: "var(--text-strong)" }}>
                      {c.name}
                    </span>
                  </div>
                  {canManage ? (
                    <button
                      type="button"
                      className={`toggle toggle-sm ${c.enabled ? "on" : ""}`}
                      aria-label={`Bật tắt ${c.name}`}
                      onClick={() => {
                        void api.updateAiConnection(c.id, { enabled: !c.enabled }).then(onRefresh);
                      }}
                    />
                  ) : null}
                </div>
                <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", fontWeight: 600 }}>
                  {c.model} · Suy nghĩ: <strong>{THINKING_LABEL[c.thinking_level] ?? "Mặc định"}</strong> · {c.key_masked}
                  {c.last_test_status === "ok" ? (
                    <span style={{ color: "#166534", fontWeight: 800 }}> · ✓ Hợp lệ</span>
                  ) : c.last_test_status ? (
                    <span style={{ color: "var(--pipo-pink)", fontWeight: 800 }}> · ✕ Lỗi khóa</span>
                  ) : null}
                </div>
                {canManage ? (
                  <div style={{ display: "flex", gap: 5, alignItems: "center" }}>
                    <button
                      type="button"
                      className="btn-icon"
                      disabled={idx === 0}
                      aria-label="Ưu tiên cao hơn"
                      onClick={() => void handleMoveConn(idx, -1)}
                    >
                      <ArrowUp size={13} />
                    </button>
                    <button
                      type="button"
                      className="btn-icon"
                      disabled={idx === aiConnections.length - 1}
                      aria-label="Ưu tiên thấp hơn"
                      onClick={() => void handleMoveConn(idx, 1)}
                    >
                      <ArrowDown size={13} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-xs btn-ghost"
                      style={{ flex: 1 }}
                      onClick={() => void handleQuickTest(c)}
                    >
                      <RefreshCw size={12} /> Kiểm tra
                    </button>
                    <button
                      type="button"
                      className="btn-icon"
                      aria-label={`Sửa kết nối ${c.name}`}
                      onClick={() => openEditConn(c)}
                    >
                      <Edit3 size={12} />
                    </button>
                    <button
                      type="button"
                      className="btn-icon danger"
                      aria-label={`Xóa kết nối ${c.name}`}
                      onClick={() => setDeleteConnTarget(c)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Add / Edit AI Connection Modal */}
      <Modal
        open={connModalOpen}
        title={editingConn ? "Sửa kết nối AI" : "Thêm kết nối AI (API Key)"}
        onClose={() => setConnModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConnModalOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={savingConn}
              onClick={() => void handleSaveConn()}
            >
              {savingConn ? "Đang lưu..." : "Lưu kết nối"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên kết nối</label>
          <input
            className="pipo-input"
            value={connName}
            onChange={(e) => setConnName(e.target.value)}
            placeholder="VD: Gemini nhà (miễn phí), OpenAI dự phòng..."
          />
        </div>
        <div>
          <label className="field-label">Nhà cung cấp AI</label>
          <select
            className="pipo-select"
            value={connProvider}
            onChange={(e) => {
              const p = e.target.value as AiProvider;
              setConnProvider(p);
              const cat = catalog[p] ?? FALLBACK_CATALOG[p];
              setConnModel(cat.default_model);
              setLoadedModels([]);
              setCustomModelMode(false);
              if (!cat.thinking_levels.includes(connThinking)) setConnThinking("");
            }}
          >
            {(["gemini", "openai", "claude"] as AiProvider[]).map((p) => (
              <option key={p} value={p}>
                {(catalog[p] ?? FALLBACK_CATALOG[p]).label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="field-label">
            API Key {editingConn ? `(đang dùng ${editingConn.key_masked})` : ""}
          </label>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              type="password"
              className="pipo-input"
              style={{ flex: 1 }}
              value={connApiKey}
              onChange={(e) => setConnApiKey(e.target.value)}
              placeholder={editingConn ? "Để trống nếu giữ khóa cũ" : "Dán API Key..."}
            />
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={testingConn}
              onClick={() => void handleTestInModal()}
            >
              {testingConn ? "Đang kiểm..." : "Kiểm tra & tải Model"}
            </button>
          </div>
        </div>
        <div>
          <div className="row-between" style={{ marginBottom: 4 }}>
            <label className="field-label" style={{ marginBottom: 0 }}>
              AI Model
            </label>
            <button
              type="button"
              style={{
                border: "none",
                background: "transparent",
                color: "var(--pipo-pink)",
                fontSize: "0.72rem",
                fontWeight: 700,
                cursor: "pointer",
              }}
              onClick={() => setCustomModelMode((v) => !v)}
            >
              {customModelMode ? "Chọn từ danh sách" : "Nhập tên model thủ công"}
            </button>
          </div>
          {customModelMode ? (
            <input
              className="pipo-input"
              value={connModel}
              onChange={(e) => setConnModel(e.target.value)}
              placeholder="VD: gemini-2.5-flash"
            />
          ) : (
            <select className="pipo-select" value={connModel} onChange={(e) => setConnModel(e.target.value)}>
              {modelChoices.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          )}
          {loadedModels.length > 0 ? (
            <p className="onboard-hint">Đã tải {loadedModels.length} model khả dụng từ tài khoản API.</p>
          ) : null}
        </div>
        <div>
          <label className="field-label">Mức suy nghĩ (Thinking / Reasoning)</label>
          <select
            className="pipo-select"
            value={connThinking}
            onChange={(e) => setConnThinking(e.target.value as ThinkingLevel)}
          >
            {activeCatalogItem.thinking_levels.map((lvl) => (
              <option key={lvl || "default"} value={lvl}>
                {THINKING_LABEL[lvl] ?? lvl}
              </option>
            ))}
          </select>
        </div>
        {isSuperAdmin ? (
          <label
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              fontSize: "0.79rem",
              fontWeight: 700,
              color: "var(--text-strong)",
              cursor: "pointer",
            }}
          >
            <input
              type="checkbox"
              checked={connIsPool}
              onChange={(e) => setConnIsPool(e.target.checked)}
              style={{ width: 16, height: 16, accentColor: "var(--pipo-pink)" }}
            />
            Đưa vào Pool AI dùng chung Pipo (mọi gia đình dùng theo quota tháng)
          </label>
        ) : null}
      </Modal>

      <ConfirmModal
        open={Boolean(deleteConnTarget)}
        title="Xóa kết nối AI?"
        message={`Bạn muốn xóa kết nối "${deleteConnTarget?.name ?? ""}"?`}
        confirmLabel="Xóa kết nối"
        onConfirm={() => void handleDeleteConn()}
        onCancel={() => setDeleteConnTarget(null)}
      />
    </>
  );
}
