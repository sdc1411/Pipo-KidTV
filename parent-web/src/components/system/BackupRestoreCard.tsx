import { useRef, useState } from "react";
import { Download, Upload } from "lucide-react";
import { useAlert } from "../../contexts/AlertContext";
import { api } from "../../lib/api";
import { ConfirmModal } from "../Modal";

interface BackupRestoreCardProps {
  onRefresh: () => void;
}

export function BackupRestoreCard({ onRefresh }: BackupRestoreCardProps) {
  const { showAlert } = useAlert();
  const [restoreFile, setRestoreFile] = useState<File | null>(null);
  const [restoringBackup, setRestoringBackup] = useState(false);
  const restoreInputRef = useRef<HTMLInputElement | null>(null);

  const handleConfirmRestore = async () => {
    if (!restoreFile) return;
    setRestoringBackup(true);
    try {
      const res = await api.restoreBackup(restoreFile);
      setRestoreFile(null);
      showAlert(
        `Khôi phục dữ liệu thành công (đã phục hồi ${res.restored_media} ảnh)!`,
        { type: "success" },
      );
      onRefresh();
    } catch (err) {
      showAlert(err instanceof Error ? err.message : "Khôi phục dữ liệu thất bại", {
        type: "error",
      });
    } finally {
      setRestoringBackup(false);
      if (restoreInputRef.current) restoreInputRef.current.value = "";
    }
  };

  return (
    <>
      <div className="pipo-card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 className="card-title" style={{ marginBottom: 0 }}>
          <span className="card-title-inline">
            <Download size={15} color="var(--pipo-blue)" />
            Sao lưu &amp; Khôi phục dữ liệu
          </span>
        </h2>
        <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
          Gói sao lưu <code>.zip</code> gồm toàn bộ cơ sở dữ liệu (hồ sơ, câu hỏi, cửa hàng quà, sao, thiết bị) và ảnh câu hỏi/avatar.
        </div>
        <input
          ref={restoreInputRef}
          type="file"
          accept=".zip,.db,application/zip"
          aria-label="Chọn file sao lưu để khôi phục"
          style={{ display: "none" }}
          onChange={(e) => {
            const f = e.target.files?.[0] ?? null;
            if (f) setRestoreFile(f);
          }}
        />
        <div className="grid-2">
          <a
            href="/api/system/backup"
            download
            className="btn btn-sm btn-pink"
            style={{ textDecoration: "none", justifyContent: "center" }}
          >
            <Download size={14} /> Tải bản sao lưu (.zip)
          </a>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            disabled={restoringBackup}
            onClick={() => restoreInputRef.current?.click()}
          >
            <Upload size={14} /> {restoringBackup ? "Đang khôi phục..." : "Khôi phục dữ liệu"}
          </button>
        </div>
      </div>

      <ConfirmModal
        open={Boolean(restoreFile)}
        title="Khôi phục từ bản sao lưu?"
        message={`Bạn chắc chắn muốn ghi đè dữ liệu hiện tại bằng file "${restoreFile?.name ?? ""}"? Hệ thống sẽ tự tạo bản dự phòng .pre-restore.bak trước khi ghi đè.`}
        confirmLabel={restoringBackup ? "Đang khôi phục..." : "Xác nhận khôi phục"}
        onConfirm={() => void handleConfirmRestore()}
        onCancel={() => {
          setRestoreFile(null);
          if (restoreInputRef.current) restoreInputRef.current.value = "";
        }}
      />
    </>
  );
}
