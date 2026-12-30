import { useEffect, useState } from "react";
import {
  Copy,
  Download,
  KeyRound,
  Link2,
  Lock,
  LogOut,
  Plus,
  RefreshCw,
  Smartphone,
  Trash2,
  UserCog,
} from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import type { AuthUser, DeviceType, LiveState, ManagedDevice, SystemSettings } from "../../types";
import { Modal } from "../Modal";
import { QrCodeSvg } from "../QrCodeSvg";

interface DevicesSecurityCardProps {
  draft: SystemSettings;
  live?: LiveState;
  devices: ManagedDevice[];
  newPin: string;
  setNewPin: (v: string) => void;
  patchDraft: (partial: Partial<SystemSettings>) => void;
  onRefresh: () => void;
  onLoggedOut: () => void;
  canManageSettings?: boolean;
  isSuperAdmin?: boolean;
  maxDevices?: number;
  isFamilyActive?: boolean;
  currentUser?: AuthUser | null;
  passwordLoginEnabled?: boolean;
  onProfileUpdated?: () => void;
}

export function DevicesSecurityCard({
  draft,
  live,
  devices,
  newPin,
  setNewPin,
  patchDraft,
  onRefresh,
  onLoggedOut,
  canManageSettings = true,
  isSuperAdmin = true,
  maxDevices = 99,
  isFamilyActive = true,
  currentUser = null,
  passwordLoginEnabled = true,
  onProfileUpdated,
}: DevicesSecurityCardProps) {
  const { showAlert } = useAlert();
  const [triggeringUpdate, setTriggeringUpdate] = useState(false);
  const [addDeviceOpen, setAddDeviceOpen] = useState(false);
  const [newDevName, setNewDevName] = useState("");
  const [newDevType, setNewDevType] = useState<DeviceType>("phone");
  const [newDevIp, setNewDevIp] = useState("");
  const [creatingDev, setCreatingDev] = useState(false);
  const [pairingInfo, setPairingInfo] = useState<{
    device_id: string;
    device_name: string;
    code: string;
    server_url: string;
    expires_at_ms: number;
  } | null>(null);
  const [pairingLeftSec, setPairingLeftSec] = useState(0);
  const [generatingPairCode, setGeneratingPairCode] = useState(false);
  const [pairQrTab, setPairQrTab] = useState<"kid" | "apk">("kid");
  const [pairApkUrl, setPairApkUrl] = useState("");
  const [loadingPairApk, setLoadingPairApk] = useState(false);
  const [sharingApk, setSharingApk] = useState(false);
  const [pwdOpen, setPwdOpen] = useState(false);
  const [curPwd, setCurPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [profileOpen, setProfileOpen] = useState(false);
  const [profName, setProfName] = useState(currentUser?.display_name ?? "");
  const [profEmoji, setProfEmoji] = useState(currentUser?.avatar_emoji ?? "👤");
  const [savingProf, setSavingProf] = useState(false);

  const deviceQuotaFull = maxDevices < 99 && devices.length >= maxDevices;

  useEffect(() => {
    if (!pairingInfo) {
      setPairingLeftSec(0);
      return;
    }
    const tick = () => {
      setPairingLeftSec(Math.max(0, Math.round((pairingInfo.expires_at_ms - Date.now()) / 1000)));
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [pairingInfo]);

  const handleCopyTvToken = async () => {
    try {
      const { tv_token } = await api.getTvToken();
      await navigator.clipboard?.writeText(tv_token);
      showAlert(`Đã sao chép TV Token (${tv_token.slice(0, 6)}...)!`, { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không lấy được TV Token", { type: "error" });
    }
  };

  const handleTriggerTvUpdate = async (deviceId?: string) => {
    setTriggeringUpdate(true);
    try {
      const res = await api.triggerTvUpdate(deviceId);
      if (res.delivered_tv_clients > 0) {
        showAlert("Đã gửi lệnh tải & cập nhật APK tới thiết bị!", { type: "success" });
      } else {
        showAlert("Thiết bị hiện đang offline nên chưa nhận được lệnh cập nhật.", { type: "warning" });
      }
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không gửi được lệnh cập nhật", {
        type: "error",
      });
    } finally {
      setTriggeringUpdate(false);
    }
  };

  const handleCopyDeviceToken = async (device: ManagedDevice) => {
    try {
      const { device_token } = await api.getDeviceToken(device.id);
      await navigator.clipboard?.writeText(device_token);
      showAlert(`Đã sao chép token của ${device.name}!`, { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không lấy được token thiết bị", {
        type: "error",
      });
    }
  };

  const closePairingModal = () => {
    setPairingInfo(null);
    setPairQrTab("kid");
    setPairApkUrl("");
  };

  const ensurePairApkUrl = async () => {
    if (pairApkUrl || loadingPairApk) return;
    setLoadingPairApk(true);
    try {
      const res = await api.createApkShareLink();
      setPairApkUrl(`${window.location.origin}${res.url_path}`);
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tạo được link tải APK", {
        type: "error",
      });
    } finally {
      setLoadingPairApk(false);
    }
  };

  const handleOpenPairingCode = async (deviceId: string, deviceName?: string) => {
    setGeneratingPairCode(true);
    try {
      const res = await api.createDevicePairingCode(deviceId);
      setPairQrTab("kid");
      setPairApkUrl("");
      setPairingInfo({
        device_id: res.device_id,
        device_name: res.device_name || deviceName || "Thiết bị",
        code: res.code,
        server_url: res.server_url,
        expires_at_ms: Date.now() + res.expires_in_sec * 1000,
      });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tạo được mã ghép nối 6 số", {
        type: "error",
      });
    } finally {
      setGeneratingPairCode(false);
    }
  };

  const handleCopyApkShareLink = async () => {
    setSharingApk(true);
    try {
      const res = await api.createApkShareLink();
      const fullUrl = `${window.location.origin}${res.url_path}`;
      if (pairingInfo) setPairApkUrl(fullUrl);
      await navigator.clipboard?.writeText(fullUrl).catch(() => undefined);
      showAlert(`Đã sao chép link tải APK v${res.version_name} (hiệu lực 15 phút)!`, {
        type: "success",
        durationMs: 5000,
      });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không tạo được link tải APK", {
        type: "error",
      });
    } finally {
      setSharingApk(false);
    }
  };

  const handleCopyKidWebLink = async (pairCode?: string) => {
    const suffix = pairCode ? `?code=${pairCode}` : "";
    const fullUrl = `${window.location.origin}/kid${suffix}`;
    try {
      await navigator.clipboard?.writeText(fullUrl);
      showAlert(
        pairCode
          ? `Đã chép link /kid kèm mã ${pairCode} cho iPhone/iPad!`
          : `Đã chép link ${fullUrl} cho iPhone/iPad!`,
        { type: "success" },
      );
    } catch {
      showAlert(`Link cho bé: ${fullUrl}`, { type: "info" });
    }
  };

  const handleCopyPairingCode = async () => {
    if (!pairingInfo) return;
    try {
      await navigator.clipboard?.writeText(pairingInfo.code);
      showAlert(`Đã sao chép mã ghép nối ${pairingInfo.code}!`, { type: "success" });
    } catch {
      showAlert(`Mã ghép nối: ${pairingInfo.code}`, { type: "info" });
    }
  };

  const handleCreateDevice = async () => {
    if (!newDevName.trim()) {
      showAlert("Vui lòng nhập tên thiết bị.", { type: "warning" });
      return;
    }
    setCreatingDev(true);
    try {
      const created = await api.createDevice({
        name: newDevName.trim(),
        device_type: newDevType,
        ip_address: newDevIp.trim(),
      });
      setAddDeviceOpen(false);
      setNewDevName("");
      setNewDevIp("");
      setNewDevType("phone");
      showAlert(`Đã thêm "${created.name}"! Đang tạo mã ghép nối 6 số...`, { type: "success" });
      onRefresh();
      void handleOpenPairingCode(created.id, created.name);
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không thêm được thiết bị", { type: "error" });
    } finally {
      setCreatingDev(false);
    }
  };

  const handleDeleteDevice = async (device: ManagedDevice) => {
    try {
      await api.deleteDevice(device.id);
      showAlert(`Đã xóa thiết bị ${device.name}.`, { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được thiết bị", { type: "error" });
    }
  };

  const handleChangePwd = async () => {
    try {
      await api.changePassword(curPwd, newPwd);
      setCurPwd("");
      setNewPwd("");
      setPwdOpen(false);
      showAlert("Đã đổi mật khẩu đăng nhập Web PWA!", { type: "success" });
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Đổi mật khẩu thất bại", { type: "error" });
    }
  };

  const handleSaveMyProfile = async () => {
    if (!profName.trim()) {
      showAlert("Vui lòng nhập tên hiển thị.", { type: "warning" });
      return;
    }
    setSavingProf(true);
    try {
      await api.updateMe({ display_name: profName.trim(), avatar_emoji: profEmoji.trim() || "👤" });
      setProfileOpen(false);
      showAlert("Đã cập nhật hồ sơ cá nhân!", { type: "success" });
      onProfileUpdated?.();
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Cập nhật thất bại", { type: "error" });
    } finally {
      setSavingProf(false);
    }
  };

  const handleLogout = async () => {
    await api.logout();
    onLoggedOut();
  };

  return (
    <>
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          <span className="card-title-inline">
            <Lock size={15} color="var(--text-muted)" />
            Bảo mật &amp; Thiết bị
          </span>
        </h2>
        {canManageSettings ? (
          <>
            <div>
              <label className="field-label">Đổi mã PIN Bố Mẹ (4–6 số, để trống nếu giữ nguyên)</label>
              <input
                type="password"
                inputMode="numeric"
                maxLength={6}
                className="pipo-input pipo-input-sm"
                disabled={!isFamilyActive}
                value={newPin}
                onChange={(e) => setNewPin(e.target.value.replace(/\D/g, ""))}
                placeholder="Nhập PIN mới..."
              />
            </div>
            <div className="row-between">
              <span className="row-label">Tự khóa Adult Mode</span>
              <select
                className="pipo-select pipo-input-sm"
                style={{ width: 140 }}
                disabled={!isFamilyActive}
                value={draft.adult_auto_lock}
                onChange={(e) => patchDraft({ adult_auto_lock: e.target.value })}
              >
                <option value="standby">Khi tắt TV</option>
                <option value="60">Sau 60 phút</option>
                <option value="120">Sau 120 phút</option>
                <option value="240">Sau 240 phút</option>
              </select>
            </div>
          </>
        ) : null}
        <div className="card-title" style={{ marginBottom: 0 }}>
          <span style={{ fontSize: "0.78rem", fontWeight: 800, color: "var(--text-muted)" }}>
            Thiết bị quản lý ({devices.length || 1}{maxDevices < 99 ? `/${maxDevices}` : ""})
          </span>
          <button
            type="button"
            className="btn btn-xs btn-ghost"
            disabled={!isFamilyActive || deviceQuotaFull}
            title={
              !isFamilyActive
                ? "Tài khoản gia đình đang hết hạn hoặc tạm khóa"
                : deviceQuotaFull
                  ? `Đã đạt giới hạn ${devices.length}/${maxDevices} thiết bị`
                  : undefined
            }
            onClick={() => setAddDeviceOpen(true)}
          >
            <Plus size={13} /> {deviceQuotaFull ? `Đã đủ ${devices.length}/${maxDevices}` : "Thêm thiết bị"}
          </button>
        </div>
        <div
          style={{
            display: "flex",
            gap: 6,
            flexWrap: "wrap",
            padding: "8px 10px",
            background: "var(--background)",
            borderRadius: 12,
            border: "1px solid var(--border)",
          }}
        >
          {draft.tv_apk_available ? (
            <>
              <a
                href="/api/tv/app-apk"
                download
                className="btn btn-xs btn-pink"
                style={{ textDecoration: "none" }}
              >
                <Download size={12} /> Tải APK (TV &amp; Android)
              </a>
              <button
                type="button"
                className="btn btn-xs btn-ghost"
                disabled={sharingApk}
                onClick={() => void handleCopyApkShareLink()}
              >
                <Link2 size={12} /> {sharingApk ? "Đang tạo..." : "Chép link tải APK (15p)"}
              </button>
            </>
          ) : null}
          <button
            type="button"
            className="btn btn-xs btn-ghost"
            onClick={() => void handleCopyKidWebLink()}
          >
            <Smartphone size={12} /> Chép link /kid (iPhone/iPad)
          </button>
        </div>
        {devices.length > 0 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {devices.map((d) => {
              const icon = d.device_type === "tv" ? "📺" : d.device_type === "tablet" ? "📲" : "📱";
              const typeLabel =
                d.device_type === "tv" ? "TV" : d.device_type === "tablet" ? "Tablet" : "Điện thoại";
              const hasNewer =
                draft.tv_apk_available &&
                d.apk_version &&
                d.apk_version !== draft.tv_apk_version_name;
              return (
                <div key={d.id} className="list-item" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <span style={{ fontSize: "0.84rem", fontWeight: 800, color: "var(--text-strong)" }}>
                        {icon} {d.name}
                      </span>
                      <span className={`badge ${d.online ? "badge-green" : "badge-muted"}`}>
                        {d.online ? "Online" : "Offline"}
                      </span>
                      {draft.tv_apk_available ? (
                        <span className={`badge ${hasNewer ? "badge-orange" : "badge-blue"}`}>
                          {hasNewer ? "Có bản mới" : "Sẵn sàng OTA"}
                        </span>
                      ) : null}
                    </div>
                    <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", fontWeight: 600, marginTop: 3 }}>
                      {typeLabel}
                      {d.ip_address ? ` · ${d.ip_address}` : ""}
                      {d.apk_version ? ` · v${d.apk_version}` : ""}
                      {` · Server v${draft.tv_apk_version_name}`}
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    {draft.tv_apk_available ? (
                      <button
                        type="button"
                        className="btn btn-xs btn-pink"
                        disabled={triggeringUpdate}
                        onClick={() => void handleTriggerTvUpdate(d.id)}
                      >
                        <RefreshCw size={12} /> Cập nhật TV
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="btn btn-xs btn-ghost"
                      disabled={generatingPairCode}
                      onClick={() => void handleOpenPairingCode(d.id, d.name)}
                    >
                      <KeyRound size={12} /> Mã 6 số
                    </button>
                    <button
                      type="button"
                      className="btn btn-xs btn-ghost"
                      onClick={() => void handleCopyDeviceToken(d)}
                    >
                      <Copy size={12} /> Token
                    </button>
                    {!d.is_default ? (
                      <button
                        type="button"
                        className="btn-icon danger"
                        style={{ marginLeft: "auto" }}
                        aria-label={`Xóa thiết bị ${d.name}`}
                        onClick={() => void handleDeleteDevice(d)}
                      >
                        <Trash2 size={12} />
                      </button>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="list-item" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span style={{ fontSize: "0.84rem", fontWeight: 800, color: "var(--text-strong)" }}>
                  FPT Play 650{isSuperAdmin && draft.tv_device_ip ? ` · ${draft.tv_device_ip}` : ""}
                </span>
                {draft.tv_apk_available ? (
                  <span
                    className={`badge ${
                      live?.apk_version && live.apk_version !== draft.tv_apk_version_name
                        ? "badge-orange"
                        : "badge-green"
                    }`}
                  >
                    {live?.apk_version && live.apk_version !== draft.tv_apk_version_name
                      ? "Có bản mới"
                      : "Sẵn sàng OTA"}
                  </span>
                ) : null}
              </div>
              <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", fontWeight: 600, marginTop: 3 }}>
                {live?.online && live.apk_version
                  ? `TV đang chạy: v${live.apk_version} · `
                  : "TV chưa kết nối · "}
                Server: v{draft.tv_apk_version_name} (code {draft.tv_apk_version_code})
                {!draft.tv_apk_available ? " · Chưa có file APK trên server" : ""}
              </div>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              {draft.tv_apk_available ? (
                <button
                  type="button"
                  className="btn btn-xs btn-pink"
                  disabled={triggeringUpdate}
                  onClick={() => void handleTriggerTvUpdate()}
                >
                  <RefreshCw size={12} /> {triggeringUpdate ? "Đang gửi..." : "Cập nhật TV"}
                </button>
              ) : null}
              <button type="button" className="btn btn-xs btn-ghost" onClick={() => void handleCopyTvToken()}>
                <Copy size={12} /> Token
              </button>
            </div>
          </div>
        )}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {currentUser ? (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              style={{ flex: 1 }}
              onClick={() => {
                setProfName(currentUser.display_name);
                setProfEmoji(currentUser.avatar_emoji || "👤");
                setProfileOpen(true);
              }}
            >
              <UserCog size={14} /> Hồ sơ cá nhân
            </button>
          ) : null}
          {passwordLoginEnabled ? (
            <button type="button" className="btn btn-sm btn-ghost" style={{ flex: 1 }} onClick={() => setPwdOpen(true)}>
              <KeyRound size={14} /> Đổi mật khẩu
            </button>
          ) : null}
          <button type="button" className="btn btn-sm btn-danger-soft" style={{ flex: 1 }} onClick={() => void handleLogout()}>
            <LogOut size={14} /> Đăng xuất
          </button>
        </div>
      </div>

      {/* Add Device Modal */}
      <Modal
        open={addDeviceOpen}
        title="Thêm thiết bị Android"
        onClose={() => setAddDeviceOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAddDeviceOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={creatingDev}
              onClick={() => void handleCreateDevice()}
            >
              {creatingDev ? "Đang tạo..." : "Tạo thiết bị"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Tên thiết bị</label>
          <input
            className="pipo-input"
            value={newDevName}
            onChange={(e) => setNewDevName(e.target.value)}
            placeholder="VD: Điện thoại Bé Na, TV Phòng Ngủ..."
          />
        </div>
        <div>
          <label className="field-label">Loại thiết bị</label>
          <select
            className="pipo-select"
            value={newDevType}
            onChange={(e) => setNewDevType(e.target.value as DeviceType)}
          >
            <option value="phone">📱 Điện thoại (Android / iPhone)</option>
            <option value="tablet">📲 Máy tính bảng (Android / iPad)</option>
            <option value="tv">📺 Android TV / Box</option>
          </select>
        </div>
        <div>
          <label className="field-label">Địa chỉ IP (tùy chọn — bỏ trống cho điện thoại/iPad)</label>
          <input
            className="pipo-input"
            value={newDevIp}
            onChange={(e) => setNewDevIp(e.target.value)}
            placeholder="Chỉ cần ghi chú cho TV Box (VD: 192.168.1.65)"
          />
        </div>
      </Modal>

      {/* Pairing Code 6-digit Modal */}
      <Modal
        open={Boolean(pairingInfo)}
        title={`Mã ghép nối 6 số — ${pairingInfo?.device_name ?? ""}`}
        onClose={closePairingModal}
        footer={
          <>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={generatingPairCode || !pairingInfo}
              onClick={() =>
                pairingInfo ? void handleOpenPairingCode(pairingInfo.device_id, pairingInfo.device_name) : undefined
              }
            >
              <RefreshCw size={13} /> Tạo mã mới
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={closePairingModal}>
              Xong
            </button>
          </>
        }
      >
        {pairingInfo ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 12, textAlign: "center" }}>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Mở app <strong>PIPO KidTV</strong> trên thiết bị, nhập địa chỉ server và mã 6 số bên dưới — hoặc quét mã QR:
            </div>
            <div
              style={{
                background: "var(--background)",
                border: "1px solid var(--border)",
                borderRadius: 16,
                padding: 10,
                display: "flex",
                flexDirection: "column",
                gap: 8,
              }}
            >
              <div
                className={`segmented ${draft.tv_apk_available ? "segmented-2" : ""}`}
                role="tablist"
                aria-label="Chọn loại mã QR"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={pairQrTab === "kid"}
                  className={`seg-btn ${pairQrTab === "kid" ? "active-pink" : ""}`}
                  onClick={() => setPairQrTab("kid")}
                >
                  Quét mở /kid
                </button>
                {draft.tv_apk_available ? (
                  <button
                    type="button"
                    role="tab"
                    aria-selected={pairQrTab === "apk"}
                    className={`seg-btn ${pairQrTab === "apk" ? "active-pink" : ""}`}
                    onClick={() => {
                      setPairQrTab("apk");
                      void ensurePairApkUrl();
                    }}
                  >
                    Quét tải APK (15p)
                  </button>
                ) : null}
              </div>
              {pairQrTab === "kid" ? (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <QrCodeSvg
                    value={`${typeof window !== "undefined" ? window.location.origin : pairingInfo.server_url}/kid?code=${pairingInfo.code}`}
                    size={168}
                    label="Mã QR mở trang học /kid"
                  />
                  <div style={{ fontSize: "0.71rem", color: "var(--text-muted)" }}>
                    Dùng camera iPhone/iPad quét để mở <code>/kid</code> và tự điền mã 6 số
                  </div>
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {loadingPairApk ? (
                    <div
                      style={{
                        height: 168,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontSize: "0.78rem",
                        color: "var(--text-muted)",
                      }}
                    >
                      Đang tạo mã QR tải APK...
                    </div>
                  ) : pairApkUrl ? (
                    <>
                      <QrCodeSvg
                        value={pairApkUrl}
                        size={168}
                        label="Mã QR tải file APK Android"
                      />
                      <div style={{ fontSize: "0.71rem", color: "var(--text-muted)" }}>
                        Quét bằng điện thoại Android để tải file APK (hiệu lực 15 phút)
                      </div>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ alignSelf: "center" }}
                      onClick={() => void ensurePairApkUrl()}
                    >
                      <RefreshCw size={13} /> Tạo lại mã QR tải APK
                    </button>
                  )}
                </div>
              )}
            </div>
            <div
              style={{
                background: "var(--background)",
                border: "2px dashed var(--pipo-pink)",
                borderRadius: 18,
                padding: "14px 12px",
                fontSize: "1.9rem",
                fontWeight: 900,
                letterSpacing: "0.18em",
                color: "var(--pipo-pink)",
              }}
            >
              {pairingInfo.code.slice(0, 3)} {pairingInfo.code.slice(3)}
            </div>
            <div style={{ fontSize: "0.74rem", fontWeight: 700, color: pairingLeftSec > 0 ? "#166534" : "var(--pipo-rose)" }}>
              {pairingLeftSec > 0
                ? `Còn hiệu lực: ${Math.floor(pairingLeftSec / 60)}:${String(pairingLeftSec % 60).padStart(2, "0")} • Chỉ dùng 1 lần`
                : "Mã đã hết hạn — bấm “Tạo mã mới” nhé!"}
            </div>
            <div style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>
              Server URL: <code>{typeof window !== "undefined" ? window.location.origin : pairingInfo.server_url}</code>
              {typeof window !== "undefined" && window.location.origin !== pairingInfo.server_url ? (
                <div style={{ marginTop: 2 }}>
                  LAN: <code>{pairingInfo.server_url}</code>
                </div>
              ) : null}
            </div>
            <div className="grid-2">
              <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleCopyPairingCode()}>
                <Copy size={13} /> Sao chép mã
              </button>
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                onClick={() =>
                  void handleCopyDeviceToken({
                    id: pairingInfo.device_id,
                    name: pairingInfo.device_name,
                  } as ManagedDevice)
                }
              >
                <Copy size={13} /> Token dài
              </button>
            </div>
            <div className="grid-2">
              <button
                type="button"
                className="btn btn-xs btn-ghost"
                onClick={() => void handleCopyKidWebLink(pairingInfo.code)}
              >
                <Smartphone size={12} /> Chép link /kid kèm mã
              </button>
              {draft.tv_apk_available ? (
                <button
                  type="button"
                  className="btn btn-xs btn-ghost"
                  disabled={sharingApk}
                  onClick={() => void handleCopyApkShareLink()}
                >
                  <Link2 size={12} /> Chép link tải APK (15p)
                </button>
              ) : null}
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Change Password Modal */}
      <Modal
        open={pwdOpen}
        title="Đổi mật khẩu Web PWA"
        onClose={() => setPwdOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPwdOpen(false)}>
              Hủy bỏ
            </button>
            <button type="button" className="btn btn-sm btn-pink" onClick={() => void handleChangePwd()}>
              Cập nhật
            </button>
          </>
        }
      >
        <div>
          <label className="field-label">Mật khẩu hiện tại</label>
          <input type="password" className="pipo-input" value={curPwd} onChange={(e) => setCurPwd(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Mật khẩu mới (tối thiểu 6 ký tự)</label>
          <input type="password" className="pipo-input" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} />
        </div>
      </Modal>

      {/* Edit My Profile Modal */}
      <Modal
        open={profileOpen}
        title="Hồ sơ cá nhân"
        onClose={() => setProfileOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setProfileOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={savingProf}
              onClick={() => void handleSaveMyProfile()}
            >
              {savingProf ? "Đang lưu..." : "Lưu hồ sơ"}
            </button>
          </>
        }
      >
        {currentUser?.email ? (
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
            Email Google: <strong>{currentUser.email}</strong>
          </div>
        ) : null}
        <div>
          <label className="field-label">Tên hiển thị</label>
          <input className="pipo-input" value={profName} onChange={(e) => setProfName(e.target.value)} />
        </div>
        <div>
          <label className="field-label">Biểu tượng đại diện</label>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {["👨", "👩", "👴", "👵", "👑", "🧑", "😊"].map((em) => (
              <button
                key={em}
                type="button"
                className={`chip ${profEmoji === em ? "chip-active" : ""}`}
                onClick={() => setProfEmoji(em)}
              >
                {em}
              </button>
            ))}
          </div>
        </div>
      </Modal>
    </>
  );
}
