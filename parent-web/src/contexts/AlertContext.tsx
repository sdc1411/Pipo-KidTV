import React, { createContext, useCallback, useContext, useState } from "react";
import { X } from "lucide-react";

type AlertType = "success" | "error" | "warning" | "info";

interface AlertItem {
  id: number;
  message: string;
  type: AlertType;
}

interface AlertContextValue {
  showAlert: (message: string, opts?: { type?: AlertType; durationMs?: number }) => void;
}

const AlertContext = createContext<AlertContextValue | null>(null);
let nextAlertId = 1;

export function AlertProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<AlertItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const showAlert = useCallback(
    (message: string, opts?: { type?: AlertType; durationMs?: number }) => {
      const id = nextAlertId++;
      const type = opts?.type ?? "info";
      const durationMs = opts?.durationMs ?? 3000;
      setItems((prev) => [...prev.slice(-2), { id, message, type }]);
      window.setTimeout(() => dismiss(id), durationMs);
    },
    [dismiss],
  );

  return (
    <AlertContext.Provider value={{ showAlert }}>
      {children}
      <div className="alert-stack" role="status" aria-live="polite">
        {items.map((item) => (
          <div key={item.id} className={`alert-toast alert-${item.type}`}>
            <span>{item.message}</span>
            <button
              type="button"
              onClick={() => dismiss(item.id)}
              aria-label="Đóng thông báo"
              style={{
                border: "none",
                background: "rgba(255,255,255,0.2)",
                color: "#fff",
                borderRadius: 999,
                width: 24,
                height: 24,
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                cursor: "pointer",
                flexShrink: 0,
              }}
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </AlertContext.Provider>
  );
}

export function useAlert(): AlertContextValue {
  const ctx = useContext(AlertContext);
  if (!ctx) {
    throw new Error("useAlert must be used within AlertProvider");
  }
  return ctx;
}
