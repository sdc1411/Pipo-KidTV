import React, { useState } from "react";
import { Lock } from "lucide-react";
import { api } from "../lib/api";
import { useAlert } from "../contexts/AlertContext";

interface LoginScreenProps {
  onLoggedIn: () => void;
}

export function LoginScreen({ onLoggedIn }: LoginScreenProps) {
  const { showAlert } = useAlert();
  const [password, setPassword] = useState("");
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
            marginBottom: 14,
          }}
        >
          <span className="pink-dot" />
          <span style={{ fontSize: "1.45rem", fontWeight: 900, letterSpacing: "-0.02em" }}>
            PIPO <span style={{ color: "var(--pipo-pink)" }}>KidTV</span>
          </span>
        </div>
        <p style={{ margin: "0 0 22px", fontSize: "0.86rem", color: "var(--text-muted)", lineHeight: 1.5 }}>
          Cổng quản trị dành cho Bố Mẹ. Bảo vệ an toàn khi truy cập trong LAN lẫn từ xa qua Tunnel.
        </p>

        <div style={{ textAlign: "left", marginBottom: 16 }}>
          <label className="field-label" htmlFor="login-password">
            Mật khẩu quản trị
          </label>
          <input
            id="login-password"
            type="password"
            className="pipo-input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Nhập mật khẩu..."
            autoComplete="current-password"
          />
          <p className="onboard-hint">Mặc định lần đầu: pipokidtv123 (nên đổi ngay ở tab Hệ thống).</p>
        </div>

        <button
          type="submit"
          className="btn btn-pink"
          disabled={submitting}
          style={{ width: "100%", padding: "14px 20px" }}
        >
          <Lock size={16} />
          {submitting ? "Đang xác thực..." : "Đăng nhập"}
        </button>
      </form>
    </div>
  );
}
