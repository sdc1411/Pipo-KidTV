import React, { useState } from "react";
import { Eye, EyeOff, Lock } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";

interface LoginScreenProps {
  onLoggedIn: () => void;
}

export function LoginScreen({ onLoggedIn }: LoginScreenProps) {
  const { showAlert } = useAlert();
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password.trim()) {
      showAlert("Vui lòng nhập mật khẩu quản trị.", { type: "warning" });
      return;
    }
    setSubmitting(true);
    try {
      await api.login(password);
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
          <span style={{ fontSize: "1.42rem", fontWeight: 900, letterSpacing: "-0.02em", color: "var(--text-strong)" }}>
            PIPO <span style={{ color: "var(--pipo-pink)" }}>KidTV</span>
          </span>
        </div>
        <p style={{ margin: "0 0 22px", fontSize: "0.82rem", color: "var(--text-muted)", lineHeight: 1.45 }}>
          Quản lý thời gian xem &amp; bài tập trên FPT Play 650.
        </p>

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
      </form>
    </div>
  );
}
