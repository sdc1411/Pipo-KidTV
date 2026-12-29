import { useMemo } from "react";
import QRCode from "qrcode";

interface QrCodeSvgProps {
  value: string;
  size?: number;
  label: string;
}

/**
 * Pure SVG QR renderer (zero external APIs, works offline and in jsdom/Vitest).
 */
export function QrCodeSvg({ value, size = 168, label }: QrCodeSvgProps) {
  const { viewBoxSize, pathData } = useMemo(() => {
    const qr = QRCode.create(value, { errorCorrectionLevel: "M" });
    const count = qr.modules.size;
    const margin = 4;
    const total = count + margin * 2;
    const parts: string[] = [];
    for (let r = 0; r < count; r += 1) {
      for (let c = 0; c < count; c += 1) {
        if (qr.modules.get(r, c)) {
          parts.push(`M${c + margin},${r + margin}h1v1h-1z`);
        }
      }
    }
    return { viewBoxSize: total, pathData: parts.join("") };
  }, [value]);

  return (
    <svg
      role="img"
      aria-label={label}
      data-qr-value={value}
      width={size}
      height={size}
      viewBox={`0 0 ${viewBoxSize} ${viewBoxSize}`}
      shapeRendering="crispEdges"
      style={{
        display: "block",
        margin: "0 auto",
        borderRadius: 12,
        background: "#FFFFFF",
        border: "1px solid var(--border)",
        maxWidth: "100%",
        height: "auto",
      }}
    >
      <rect width={viewBoxSize} height={viewBoxSize} fill="#FFFFFF" />
      <path d={pathData} fill="#18181B" />
    </svg>
  );
}
