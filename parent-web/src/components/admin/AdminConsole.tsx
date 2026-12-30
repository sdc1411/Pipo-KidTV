import { useCallback, useEffect, useState } from "react";
import {
  Ban,
  Copy,
  Crown,
  KeyRound,
  Play,
  Plus,
  QrCode,
  Save,
  Settings,
  Sliders,
  Ticket,
  Trash2,
  Users,
} from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { useAuth } from "../../contexts/AuthContext";
import { api } from "../../lib/api";
import type {
  AdminActivationCode,
  AdminFamily,
  AdminPlatform,
  AdminStats,
} from "../../types";
import { ConfirmModal, Modal } from "../Modal";
import { NumberInput } from "../NumberInput";
import { QrCodeSvg } from "../QrCodeSvg";
import { BackupRestoreCard } from "../system/BackupRestoreCard";

interface AdminConsoleProps {
  onBackToFamily?: () => void;
  onDataChanged: () => void;
}

type AdminSubTab = "families" | "codes" | "platform";

function formatDateVi(iso: string | null | undefined): string {
  if (!iso) return "Vĩnh viễn";
  const parts = iso.slice(0, 10).split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function fmtLimit(n: number): string {
  return n >= 99 ? "∞" : String(n);
}

export function AdminConsole({ onDataChanged }: AdminConsoleProps) {
  const { showAlert } = useAlert();
  const { refreshAuthMethods } = useAuth();
  const [subTab, setSubTab] = useState<AdminSubTab>("families");
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [families, setFamilies] = useState<AdminFamily[]>([]);
  const [codes, setCodes] = useState<AdminActivationCode[]>([]);
  const [platform, setPlatform] = useState<AdminPlatform | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  // Create Family Modal
  const [createFamOpen, setCreateFamOpen] = useState(false);
  const [cfName, setCfName] = useState("");
  const [cfOwnerEmail, setCfOwnerEmail] = useState("");
  const [cfOwnerUser, setCfOwnerUser] = useState("");
  const [cfOwnerDisplay, setCfOwnerDisplay] = useState("");
  const [cfOwnerPw, setCfOwnerPw] = useState("");
  const [cfPin, setCfPin] = useState("1234");
  const [cfKids, setCfKids] = useState(3);
  const [cfDevs, setCfDevs] = useState(3);
  const [cfAi, setCfAi] = useState(10);
  const [cfExp, setCfExp] = useState("");
  const [cfNotes, setCfNotes] = useState("");
  const [cfSaving, setCfSaving] = useState(false);

  // Edit Family Quota Modal
  const [editFam, setEditFam] = useState<AdminFamily | null>(null);
  const [efName, setEfName] = useState("");
  const [efKids, setEfKids] = useState(3);
  const [efDevs, setEfDevs] = useState(3);
  const [efAi, setEfAi] = useState(10);
  const [efExp, setEfExp] = useState("");
  const [efNotes, setEfNotes] = useState("");
  const [efSaving, setEfSaving] = useState(false);

  // Create Activation Code Modal
  const [createCodeOpen, setCreateCodeOpen] = useState(false);
  const [ccNote, setCcNote] = useState("");
  const [ccCount, setCcCount] = useState(1);
  const [ccKids, setCcKids] = useState(3);
  const [ccDevs, setCcDevs] = useState(3);
  const [ccAi, setCcAi] = useState(10);
  const [ccUnlimitedTime, setCcUnlimitedTime] = useState(false);
  const [ccDurationDays, setCcDurationDays] = useState(365);
  const [ccValidUntil, setCcValidUntil] = useState("");
  const [ccSaving, setCcSaving] = useState(false);

  // Share QR Modal
  const [shareCode, setShareCode] = useState<AdminActivationCode | null>(null);

  // Credentials result modal
  const [credModal, setCredModal] = useState<{ title: string; username: string; password: string } | null>(null);

  // Delete Family confirm
  const [deleteTarget, setDeleteTarget] = useState<AdminFamily | null>(null);

  // Platform settings form
  const [pubUrl, setPubUrl] = useState("");
  const [defAiQuota, setDefAiQuota] = useState(10);
  const [serverAiCap, setServerAiCap] = useState(150);
  const [googleClientId, setGoogleClientId] = useState("");
  const [googleClientSecret, setGoogleClientSecret] = useState("");
  const [pwLoginEnabled, setPwLoginEnabled] = useState(true);
  const [savingPlatform, setSavingPlatform] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      const [st, fm, cd, pl] = await Promise.all([
        api.adminGetStats(),
        api.adminListFamilies({ search: search.trim() || undefined, status: statusFilter }),
        api.adminListActivationCodes(),
        api.adminGetPlatform(),
      ]);
      setStats(st);
      setFamilies(fm.families ?? []);
      setCodes(cd.codes ?? []);
      setPlatform(pl);
      setPubUrl(pl.public_base_url ?? "");
      setDefAiQuota(pl.default_ai_monthly_quota ?? 10);
      setServerAiCap(pl.server_ai_monthly_cap ?? 150);
      setGoogleClientId(pl.google_client_id ?? "");
      setPwLoginEnabled(pl.password_login_enabled ?? true);
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tải được dữ liệu Super Admin", {
        type: "error",
      });
    }
  }, [search, statusFilter, showAlert]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const copyText = async (val: string, label: string) => {
    try {
      await navigator.clipboard?.writeText(val);
      showAlert(`Đã sao chép ${label}!`, { type: "success" });
    } catch {
      showAlert(`${label}: ${val}`, { type: "info" });
    }
  };

  const handleCreateFamily = async () => {
    const pwEnabled = platform?.password_login_enabled ?? true;
    if (!cfName.trim() || (!cfOwnerEmail.trim() && !cfOwnerUser.trim())) {
      showAlert(
        pwEnabled
          ? "Vui lòng nhập tên gia đình và email Google hoặc tên đăng nhập chủ nhà."
          : "Vui lòng nhập tên gia đình và email Google chủ nhà.",
        { type: "warning" },
      );
      return;
    }
    setCfSaving(true);
    try {
      const res = await api.adminCreateFamily({
        name: cfName.trim(),
        ...(cfOwnerEmail.trim() ? { owner_email: cfOwnerEmail.trim().toLowerCase() } : {}),
        ...(cfOwnerUser.trim() ? { owner_username: cfOwnerUser.trim().toLowerCase() } : {}),
        owner_display_name: cfOwnerDisplay.trim() || "Chủ gia đình",
        owner_password: pwEnabled && cfOwnerPw.trim() ? cfOwnerPw.trim() : undefined,
        parent_pin: cfPin.trim() || "1234",
        max_children: cfKids,
        max_devices: cfDevs,
        ai_monthly_quota: cfAi,
        expires_at: cfExp.trim() || null,
        notes: cfNotes.trim(),
      });
      setCreateFamOpen(false);
      setCfName("");
      setCfOwnerEmail("");
      setCfOwnerUser("");
      setCfOwnerDisplay("");
      setCfOwnerPw("");
      setCfNotes("");
      if (pwEnabled) {
        setCredModal({
          title: `Đã tạo gia đình ${res.name}`,
          username: res.owner_username,
          password: res.temp_password,
        });
      } else {
        showAlert(
          `Đã tạo gia đình ${res.name} (${res.owner_email || res.owner_username})! Chủ nhà chỉ cần bấm "Tiếp tục với Google" để vào.`,
          { type: "success", durationMs: 5000 },
        );
      }
      await loadAll();
      onDataChanged();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tạo được gia đình", { type: "error" });
    } finally {
      setCfSaving(false);
    }
  };

  const openEditFamily = (f: AdminFamily) => {
    setEditFam(f);
    setEfName(f.name);
    setEfKids(f.max_children);
    setEfDevs(f.max_devices);
    setEfAi(f.ai_monthly_quota);
    setEfExp(f.expires_at ? f.expires_at.slice(0, 10) : "");
    setEfNotes(f.notes || "");
  };

  const handleSaveFamily = async () => {
    if (!editFam) return;
    setEfSaving(true);
    try {
      await api.adminUpdateFamily(editFam.id, {
        name: efName.trim() || editFam.name,
        max_children: efKids,
        max_devices: efDevs,
        ai_monthly_quota: efAi,
        expires_at: efExp.trim() ? efExp.trim() : null,
        notes: efNotes.trim(),
      });
      setEditFam(null);
      showAlert(`Đã cập nhật hạn mức cho ${efName}!`, { type: "success" });
      await loadAll();
      onDataChanged();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không cập nhật được gia đình", {
        type: "error",
      });
    } finally {
      setEfSaving(false);
    }
  };

  const handleSuspendToggle = async (f: AdminFamily) => {
    try {
      if (f.effective_status === "suspended") {
        await api.adminResumeFamily(f.id);
        showAlert(`Đã mở lại gia đình ${f.name}!`, { type: "success" });
      } else {
        await api.adminSuspendFamily(f.id);
        showAlert(`Đã tạm khóa gia đình ${f.name}.`, { type: "warning" });
      }
      await loadAll();
      onDataChanged();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Thao tác thất bại", { type: "error" });
    }
  };

  const handleResetOwnerPw = async (f: AdminFamily) => {
    try {
      const res = await api.adminResetOwnerPassword(f.id);
      setCredModal({
        title: `Đã đặt lại mật khẩu chủ nhà ${f.name}`,
        username: res.username,
        password: res.temp_password,
      });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không đặt lại được mật khẩu", {
        type: "error",
      });
    }
  };

  const handleDeleteFamily = async () => {
    if (!deleteTarget) return;
    try {
      await api.adminDeleteFamily(deleteTarget.id);
      setDeleteTarget(null);
      showAlert("Đã xóa gia đình và dữ liệu liên quan.", { type: "info" });
      await loadAll();
      onDataChanged();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được gia đình", { type: "error" });
    }
  };

  const handleCreateCodes = async () => {
    setCcSaving(true);
    try {
      const res = await api.adminCreateActivationCodes({
        note: ccNote.trim(),
        count: ccCount,
        max_children: ccKids,
        max_devices: ccDevs,
        ai_monthly_quota: ccAi,
        duration_days: ccUnlimitedTime ? null : ccDurationDays,
        valid_until: ccValidUntil.trim() || null,
      });
      setCreateCodeOpen(false);
      setCcNote("");
      showAlert(`Đã tạo ${res.codes.length} mã kích hoạt mới!`, { type: "success" });
      await loadAll();
      if (res.codes.length === 1) {
        setShareCode(res.codes[0]);
      } else {
        setSubTab("codes");
      }
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tạo được mã kích hoạt", {
        type: "error",
      });
    } finally {
      setCcSaving(false);
    }
  };

  const handleRevokeCode = async (c: AdminActivationCode) => {
    try {
      await api.adminRevokeActivationCode(c.id);
      showAlert(`Đã thu hồi mã ${c.code}.`, { type: "info" });
      await loadAll();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không thu hồi được mã", { type: "error" });
    }
  };

  const handleSavePlatform = async () => {
    setSavingPlatform(true);
    try {
      await api.adminPatchPlatform({
        public_base_url: pubUrl.trim(),
        default_ai_monthly_quota: defAiQuota,
        server_ai_monthly_cap: serverAiCap,
        google_client_id: googleClientId.trim(),
        ...(googleClientSecret.trim() ? { google_client_secret: googleClientSecret.trim() } : {}),
        password_login_enabled: pwLoginEnabled,
      });
      setGoogleClientSecret("");
      showAlert("Đã lưu cài đặt nền tảng!", { type: "success" });
      await loadAll();
      await refreshAuthMethods();
      onDataChanged();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Lỗi lưu cài đặt nền tảng", { type: "error" });
    } finally {
      setSavingPlatform(false);
    }
  };

  const fullInviteUrl = (c: AdminActivationCode) =>
    c.invite_url.startsWith("http") ? c.invite_url : `${window.location.origin}${c.invite_url}`;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* 4 KPI Cards */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Gia đình hoạt động</span>
          <span className="kpi-value">
            {stats?.families.active ?? 0} / {stats?.families.total ?? 0}
          </span>
          <span className="kpi-sub">
            {stats?.families.suspended ?? 0} tạm khóa · {stats?.families.expiring ?? 0} sắp hết hạn
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Thiết bị Online</span>
          <span className="kpi-value">{stats?.devices.online ?? 0}</span>
          <span className="kpi-sub">
            {stats?.devices.online_tv ?? 0} TV/Box · {stats?.devices.online_mobile ?? 0} Phone/Tablet
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Mã kích hoạt còn hiệu lực</span>
          <span className="kpi-value">{stats?.activation_codes_unused ?? 0} mã</span>
          <span className="kpi-sub">Sẵn sàng gửi cho bạn bè</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">AI hệ thống tháng này</span>
          <span className="kpi-value">
            {stats?.ai_usage.used ?? 0} / {stats?.ai_usage.cap ?? 150}
          </span>
          <span className="kpi-sub">Reset ngày 01 hàng tháng</span>
        </div>
      </div>

      {/* Sub-navigation + Primary CTAs */}
      <div className="row-between" style={{ flexWrap: "wrap", gap: 10 }}>
        <div className="mode-switcher" role="tablist" aria-label="Khu vực Super Admin">
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "families"}
            className={`mode-switch-btn ${subTab === "families" ? "active" : ""}`}
            onClick={() => setSubTab("families")}
          >
            <Users size={13} /> Danh sách Gia đình
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "codes"}
            className={`mode-switch-btn ${subTab === "codes" ? "active" : ""}`}
            onClick={() => setSubTab("codes")}
          >
            <Ticket size={13} /> Mã kích hoạt
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "platform"}
            className={`mode-switch-btn ${subTab === "platform" ? "active" : ""}`}
            onClick={() => setSubTab("platform")}
          >
            <Settings size={13} /> Cài đặt Hệ thống
          </button>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => setCreateFamOpen(true)}
          >
            <Plus size={14} /> Tạo gia đình trực tiếp
          </button>
          <button
            type="button"
            className="btn btn-sm btn-pink"
            onClick={() => setCreateCodeOpen(true)}
          >
            <Ticket size={14} /> Tạo mã kích hoạt mới
          </button>
        </div>
      </div>

      {/* Sub-tab 1: Families */}
      {subTab === "families" ? (
        <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="row-between" style={{ flexWrap: "wrap", gap: 10 }}>
            <input
              className="pipo-input pipo-input-sm"
              style={{ maxWidth: 320, flex: 1, minWidth: 200 }}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Tìm tên gia đình hoặc tài khoản chủ nhà..."
            />
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {(
                [
                  ["all", "Tất cả"],
                  ["active", "Hoạt động"],
                  ["expiring", "Sắp hết hạn"],
                  ["suspended", "Tạm khóa"],
                  ["expired", "Hết hạn"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`chip ${statusFilter === key ? "chip-active" : ""}`}
                  style={{ padding: "5px 10px", fontSize: "0.72rem" }}
                  onClick={() => setStatusFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Gia đình &amp; thành viên</th>
                  <th>Hồ sơ bé</th>
                  <th>Thiết bị</th>
                  <th>AI tháng</th>
                  <th>Hạn sử dụng</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {families.map((f) => {
                  const statusCls =
                    f.effective_status === "suspended" || f.effective_status === "expired"
                      ? "badge-pink"
                      : f.expiring_soon
                        ? "badge-orange"
                        : "badge-green";
                  const statusText =
                    f.effective_status === "suspended"
                      ? "Tạm khóa"
                      : f.effective_status === "expired"
                        ? "Hết hạn"
                        : f.expiring_soon
                          ? "Sắp hết hạn"
                          : "Hoạt động";
                  return (
                    <tr key={f.id}>
                      <td>
                        <div style={{ fontWeight: 800, color: "var(--text-strong)" }}>
                          {f.name}
                          {f.is_owner_family ? (
                            <Crown
                              size={12}
                              color="var(--pipo-pink)"
                              style={{ marginLeft: 5, verticalAlign: "middle" }}
                            />
                          ) : null}
                        </div>
                        <div style={{ fontSize: "0.7rem", color: "var(--text-muted)" }}>
                          Chủ nhà: {f.owner_email || `@${f.owner_username}`} · {f.members_count} thành viên
                        </div>
                      </td>
                      <td style={{ fontWeight: 700 }}>
                        {f.children_count} / {fmtLimit(f.max_children)}
                      </td>
                      <td style={{ fontWeight: 700 }}>
                        <span style={{ color: f.devices_online > 0 ? "var(--pipo-green)" : "var(--text-muted)" }}>
                          ● {f.devices_online}
                        </span>{" "}
                        / {f.devices_total} (max {fmtLimit(f.max_devices)})
                      </td>
                      <td>
                        <span style={{ fontWeight: 700 }}>
                          {f.ai_used} / {f.ai_monthly_quota >= 999 ? "∞" : f.ai_monthly_quota}
                        </span>
                        {f.has_byok ? (
                          <span className="badge badge-blue" style={{ marginLeft: 5, fontSize: "0.62rem" }}>
                            BYOK
                          </span>
                        ) : null}
                      </td>
                      <td style={{ fontWeight: 700 }}>{formatDateVi(f.expires_at)}</td>
                      <td>
                        <span className={`badge ${statusCls}`}>{statusText}</span>
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="btn btn-xs btn-ghost"
                            onClick={() => openEditFamily(f)}
                          >
                            <Sliders size={12} /> Hạn mức
                          </button>
                          {(platform?.password_login_enabled ?? true) ? (
                            <button
                              type="button"
                              className="btn btn-xs btn-ghost"
                              onClick={() => void handleResetOwnerPw(f)}
                            >
                              <KeyRound size={12} /> Reset MK
                            </button>
                          ) : null}
                          {!f.is_owner_family ? (
                            <>
                              <button
                                type="button"
                                className={`btn btn-xs ${f.effective_status === "suspended" ? "btn-green" : "btn-danger-soft"}`}
                                onClick={() => void handleSuspendToggle(f)}
                              >
                                {f.effective_status === "suspended" ? (
                                  <>
                                    <Play size={11} /> Mở lại
                                  </>
                                ) : (
                                  <>
                                    <Ban size={11} /> Khóa
                                  </>
                                )}
                              </button>
                              <button
                                type="button"
                                className="btn-icon danger"
                                aria-label={`Xóa gia đình ${f.name}`}
                                onClick={() => setDeleteTarget(f)}
                              >
                                <Trash2 size={12} />
                              </button>
                            </>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {families.length === 0 ? (
                  <tr>
                    <td colSpan={7} style={{ textAlign: "center", color: "var(--text-muted)", padding: 20 }}>
                      Không tìm thấy gia đình nào phù hợp.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {/* Sub-tab 2: Activation Codes */}
      {subTab === "codes" ? (
        <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="card-title" style={{ marginBottom: 0 }}>
            <span>Danh sách mã kích hoạt ({codes.length})</span>
            <button
              type="button"
              className="btn btn-xs btn-pink"
              onClick={() => setCreateCodeOpen(true)}
            >
              <Plus size={12} /> Tạo mã mới
            </button>
          </div>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Mã kích hoạt</th>
                  <th>Ghi chú</th>
                  <th>Hạn mức</th>
                  <th>Thời hạn</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {codes.map((c) => {
                  const effCls =
                    c.effective_status === "unused"
                      ? "badge-green"
                      : c.effective_status === "used"
                        ? "badge-blue"
                        : "badge-muted";
                  const effLbl =
                    c.effective_status === "unused"
                      ? "Chưa dùng"
                      : c.effective_status === "used"
                        ? `Đã dùng · ${c.used_family_name || ""}`
                        : c.effective_status === "revoked"
                          ? "Đã thu hồi"
                          : "Hết hạn";
                  return (
                    <tr key={c.id}>
                      <td style={{ fontWeight: 900, letterSpacing: "0.05em", color: "var(--text-strong)" }}>
                        {c.code}
                      </td>
                      <td>{c.note || "—"}</td>
                      <td style={{ fontWeight: 600 }}>
                        {fmtLimit(c.max_children)} bé · {fmtLimit(c.max_devices)} TB · {c.ai_monthly_quota} AI/th
                      </td>
                      <td>
                        {c.duration_days ? `${c.duration_days} ngày` : "Vĩnh viễn"}
                        {c.valid_until ? (
                          <div style={{ fontSize: "0.68rem", color: "var(--text-muted)" }}>
                            Hạn nhập: {formatDateVi(c.valid_until)}
                          </div>
                        ) : null}
                      </td>
                      <td>
                        <span className={`badge ${effCls}`}>{effLbl}</span>
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: 5 }}>
                          {c.effective_status === "unused" ? (
                            <>
                              <button
                                type="button"
                                className="btn btn-xs btn-ghost"
                                onClick={() => setShareCode(c)}
                              >
                                <QrCode size={12} /> Chia sẻ QR
                              </button>
                              <button
                                type="button"
                                className="btn btn-xs btn-danger-soft"
                                onClick={() => void handleRevokeCode(c)}
                              >
                                Thu hồi
                              </button>
                            </>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {codes.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: "center", color: "var(--text-muted)", padding: 20 }}>
                      Chưa có mã kích hoạt nào.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {/* Sub-tab 3: Platform Settings */}
      {subTab === "platform" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 11 }}>
            <h2 className="card-title" style={{ marginBottom: 0 }}>
              Cài đặt nền tảng (toàn hệ thống)
            </h2>
            <div>
              <label className="field-label" htmlFor="adm-public-url">
                Public Base URL (dùng cho link mời kích hoạt &amp; ghép nối thiết bị từ xa)
              </label>
              <input
                id="adm-public-url"
                className="pipo-input pipo-input-sm"
                value={pubUrl}
                onChange={(e) => setPubUrl(e.target.value)}
                placeholder="https://kidtv.pipotools.io.vn"
              />
            </div>
            <div className="grid-2">
              <div className="grid-item">
                <label className="field-label" htmlFor="adm-def-ai">
                  Quota AI mặc định cho mã mới (lượt/tháng)
                </label>
                <NumberInput
                  id="adm-def-ai"
                  min={0}
                  max={500}
                  fallback={10}
                  className="pipo-input pipo-input-sm"
                  value={defAiQuota}
                  onChange={setDefAiQuota}
                />
              </div>
              <div className="grid-item">
                <label className="field-label" htmlFor="adm-cap-ai">
                  Trần AI dùng chung toàn server / tháng
                </label>
                <NumberInput
                  id="adm-cap-ai"
                  min={0}
                  max={100000}
                  fallback={150}
                  className="pipo-input pipo-input-sm"
                  value={serverAiCap}
                  onChange={setServerAiCap}
                />
              </div>
            </div>
            <div className="divider" style={{ margin: "4px 0" }} />
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                <strong style={{ fontSize: "0.84rem", color: "var(--text-strong)" }}>
                  Đăng nhập Google 1 chạm (OAuth 2.0)
                </strong>
                <span className={`badge ${platform?.google_enabled ? "badge-green" : "badge-muted"}`}>
                  {platform?.google_enabled ? "Đang bật" : "Chưa cấu hình"}
                </span>
              </div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                Email Super Admin: <strong>{platform?.super_admin_email || "Chưa gắn"}</strong>
              </div>
              {platform?.google_redirect_uri ? (
                <div className="temp-pw-box" style={{ padding: "8px 10px" }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: "0.66rem", fontWeight: 700, color: "var(--text-muted)" }}>
                      Authorized Redirect URI (dán vào Google Cloud Console)
                    </div>
                    <code style={{ fontSize: "0.72rem", wordBreak: "break-all" }}>
                      {platform.google_redirect_uri}
                    </code>
                  </div>
                  <button
                    type="button"
                    className="btn btn-xs btn-ghost"
                    onClick={() => void copyText(platform.google_redirect_uri || "", "Redirect URI")}
                  >
                    <Copy size={12} /> Chép
                  </button>
                </div>
              ) : null}
              <div className="grid-2">
                <div className="grid-item">
                  <label className="field-label" htmlFor="adm-g-cid">
                    Google Client ID
                  </label>
                  <input
                    id="adm-g-cid"
                    className="pipo-input pipo-input-sm"
                    value={googleClientId}
                    onChange={(e) => setGoogleClientId(e.target.value)}
                    placeholder="xxxx.apps.googleusercontent.com"
                  />
                </div>
                <div className="grid-item">
                  <label className="field-label" htmlFor="adm-g-sec">
                    Google Client Secret {platform?.google_client_secret_set ? "(đã lưu)" : ""}
                  </label>
                  <input
                    id="adm-g-sec"
                    type="password"
                    className="pipo-input pipo-input-sm"
                    value={googleClientSecret}
                    onChange={(e) => setGoogleClientSecret(e.target.value)}
                    placeholder={platform?.google_client_secret_set ? "Để trống nếu giữ nguyên" : "GOCSPX-..."}
                  />
                </div>
              </div>
              <div className="row-between">
                <div>
                  <span className="row-label">Cho phép đăng nhập bằng mật khẩu</span>
                  <div className="row-sub">
                    Nên tắt sau khi bật Google 1 chạm để tránh dò mật khẩu.
                  </div>
                </div>
                <button
                  type="button"
                  className={`toggle ${pwLoginEnabled ? "on" : ""}`}
                  aria-label="Cho phép đăng nhập bằng mật khẩu"
                  onClick={() => setPwLoginEnabled((v) => !v)}
                />
              </div>
            </div>
            <div>
              <button
                type="button"
                className="btn btn-sm btn-pink"
                disabled={savingPlatform}
                onClick={() => void handleSavePlatform()}
              >
                <Save size={14} /> {savingPlatform ? "Đang lưu..." : "Lưu cài đặt nền tảng"}
              </button>
            </div>
          </div>

          {platform ? (
            <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div className="card-title" style={{ marginBottom: 0 }}>
                Phân bổ phiên bản APK Android
              </div>
              <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                Bản hiện hành trên server: <strong>v{platform.tv_apk_version_name}</strong> (code {platform.tv_apk_version_code})
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {platform.apk_distribution.map((item) => (
                  <span key={item.version} className="badge badge-blue">
                    v{item.version}: {item.count} thiết bị
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          <BackupRestoreCard onRefresh={() => { void loadAll(); onDataChanged(); }} />
        </div>
      ) : null}

      {/* Create Family Modal */}
      <Modal
        open={createFamOpen}
        title="Tạo gia đình trực tiếp"
        onClose={() => setCreateFamOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setCreateFamOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" disabled={cfSaving} onClick={() => void handleCreateFamily()}>
              {cfSaving ? "Đang tạo..." : "Tạo gia đình"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên gia đình</label>
          <input className="pipo-input pipo-input-sm" value={cfName} onChange={(e) => setCfName(e.target.value)} placeholder="VD: Nhà chị Hương" />
        </div>
        <div>
          <label className="field-label">Email Google chủ nhà</label>
          <input
            type="email"
            className="pipo-input pipo-input-sm"
            value={cfOwnerEmail}
            onChange={(e) => setCfOwnerEmail(e.target.value.replace(/\s/g, ""))}
            placeholder="me.huong@gmail.com"
          />
        </div>
        <div className="grid-2">
          {(platform?.password_login_enabled ?? true) ? (
            <div className="grid-item">
              <label className="field-label">Tên đăng nhập (tùy chọn nếu có email)</label>
              <input className="pipo-input pipo-input-sm" value={cfOwnerUser} onChange={(e) => setCfOwnerUser(e.target.value.replace(/\s/g, ""))} placeholder="me.huong" />
            </div>
          ) : null}
          <div className="grid-item">
            <label className="field-label">Tên hiển thị chủ nhà</label>
            <input className="pipo-input pipo-input-sm" value={cfOwnerDisplay} onChange={(e) => setCfOwnerDisplay(e.target.value)} placeholder="Mẹ Hương" />
          </div>
        </div>
        <div className="grid-2">
          {(platform?.password_login_enabled ?? true) ? (
            <div className="grid-item">
              <label className="field-label">Mật khẩu (bỏ trống tự sinh)</label>
              <input className="pipo-input pipo-input-sm" value={cfOwnerPw} onChange={(e) => setCfOwnerPw(e.target.value)} placeholder="Tự sinh nếu trống" />
            </div>
          ) : null}
          <div className="grid-item">
            <label className="field-label">PIN TV (4–6 số)</label>
            <input className="pipo-input pipo-input-sm" value={cfPin} maxLength={6} onChange={(e) => setCfPin(e.target.value.replace(/\D/g, ""))} />
          </div>
        </div>
        <div className="quota-grid">
          <div className="grid-item">
            <label className="field-label">Số bé (99 = ∞)</label>
            <NumberInput min={1} max={99} fallback={3} className="pipo-input pipo-input-sm" value={cfKids} onChange={setCfKids} />
          </div>
          <div className="grid-item">
            <label className="field-label">Thiết bị (99 = ∞)</label>
            <NumberInput min={1} max={99} fallback={3} className="pipo-input pipo-input-sm" value={cfDevs} onChange={setCfDevs} />
          </div>
          <div className="grid-item">
            <label className="field-label">AI / tháng</label>
            <NumberInput min={0} max={500} fallback={10} className="pipo-input pipo-input-sm" value={cfAi} onChange={setCfAi} />
          </div>
        </div>
        <div>
          <label className="field-label">Hạn sử dụng (bỏ trống = Vĩnh viễn)</label>
          <input type="date" className="pipo-input pipo-input-sm" style={{ paddingRight: 32 }} value={cfExp} onChange={(e) => setCfExp(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Ghi chú</label>
          <input className="pipo-input pipo-input-sm" value={cfNotes} onChange={(e) => setCfNotes(e.target.value)} placeholder="Ghi chú nội bộ..." />
        </div>
      </Modal>

      {/* Edit Family Quota Modal */}
      <Modal
        open={Boolean(editFam)}
        title={`Cập nhật hạn mức — ${editFam?.name ?? ""}`}
        onClose={() => setEditFam(null)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditFam(null)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" disabled={efSaving} onClick={() => void handleSaveFamily()}>
              {efSaving ? "Đang lưu..." : "Lưu thay đổi"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên gia đình</label>
          <input className="pipo-input pipo-input-sm" value={efName} onChange={(e) => setEfName(e.target.value)} />
        </div>
        <div className="quota-grid">
          <div className="grid-item">
            <label className="field-label">Số bé (99 = ∞)</label>
            <NumberInput min={1} max={99} fallback={3} className="pipo-input pipo-input-sm" value={efKids} onChange={setEfKids} />
          </div>
          <div className="grid-item">
            <label className="field-label">Thiết bị (99 = ∞)</label>
            <NumberInput min={1} max={99} fallback={3} className="pipo-input pipo-input-sm" value={efDevs} onChange={setEfDevs} />
          </div>
          <div className="grid-item">
            <label className="field-label">AI / tháng</label>
            <NumberInput min={0} max={500} fallback={10} className="pipo-input pipo-input-sm" value={efAi} onChange={setEfAi} />
          </div>
        </div>
        <div>
          <label className="field-label">Hạn sử dụng (bỏ trống = Vĩnh viễn)</label>
          <input type="date" className="pipo-input pipo-input-sm" style={{ paddingRight: 32 }} value={efExp} onChange={(e) => setEfExp(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Ghi chú</label>
          <input className="pipo-input pipo-input-sm" value={efNotes} onChange={(e) => setEfNotes(e.target.value)} />
        </div>
      </Modal>

      {/* Create Activation Code Modal */}
      <Modal
        open={createCodeOpen}
        title="Tạo mã kích hoạt mới"
        onClose={() => setCreateCodeOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setCreateCodeOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" disabled={ccSaving} onClick={() => void handleCreateCodes()}>
              {ccSaving ? "Đang tạo..." : "Tạo mã kích hoạt"}
            </button>
          </>
        }
      >
        <div className="grid-2">
          <div className="grid-item">
            <label className="field-label">Ghi chú (gửi ai?)</label>
            <input className="pipo-input pipo-input-sm" value={ccNote} onChange={(e) => setCcNote(e.target.value)} placeholder="VD: Tặng nhà anh Hùng" />
          </div>
          <div className="grid-item">
            <label className="field-label">Số lượng mã (1–10)</label>
            <NumberInput min={1} max={10} fallback={1} className="pipo-input pipo-input-sm" value={ccCount} onChange={setCcCount} />
          </div>
        </div>
        <div className="quota-grid">
          <div className="grid-item">
            <label className="field-label">Số bé (99 = ∞)</label>
            <NumberInput min={1} max={99} fallback={3} className="pipo-input pipo-input-sm" value={ccKids} onChange={setCcKids} />
          </div>
          <div className="grid-item">
            <label className="field-label">Thiết bị (99 = ∞)</label>
            <NumberInput min={1} max={99} fallback={3} className="pipo-input pipo-input-sm" value={ccDevs} onChange={setCcDevs} />
          </div>
          <div className="grid-item">
            <label className="field-label">AI / tháng</label>
            <NumberInput min={0} max={500} fallback={10} className="pipo-input pipo-input-sm" value={ccAi} onChange={setCcAi} />
          </div>
        </div>
        <div className="row-between">
          <span className="row-label">Thời hạn sử dụng vĩnh viễn</span>
          <button
            type="button"
            className={`toggle ${ccUnlimitedTime ? "on" : ""}`}
            aria-label="Thời hạn vĩnh viễn"
            onClick={() => setCcUnlimitedTime((v) => !v)}
          />
        </div>
        {!ccUnlimitedTime ? (
          <div>
            <label className="field-label">Số ngày sử dụng (sau khi kích hoạt)</label>
            <NumberInput min={1} max={3650} fallback={365} className="pipo-input pipo-input-sm" value={ccDurationDays} onChange={setCcDurationDays} />
          </div>
        ) : null}
        <div>
          <label className="field-label">Hạn chót nhập mã (tùy chọn)</label>
          <input type="date" className="pipo-input pipo-input-sm" style={{ paddingRight: 32 }} value={ccValidUntil} onChange={(e) => setCcValidUntil(e.target.value)} />
        </div>
      </Modal>

      {/* Share QR & Link Modal */}
      <Modal
        open={Boolean(shareCode)}
        title={`Chia sẻ mã kích hoạt — ${shareCode?.code ?? ""}`}
        onClose={() => setShareCode(null)}
        footer={
          <button type="button" className="btn btn-sm btn-pink" onClick={() => setShareCode(null)}>
            Xong
          </button>
        }
      >
        {shareCode ? (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12 }}>
            <QrCodeSvg value={fullInviteUrl(shareCode)} size={180} label="Mã QR mời kích hoạt gia đình" />
            <div style={{ fontSize: "1.15rem", fontWeight: 900, letterSpacing: "0.08em", color: "var(--pipo-pink)" }}>
              {shareCode.code}
            </div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", textAlign: "center" }}>
              Gói: {fmtLimit(shareCode.max_children)} bé · {fmtLimit(shareCode.max_devices)} thiết bị · {shareCode.ai_monthly_quota} AI/tháng ·{" "}
              {shareCode.duration_days ? `${shareCode.duration_days} ngày` : "Vĩnh viễn"}
            </div>
            <div className="grid-2" style={{ width: "100%" }}>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => void copyText(shareCode.code, "mã kích hoạt")}>
                <Copy size={13} /> Chép mã
              </button>
              <button type="button" className="btn btn-sm btn-pink" onClick={() => void copyText(fullInviteUrl(shareCode), "link mời")}>
                <Copy size={13} /> Chép link mời
              </button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Credentials Result Modal */}
      <Modal
        open={Boolean(credModal)}
        title={credModal?.title ?? "Thông tin tài khoản"}
        onClose={() => setCredModal(null)}
        footer={
          <button type="button" className="btn btn-sm btn-pink" onClick={() => setCredModal(null)}>
            Đã lưu lại
          </button>
        }
      >
        {credModal ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="temp-pw-box">
              <div>
                <div style={{ fontSize: "0.68rem", color: "var(--text-muted)", fontWeight: 700 }}>Tên đăng nhập</div>
                <div style={{ fontSize: "0.95rem", fontWeight: 900 }}>{credModal.username}</div>
              </div>
              <button type="button" className="btn btn-xs btn-ghost" onClick={() => void copyText(credModal.username, "tên đăng nhập")}>
                <Copy size={12} /> Chép
              </button>
            </div>
            <div className="temp-pw-box">
              <div>
                <div style={{ fontSize: "0.68rem", color: "var(--text-muted)", fontWeight: 700 }}>Mật khẩu tạm</div>
                <div style={{ fontSize: "1.05rem", fontWeight: 900, color: "var(--pipo-pink)" }}>{credModal.password}</div>
              </div>
              <button type="button" className="btn btn-xs btn-pink" onClick={() => void copyText(credModal.password, "mật khẩu tạm")}>
                <Copy size={12} /> Chép MK
              </button>
            </div>
          </div>
        ) : null}
      </Modal>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Xóa gia đình?"
        message={`Bạn chắc chắn muốn xóa toàn bộ dữ liệu của gia đình "${deleteTarget?.name ?? ""}"? Không thể hoàn tác.`}
        confirmLabel="Xóa gia đình"
        onConfirm={() => void handleDeleteFamily()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
