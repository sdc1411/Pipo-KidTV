import React, { useEffect, useState } from "react";
import { Eye, EyeOff, Lock, Ticket } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import { useAuth } from "../contexts/AuthContext";
import { ActivateScreen } from "./ActivateScreen";

interface LoginScreenProps {
  onLoggedIn: () => void;
}

const AUTH_ERROR_MESSAGES: Record<string, string> = {
  email_not_registered:
    "Email Google này chưa được đăng ký trong hệ thống. Vui lòng dùng mã kích hoạt hoặc nhờ chủ gia đình thêm email của bạn.",
  account_disabled: "Tài khoản này đang bị tạm khóa. Vui lòng liên hệ chủ gia đình.",
  google_cancelled: "Bạn đã hủy đăng nhập Google.",
  invalid_state: "Phiên xác thực Google đã hết hạn. Vui lòng thử lại.",
  google_not_configured: "Đăng nhập Google chưa được cấu hình trên máy chủ.",
  google_exchange_failed: "Không thể xác thực với Google lúc này. Vui lòng thử lại sau.",
  email_already_used: "Email Google này đã được sử dụng cho một tài khoản khác.",
};

function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96z"
      />
    </svg>
  );
}

export function LoginScreen({ onLoggedIn }: LoginScreenProps) {
  const { showAlert } = useAlert();
  const { authMethods } = useAuth();
  const params =
    typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
  const initialInvite = (params?.get("invite") ?? "").trim();
  const initialAuthError = (params?.get("auth_error") ?? "").trim();
  const initialGoogleVerified = params?.get("google_verified") === "1";

  const [mode, setMode] = useState<"login" | "activate">(
    initialInvite || initialGoogleVerified ? "activate" : "login",
  );
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [authErrorBanner, setAuthErrorBanner] = useState(
    initialAuthError ? AUTH_ERROR_MESSAGES[initialAuthError] ?? "Đăng nhập không thành công." : "",
  );

  useEffect(() => {
    if (!initialAuthError || typeof window === "undefined") return;
    const msg = AUTH_ERROR_MESSAGES[initialAuthError] ?? "Đăng nhập không thành công.";
    showAlert(msg, { type: "error", durationMs: 6000 });
    const url = new URL(window.location.href);
    url.searchParams.delete("auth_error");
    window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (mode === "activate") {
    return (
      <ActivateScreen
        initialCode={initialInvite}
        onBackToLogin={() => setMode("login")}
        onActivated={onLoggedIn}
      />
    );
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim()) {
      showAlert("Vui lòng nhập tên đăng nhập hoặc email.", { type: "warning" });
      return;
    }
    if (!password.trim()) {
      showAlert("Vui lòng nhập mật khẩu quản trị.", { type: "warning" });
      return;
    }
    setSubmitting(true);
    try {
      await api.login(username.trim(), password);
      showAlert("Đăng nhập thành công!", { type: "success" });
      onLoggedIn();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Đăng nhập thất bại", { type: "error" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={handleSubmit}>
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            marginBottom: 12,
          }}
        >
          <span className="pink-dot" />
          <span
            style={{
              fontSize: "1.42rem",
              fontWeight: 900,
              letterSpacing: "-0.02em",
              color: "var(--text-strong)",
            }}
          >
            PIPO <span style={{ color: "var(--pipo-pink)" }}>KidTV</span>
          </span>
        </div>
        <p style={{ margin: "0 0 20px", fontSize: "0.82rem", color: "var(--text-muted)", lineHeight: 1.45 }}>
          Quản lý thời gian xem TV &amp; học tập thông minh cho bé.
        </p>

        {authErrorBanner ? (
          <div
            className="status-banner danger"
            style={{ marginBottom: 14, textAlign: "left", fontSize: "0.78rem" }}
          >
            {authErrorBanner}
            <button
              type="button"
              onClick={() => setAuthErrorBanner("")}
              style={{
                marginLeft: "auto",
                border: "none",
                background: "transparent",
                color: "inherit",
                fontWeight: 800,
                cursor: "pointer",
              }}
              aria-label="Đóng thông báo lỗi"
            >
              ×
            </button>
          </div>
        ) : null}

        {authMethods.google_enabled ? (
          <a
            href="/api/auth/google/start?intent=login"
            className="btn"
            style={{
              width: "100%",
              padding: "13px 20px",
              background: "#fff",
              color: "var(--text-strong)",
              border: "1.5px solid var(--border)",
              boxShadow: "0 2px 10px rgba(15, 23, 42, 0.06)",
              textDecoration: "none",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 10,
              fontWeight: 800,
              marginBottom: authMethods.password_enabled ? 14 : 0,
            }}
          >
            <GoogleIcon />
            Tiếp tục với Google
          </a>
        ) : null}

        {authMethods.google_enabled && authMethods.password_enabled ? (
          <div
            style={{
              fontSize: "0.72rem",
              fontWeight: 700,
              color: "var(--text-muted)",
              marginBottom: 12,
              textTransform: "uppercase",
              letterSpacing: "0.06em",
            }}
          >
            hoặc đăng nhập mật khẩu
          </div>
        ) : null}

        {authMethods.password_enabled ? (
          <>
            <div style={{ textAlign: "left", marginBottom: 12 }}>
              <label className="field-label" htmlFor="login-username">
                Tên đăng nhập hoặc email
              </label>
              <input
                id="login-username"
                type="text"
                className="pipo-input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Nhập tên đăng nhập hoặc email..."
                autoComplete="username"
              />
            </div>

            <div style={{ textAlign: "left", marginBottom: 18 }}>
              <label className="field-label" htmlFor="login-password">
                Mật khẩu quản trị
              </label>
              <div className="pw-wrap">
                <input
                  id="login-password"
                  type={showPw ? "text" : "password"}
                  className="pipo-input"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Nhập mật khẩu..."
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  className="pw-eye"
                  aria-label={showPw ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                  onClick={() => setShowPw((v) => !v)}
                >
                  {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-pink"
              disabled={submitting}
              style={{ width: "100%", padding: "13px 20px" }}
            >
              <Lock size={15} />
              {submitting ? "Đang xác thực..." : "Đăng nhập"}
            </button>
          </>
        ) : (
          <p style={{ margin: "12px 0 0", fontSize: "0.75rem", color: "var(--text-muted)" }}>
            Chỉ email đã được đăng ký mới truy cập được. An toàn hơn, không cần nhớ mật khẩu.
          </p>
        )}

        <div
          style={{
            marginTop: 14,
            paddingTop: 14,
            borderTop: "1px solid var(--divider)",
          }}
        >
          <button
            type="button"
            className="btn btn-sm btn-soft-pink"
            style={{ width: "100%" }}
            onClick={() => setMode("activate")}
          >
            <Ticket size={14} />
            Có mã kích hoạt? Tạo tài khoản gia đình mới
          </button>
        </div>
      </form>
    </div>
  );
}
