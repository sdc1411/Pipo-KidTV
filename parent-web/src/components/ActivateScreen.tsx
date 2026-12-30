import React, { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, Eye, EyeOff, Ticket } from "lucide-react";
import { useAlert } from "../contexts/AlertContext";
import { useAuth } from "../contexts/AuthContext";
import { api } from "../lib/api";
import type { ActivationCheckResponse } from "../types";

interface ActivateScreenProps {
  initialCode?: string;
  onBackToLogin: () => void;
  onActivated: () => void;
}

const AVATAR_CHOICES = ["👨", "👩", "👴", "👵", "🧑", "😊"];

function formatLimit(n: number): string {
  return n >= 99 ? "Không giới hạn" : String(n);
}

export function ActivateScreen({ initialCode = "", onBackToLogin, onActivated }: ActivateScreenProps) {
  const { showAlert } = useAlert();
  const { authMethods } = useAuth();
  const [step, setStep] = useState<1 | 2>(1);
  const [code, setCode] = useState(initialCode.trim().toUpperCase());
  const [checking, setChecking] = useState(false);
  const [checkedInfo, setCheckedInfo] = useState<ActivationCheckResponse | null>(null);
  const [checkError, setCheckError] = useState("");
  const [googleVerifiedEmail, setGoogleVerifiedEmail] = useState("");

  const [familyName, setFamilyName] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [avatarEmoji, setAvatarEmoji] = useState("👨");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [parentPin, setParentPin] = useState("1234");
  const [submitting, setSubmitting] = useState(false);

  const runCheckCode = async (rawCode: string) => {
    const clean = rawCode.trim().toUpperCase();
    if (clean.length < 4) {
      setCheckError("Vui lòng nhập mã kích hoạt hợp lệ.");
      return;
    }
    setChecking(true);
    setCheckError("");
    setCheckedInfo(null);
    try {
      const info = await api.checkActivationCode(clean);
      setCheckedInfo(info);
      setCode(info.code);
    } catch (err) {
      setCheckError(err instanceof Error ? err.message : "Mã kích hoạt không hợp lệ.");
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    if (initialCode.trim()) {
      void runCheckCode(initialCode);
    }
    void api
      .googleActivateSession()
      .then((res) => {
        if (res.verified && res.email) {
          setGoogleVerifiedEmail(res.email);
          if (res.name) setDisplayName((prev) => prev || res.name || "");
          if (res.code) setCode((prev) => prev || res.code || "");
          setStep(2);
        }
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialCode]);

  const handleComplete = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!checkedInfo) return;
    if (!familyName.trim() || !displayName.trim()) {
      showAlert("Vui lòng điền đầy đủ tên gia đình và tên hiển thị.", { type: "warning" });
      return;
    }
    const useGoogleFlow = Boolean(googleVerifiedEmail);
    if (!useGoogleFlow && authMethods.google_enabled && !authMethods.password_enabled) {
      showAlert("Vui lòng xác thực bằng tài khoản Google trước khi hoàn tất.", { type: "warning" });
      return;
    }
    if (!useGoogleFlow) {
      if (!username.trim()) {
        showAlert("Vui lòng nhập tên đăng nhập.", { type: "warning" });
        return;
      }
      if (password.length < 6) {
        showAlert("Mật khẩu cần tối thiểu 6 ký tự.", { type: "warning" });
        return;
      }
    }
    if (!/^\d{4,6}$/.test(parentPin.trim())) {
      showAlert("Mã PIN Bố Mẹ trên TV phải gồm 4–6 chữ số.", { type: "warning" });
      return;
    }
    setSubmitting(true);
    try {
      await api.completeActivation({
        code: checkedInfo.code,
        family_name: familyName.trim(),
        display_name: displayName.trim(),
        ...(useGoogleFlow
          ? { email: googleVerifiedEmail }
          : { username: username.trim().toLowerCase(), password }),
        parent_pin: parentPin.trim(),
        avatar_emoji: avatarEmoji,
      });
      if (window.location.search.includes("invite=") || window.location.search.includes("google_verified=")) {
        window.history.replaceState({}, "", window.location.pathname);
      }
      showAlert(`Chào mừng ${familyName.trim()} gia nhập PIPO KidTV!`, { type: "success" });
      onActivated();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Kích hoạt thất bại", { type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-wrap">
      <div className="login-card" style={{ maxWidth: 440, textAlign: "left" }}>
        <div style={{ textAlign: "center", marginBottom: 14 }}>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
            <span className="pink-dot" />
            <span style={{ fontSize: "1.35rem", fontWeight: 900, letterSpacing: "-0.02em", color: "var(--text-strong)" }}>
              PIPO <span style={{ color: "var(--pipo-pink)" }}>KidTV</span>
            </span>
          </div>
          <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--text-muted)" }}>
            Kích hoạt không gian quản lý riêng cho gia đình bạn
          </p>
        </div>

        {/* Stepper */}
        <div className="activate-steps">
          <div className={`activate-step ${step === 1 ? "active" : "done"}`}>
            <span>1</span> Kiểm tra mã
          </div>
          <div className={`activate-step ${step === 2 ? "active" : ""}`}>
            <span>2</span> Thiết lập gia đình
          </div>
        </div>

        {step === 1 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div>
              <label className="field-label" htmlFor="activate-code-input">
                Mã kích hoạt
              </label>
              <div style={{ display: "flex", gap: 8 }}>
                <input
                  id="activate-code-input"
                  className="pipo-input"
                  style={{ flex: 1, textTransform: "uppercase", letterSpacing: "0.06em", fontWeight: 800 }}
                  value={code}
                  onChange={(e) => {
                    setCode(e.target.value.toUpperCase());
                    setCheckedInfo(null);
                    setCheckError("");
                  }}
                  placeholder="PIPO-XXXX-XXXX"
                />
                <button
                  type="button"
                  className="btn btn-sm btn-pink"
                  disabled={checking}
                  onClick={() => void runCheckCode(code)}
                >
                  <Ticket size={14} />
                  {checking ? "Đang kiểm..." : "Kiểm tra"}
                </button>
              </div>
              {checkError ? (
                <div className="status-banner danger" style={{ marginTop: 10, padding: "9px 12px" }}>
                  {checkError}
                </div>
              ) : null}
            </div>

            {checkedInfo ? (
              <div className="status-banner success" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 900 }}>
                  <CheckCircle2 size={16} /> Mã hợp lệ — Gói hạn mức được cấp
                </div>
                <div className="quota-grid">
                  <div className="mini-stat">
                    <span className="mini-stat-label">Hồ sơ bé</span>
                    <strong>{formatLimit(checkedInfo.limits.max_children)}</strong>
                  </div>
                  <div className="mini-stat">
                    <span className="mini-stat-label">Thiết bị</span>
                    <strong>{formatLimit(checkedInfo.limits.max_devices)}</strong>
                  </div>
                  <div className="mini-stat">
                    <span className="mini-stat-label">AI / tháng</span>
                    <strong>{checkedInfo.limits.ai_monthly_quota >= 999 ? "∞" : `${checkedInfo.limits.ai_monthly_quota} lượt`}</strong>
                  </div>
                </div>
                <div style={{ fontSize: "0.73rem", fontWeight: 600 }}>
                  Thời hạn:{" "}
                  <strong>
                    {checkedInfo.duration_days
                      ? `${checkedInfo.duration_days} ngày (dự kiến đến ${checkedInfo.estimated_expires_at})`
                      : "Vĩnh viễn"}
                  </strong>
                  {checkedInfo.note ? ` · ${checkedInfo.note}` : ""}
                </div>
              </div>
            ) : null}

            <div className="row-between" style={{ marginTop: 4 }}>
              <button type="button" className="btn btn-sm btn-ghost" onClick={onBackToLogin}>
                <ArrowLeft size={14} /> Quay lại
              </button>
              <button
                type="button"
                className="btn btn-sm btn-green"
                disabled={!checkedInfo}
                onClick={() => setStep(2)}
              >
                Tiếp tục bước 2 <ArrowRight size={14} />
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleComplete} style={{ display: "flex", flexDirection: "column", gap: 11 }}>
            <div>
              <label className="field-label" htmlFor="act-family-name">
                Tên gia đình
              </label>
              <input
                id="act-family-name"
                className="pipo-input pipo-input-sm"
                value={familyName}
                onChange={(e) => setFamilyName(e.target.value)}
                placeholder="VD: Nhà anh Minh"
                required
              />
            </div>

            <div className="grid-2">
              <div className="grid-item">
                <label className="field-label" htmlFor="act-display-name">
                  Tên hiển thị chủ nhà
                </label>
                <input
                  id="act-display-name"
                  className="pipo-input pipo-input-sm"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="VD: Bố Minh"
                  required
                />
              </div>
              <div className="grid-item">
                <label className="field-label">Biểu tượng</label>
                <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                  {AVATAR_CHOICES.map((em) => (
                    <button
                      key={em}
                      type="button"
                      className={`chip ${avatarEmoji === em ? "chip-active" : ""}`}
                      style={{ padding: "5px 8px" }}
                      onClick={() => setAvatarEmoji(em)}
                    >
                      {em}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {googleVerifiedEmail ? (
              <div className="status-banner success" style={{ fontSize: "0.78rem", gap: 6 }}>
                <CheckCircle2 size={15} />
                <span>
                  Đã xác thực Google: <strong>{googleVerifiedEmail}</strong>
                </span>
              </div>
            ) : authMethods.google_enabled ? (
              <a
                href={`/api/auth/google/start?intent=activate&code=${encodeURIComponent(checkedInfo?.code || code.trim())}`}
                className="btn btn-sm"
                style={{
                  width: "100%",
                  background: "#fff",
                  color: "var(--text-strong)",
                  border: "1.5px solid var(--border)",
                  textDecoration: "none",
                  justifyContent: "center",
                }}
              >
                Xác thực bằng tài khoản Google
              </a>
            ) : null}

            {!googleVerifiedEmail && authMethods.password_enabled ? (
              <>
                <div>
                  <label className="field-label" htmlFor="act-username">
                    Tên đăng nhập (3–32 ký tự, không dấu)
                  </label>
                  <input
                    id="act-username"
                    className="pipo-input pipo-input-sm"
                    value={username}
                    onChange={(e) => setUsername(e.target.value.replace(/\s/g, ""))}
                    placeholder="VD: bo.minh"
                    autoComplete="username"
                    required
                  />
                </div>

                <div>
                  <label className="field-label" htmlFor="act-password">
                    Mật khẩu (tối thiểu 6 ký tự)
                  </label>
                  <div className="pw-wrap">
                    <input
                      id="act-password"
                      type={showPw ? "text" : "password"}
                      className="pipo-input pipo-input-sm"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••"
                      autoComplete="new-password"
                      required
                    />
                    <button
                      type="button"
                      className="pw-eye"
                      aria-label={showPw ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                      onClick={() => setShowPw((v) => !v)}
                    >
                      {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>
              </>
            ) : null}

            <div>
              <label className="field-label" htmlFor="act-pin">
                PIN Bố Mẹ trên TV (4–6 số)
              </label>
              <input
                id="act-pin"
                type="password"
                inputMode="numeric"
                maxLength={6}
                className="pipo-input pipo-input-sm"
                value={parentPin}
                onChange={(e) => setParentPin(e.target.value.replace(/\D/g, ""))}
                placeholder="1234"
                required
              />
            </div>

            <div className="row-between" style={{ marginTop: 6 }}>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setStep(1)}>
                <ArrowLeft size={14} /> Bước 1
              </button>
              <button
                type="submit"
                className="btn btn-sm btn-pink"
                disabled={submitting || !checkedInfo || (!googleVerifiedEmail && !authMethods.password_enabled)}
              >
                {submitting ? "Đang tạo gia đình..." : "Hoàn tất kích hoạt"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
