import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";

interface NumberInputProps {
  id?: string;
  value: number;
  onChange: (next: number) => void;
  min?: number;
  max?: number;
  fallback?: number;
  className?: string;
  style?: CSSProperties;
  placeholder?: string;
  disabled?: boolean;
  "aria-label"?: string;
}

/**
 * Mobile-friendly numeric input: allows clearing all digits while focused
 * (never snaps back to 0 mid-typing) and clamps/restores on blur.
 */
export function NumberInput({
  id,
  value,
  onChange,
  min = 0,
  max = Number.MAX_SAFE_INTEGER,
  fallback,
  className = "pipo-input",
  style,
  placeholder,
  disabled = false,
  "aria-label": ariaLabel,
}: NumberInputProps) {
  const [raw, setRaw] = useState(() => String(value));
  const isFocused = useRef(false);

  useEffect(() => {
    if (!isFocused.current) {
      setRaw(String(value));
    }
  }, [value]);

  const handleChange = (nextText: string) => {
    const clean = nextText.replace(/\D/g, "");
    setRaw(clean);
    if (clean !== "") {
      onChange(Number(clean));
    }
  };

  const handleBlur = () => {
    isFocused.current = false;
    const defaultVal = fallback !== undefined ? fallback : min;
    const parsed = raw.trim() === "" ? defaultVal : Number(raw);
    const clamped = Math.min(max, Math.max(min, Number.isNaN(parsed) ? defaultVal : parsed));
    setRaw(String(clamped));
    if (clamped !== value) {
      onChange(clamped);
    }
  };

  return (
    <input
      id={id}
      type="text"
      inputMode="numeric"
      pattern="[0-9]*"
      autoComplete="off"
      disabled={disabled}
      className={className}
      style={style}
      placeholder={placeholder}
      aria-label={ariaLabel}
      value={raw}
      onFocus={() => {
        isFocused.current = true;
      }}
      onChange={(e) => handleChange(e.target.value)}
      onBlur={handleBlur}
    />
  );
}
