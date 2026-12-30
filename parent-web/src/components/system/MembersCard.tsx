import { useState } from "react";
import { Copy, KeyRound, Lock, Plus, Trash2, Unlock, Users } from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import type { FamilyMember, UserRole } from "../../types";
import { ConfirmModal, Modal } from "../Modal";

interface MembersCardProps {
  members: FamilyMember[];
  currentUserId: string;
  canManage: boolean;
  passwordLoginEnabled?: boolean;
  onRefresh: () => void;
}

const ROLE_META: Record<UserRole, { label: string; cls: string }> = {
  super_admin: { label: "Super Admin", cls: "badge-pink" },
  owner: { label: "Chủ gia đình", cls: "badge-pink" },
  member: { label: "Thành viên", cls: "badge-blue" },
};

const EMOJI_OPTIONS = ["👨", "👩", "👴", "👵", "🧑", "👧", "👦"];

export function MembersCard({
  members,
  currentUserId,
  canManage,
  passwordLoginEnabled = true,
  onRefresh,
}: MembersCardProps) {
  const { showAlert } = useAlert();
  const [addOpen, setAddOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [avatarEmoji, setAvatarEmoji] = useState("👩");
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);

  const [credModal, setCredModal] = useState<{ title: string; username: string; password: string } | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<FamilyMember | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const handleAdd = async () => {
    if (!displayName.trim() || (!email.trim() && !username.trim())) {
      showAlert(
        passwordLoginEnabled
          ? "Vui lòng nhập tên hiển thị và email Google hoặc tên đăng nhập."
          : "Vui lòng nhập tên hiển thị và email Google.",
        { type: "warning" },
      );
      return;
    }
    if (passwordLoginEnabled && password.trim() && password.trim().length < 6) {
      showAlert("Mật khẩu phải từ 6 ký tự trở lên (hoặc để trống để hệ thống tự sinh).", {
        type: "warning",
      });
      return;
    }
    setSaving(true);
    try {
      const created = await api.createFamilyMember({
        ...(email.trim() ? { email: email.trim().toLowerCase() } : {}),
        ...(username.trim() ? { username: username.trim().toLowerCase() } : {}),
        display_name: displayName.trim(),
        avatar_emoji: avatarEmoji,
        ...(passwordLoginEnabled && password.trim() ? { password: password.trim() } : {}),
      });
      setAddOpen(false);
      setEmail("");
      setUsername("");
      setDisplayName("");
      setPassword("");
      if (passwordLoginEnabled) {
        setCredModal({
          title: `Đã tạo tài khoản ${created.display_name}`,
          username: created.username,
          password: created.temp_password,
        });
      } else {
        showAlert(
          `Đã thêm ${created.display_name} (${created.email || created.username}). Thành viên có thể bấm "Tiếp tục với Google" để đăng nhập ngay!`,
          { type: "success", durationMs: 5000 },
        );
      }
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không thêm được thành viên", {
        type: "error",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleResetPassword = async (m: FamilyMember) => {
    setBusyId(m.id);
    try {
      const res = await api.resetMemberPassword(m.id);
      setCredModal({
        title: `Đã đặt lại mật khẩu cho ${m.display_name}`,
        username: res.username,
        password: res.temp_password,
      });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không đặt lại được mật khẩu", {
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleActive = async (m: FamilyMember) => {
    setBusyId(m.id);
    try {
      await api.updateFamilyMember(m.id, { active: !m.active });
      showAlert(
        m.active
          ? `Đã khóa tài khoản ${m.display_name}.`
          : `Đã mở lại tài khoản ${m.display_name}.`,
        { type: "success" },
      );
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không cập nhật được trạng thái", {
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setBusyId(deleteTarget.id);
    try {
      await api.deleteFamilyMember(deleteTarget.id);
      setDeleteTarget(null);
      showAlert(`Đã xóa thành viên ${deleteTarget.display_name}.`, { type: "info" });
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Không xóa được thành viên", {
        type: "error",
      });
    } finally {
      setBusyId(null);
    }
  };

  const copyText = async (val: string, label: string) => {
    try {
      await navigator.clipboard?.writeText(val);
      showAlert(`Đã sao chép ${label}!`, { type: "success" });
    } catch {
      showAlert(`${label}: ${val}`, { type: "info" });
    }
  };

  return (
    <>
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div className="card-title" style={{ marginBottom: 0 }}>
          <span className="card-title-inline">
            <Users size={15} color="var(--text-muted)" />
            Thành viên quản lý gia đình ({members.length})
          </span>
          {canManage ? (
            <button type="button" className="btn btn-xs btn-pink" onClick={() => setAddOpen(true)}>
              <Plus size={13} /> Thêm thành viên
            </button>
          ) : null}
        </div>

        <div className="group-rows">
          {members.map((m) => {
            const roleMeta = ROLE_META[m.role] ?? ROLE_META.member;
            const isSelf = m.id === currentUserId;
            const isMemberRole = m.role === "member";
            return (
              <div
                key={m.id}
                className="row-item"
                style={{
                  flexWrap: "wrap",
                  gap: 8,
                  opacity: m.active ? 1 : 0.62,
                }}
              >
                <div className="row-left" style={{ minWidth: 0, flex: 1 }}>
                  <span
                    style={{
                      width: 34,
                      height: 34,
                      borderRadius: 999,
                      background: "var(--background)",
                      border: "1px solid var(--border)",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontSize: "1.1rem",
                      flexShrink: 0,
                    }}
                  >
                    {m.avatar_emoji || "👤"}
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <span className="row-label">{m.display_name}</span>
                      <span className={`badge ${roleMeta.cls}`}>{roleMeta.label}</span>
                      {!m.active ? <span className="badge badge-muted">Đang khóa</span> : null}
                    </div>
                    <div className="row-sub">
                      {m.email || `@${m.username}`}{isSelf ? " · Bạn" : ""}
                    </div>
                  </div>
                </div>

                {canManage && isMemberRole ? (
                  <div style={{ display: "flex", gap: 5, alignItems: "center", flexWrap: "wrap" }}>
                    {passwordLoginEnabled ? (
                      <button
                        type="button"
                        className="btn btn-xs btn-ghost"
                        disabled={busyId === m.id}
                        onClick={() => void handleResetPassword(m)}
                      >
                        <KeyRound size={12} /> Reset MK
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="btn btn-xs btn-ghost"
                      disabled={busyId === m.id}
                      onClick={() => void handleToggleActive(m)}
                    >
                      {m.active ? <Lock size={12} /> : <Unlock size={12} />}
                      {m.active ? "Khóa" : "Mở lại"}
                    </button>
                    <button
                      type="button"
                      className="btn-icon danger"
                      aria-label={`Xóa thành viên ${m.display_name}`}
                      disabled={busyId === m.id}
                      onClick={() => setDeleteTarget(m)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>

        <p className="onboard-hint" style={{ margin: 0 }}>
          Mỗi tài khoản đăng nhập riêng. Khi duyệt giờ, trao quà, tặng sao hay nhắn TV, tên người thực hiện sẽ tự lưu vào nhật ký hoạt động.
        </p>
      </div>

      {/* Add Member Modal */}
      <Modal
        open={addOpen}
        title="Thêm thành viên quản lý gia đình"
        onClose={() => setAddOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAddOpen(false)}>
              Hủy bỏ
            </button>
            <button
              type="button"
              className="btn btn-sm btn-pink"
              disabled={saving}
              onClick={() => void handleAdd()}
            >
              {saving ? "Đang tạo..." : "Tạo tài khoản"}
            </button>
          </>
        }
      >
        <div>
          <label className="field-label" htmlFor="mem-display-name">
            Tên hiển thị
          </label>
          <input
            id="mem-display-name"
            className="pipo-input pipo-input-sm"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="VD: Mẹ Lan, Bà Ngoại..."
          />
        </div>
        <div>
          <label className="field-label" htmlFor="mem-email">
            Email Google {passwordLoginEnabled ? "(khuyên dùng)" : "(bắt buộc)"}
          </label>
          <input
            id="mem-email"
            type="email"
            className="pipo-input pipo-input-sm"
            value={email}
            onChange={(e) => setEmail(e.target.value.replace(/\s/g, ""))}
            placeholder="VD: me.lan@gmail.com"
          />
        </div>
        {passwordLoginEnabled ? (
          <div>
            <label className="field-label" htmlFor="mem-username">
              Tên đăng nhập (không dấu, 3–32 ký tự)
            </label>
            <input
              id="mem-username"
              className="pipo-input pipo-input-sm"
              value={username}
              onChange={(e) => setUsername(e.target.value.replace(/\s/g, ""))}
              placeholder="VD: me.lan (tự tạo từ email nếu để trống)"
            />
          </div>
        ) : null}
        <div>
          <label className="field-label">Biểu tượng đại diện</label>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {EMOJI_OPTIONS.map((em) => (
              <button
                key={em}
                type="button"
                className={`chip ${avatarEmoji === em ? "chip-active" : ""}`}
                onClick={() => setAvatarEmoji(em)}
              >
                {em}
              </button>
            ))}
          </div>
        </div>
        {passwordLoginEnabled ? (
          <div>
            <label className="field-label" htmlFor="mem-password">
              Mật khẩu khởi tạo (để trống để tự sinh ngẫu nhiên)
            </label>
            <input
              id="mem-password"
              type="text"
              className="pipo-input pipo-input-sm"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Tự sinh dạng Pipo@1234 nếu bỏ trống"
            />
          </div>
        ) : null}
      </Modal>

      {/* Temp Password Result Modal */}
      <Modal
        open={Boolean(credModal)}
        title={credModal?.title ?? "Thông tin đăng nhập"}
        onClose={() => setCredModal(null)}
        footer={
          <button type="button" className="btn btn-sm btn-pink" onClick={() => setCredModal(null)}>
            Đã lưu lại
          </button>
        }
      >
        {credModal ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Gửi thông tin bên dưới cho thành viên để đăng nhập và đổi mật khẩu riêng:
            </div>
            <div className="temp-pw-box">
              <div>
                <div style={{ fontSize: "0.68rem", fontWeight: 700, color: "var(--text-muted)" }}>
                  Tên đăng nhập
                </div>
                <div style={{ fontSize: "0.95rem", fontWeight: 900, color: "var(--text-strong)" }}>
                  {credModal.username}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-xs btn-ghost"
                onClick={() => void copyText(credModal.username, "tên đăng nhập")}
              >
                <Copy size={12} /> Chép
              </button>
            </div>
            <div className="temp-pw-box">
              <div>
                <div style={{ fontSize: "0.68rem", fontWeight: 700, color: "var(--text-muted)" }}>
                  Mật khẩu tạm
                </div>
                <div style={{ fontSize: "1.05rem", fontWeight: 900, color: "var(--pipo-pink)" }}>
                  {credModal.password}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-xs btn-pink"
                onClick={() => void copyText(credModal.password, "mật khẩu tạm")}
              >
                <Copy size={12} /> Chép MK
              </button>
            </div>
          </div>
        ) : null}
      </Modal>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Xóa thành viên?"
        message={`Xóa tài khoản "${deleteTarget?.display_name ?? ""}" (@${deleteTarget?.username ?? ""}) khỏi gia đình? Các nhật ký cũ vẫn được giữ nguyên.`}
        confirmLabel="Xóa tài khoản"
        onConfirm={() => void handleDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </>
  );
}
