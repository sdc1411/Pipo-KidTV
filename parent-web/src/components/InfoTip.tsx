import { useState } from "react";
import { Info } from "lucide-react";

interface InfoTipProps {
  label: string;
  children: React.ReactNode;
}

export function InfoTipButton({
  open,
  label,
  onToggle,
}: {
  open: boolean;
  label: string;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      className={`info-btn ${open ? "active" : ""}`}
      aria-label={label}
      aria-expanded={open}
      onClick={onToggle}
    >
      <Info size={11} strokeWidth={2.5} />
    </button>
  );
}

export function InfoTip({ label, children }: InfoTipProps) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <InfoTipButton open={open} label={label} onToggle={() => setOpen((v) => !v)} />
      {open ? <div className="tip-box">{children}</div> : null}
    </>
  );
}
