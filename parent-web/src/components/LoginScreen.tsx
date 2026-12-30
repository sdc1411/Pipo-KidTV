import React, { useState } from "react";
import { Eye, EyeOff, Lock, Ticket } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";
import { ActivateScreen } from "./ActivateScreen";

interface LoginScreenProps {
  onLoggedIn: () => void;
}

export function LoginScreen({ onLoggedIn }: LoginScreenProps) {
  const { showAlert } = useAlert();
  const initialInvite =
    typeof window !== "undefined"
      ? (new URLSearchParams(window.location.search).get("invite") ?? "").trim()
      : "";
  const [mode, setMode] = useState<"login" | "activate">(initialInvite ? "activate" : "login");
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [submitting, setSubmitting] = useState(false);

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
    if (!password.trim()) {
      showAlert("Vui lòng nhập mật khẩu quản trị.", { type: "warning" });
      return;
    }
    setSubmitting(true);
    try {
      await api.login(username.trim() || "admin", password);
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

        <div style={{ textAlign: "left", marginBottom: 12 }}>
          <label className="field-label" htmlFor="login-username">
            Tên đăng nhập
          </label>
          <input
            id="login-username"
            type="text"
            className="pipo-input"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="VD: admin, bo.minh, me.lan..."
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
