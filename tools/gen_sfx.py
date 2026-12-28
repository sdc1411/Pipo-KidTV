"""Pure-Python synthesizer for PIPO KidTV playful 48 kHz 16-bit mono WAV sound effects (CC0-1.0)."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

SR = 48_000
OUT_DIR = Path(__file__).resolve().parent.parent / "tv-app" / "app" / "src" / "main" / "res" / "raw"


def _write_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0)
    norm = 0.86 / peak if peak > 0.86 else 1.0
    frames = bytearray()
    for s in samples:
        v = max(-1.0, min(1.0, s * norm))
        frames.extend(struct.pack("<h", int(v * 32767)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(frames)


def _tone(
    freq_start: float,
    freq_end: float,
    dur: float,
    amp: float = 0.55,
    attack: float = 0.004,
    harmonic: float = 0.18,
    decay: float = 4.5,
) -> list[float]:
    n = int(SR * dur)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        t = i / SR
        frac = i / max(1, n - 1)
        freq = freq_start + (freq_end - freq_start) * frac
        phase += 2.0 * math.pi * freq / SR
        env_a = min(1.0, t / max(0.0005, attack))
        env_d = math.exp(-decay * frac)
        tail = min(1.0, (dur - t) / 0.008) if (dur - t) < 0.008 else 1.0
        val = math.sin(phase) + harmonic * math.sin(2.0 * phase)
        out.append(val * amp * env_a * env_d * tail)
    return out


def _mix(parts: list[tuple[float, list[float]]]) -> list[float]:
    total_len = max(int(offset * SR) + len(buf) for offset, buf in parts)
    out = [0.0] * total_len
    for offset, buf in parts:
        start = int(offset * SR)
        for i, v in enumerate(buf):
            out[start + i] += v
    return out


def main() -> None:
    # 1. Soft wood-pop for D-pad focus movement (~45 ms)
    _write_wav(OUT_DIR / "sfx_focus.wav", _tone(520, 690, 0.045, amp=0.38, attack=0.002, harmonic=0.08, decay=6.0))

    # 2. Playful bubble tap for OK / PIN key press (~80 ms)
    _write_wav(OUT_DIR / "sfx_click.wav", _tone(460, 880, 0.08, amp=0.50, attack=0.003, harmonic=0.15, decay=5.0))

    # 3. Cheerful ascending marimba chime for correct answer (C5 -> E5 -> G5 -> C6)
    _write_wav(
        OUT_DIR / "sfx_correct.wav",
        _mix([
            (0.00, _tone(523.25, 523.25, 0.14, amp=0.45, harmonic=0.20, decay=4.2)),
            (0.09, _tone(659.25, 659.25, 0.14, amp=0.48, harmonic=0.20, decay=4.0)),
            (0.18, _tone(783.99, 783.99, 0.16, amp=0.50, harmonic=0.22, decay=3.8)),
            (0.27, _tone(1046.50, 1046.50, 0.24, amp=0.56, harmonic=0.25, decay=3.0)),
        ]),
    )

    # 4. Gentle silly two-note boing down for wrong answer
    _write_wav(
        OUT_DIR / "sfx_wrong.wav",
        _mix([
            (0.00, _tone(360, 270, 0.18, amp=0.46, harmonic=0.28, decay=3.2)),
            (0.16, _tone(255, 175, 0.24, amp=0.44, harmonic=0.30, decay=3.0)),
        ]),
    )

    # 5. Sparkling celebration fanfare for unlock / overtime approved
    _write_wav(
        OUT_DIR / "sfx_unlock_fanfare.wav",
        _mix([
            (0.00, _tone(523.25, 523.25, 0.18, amp=0.40, harmonic=0.22, decay=3.0)),
            (0.11, _tone(659.25, 659.25, 0.18, amp=0.42, harmonic=0.22, decay=3.0)),
            (0.22, _tone(783.99, 783.99, 0.20, amp=0.44, harmonic=0.22, decay=2.8)),
            (0.34, _tone(1046.50, 1046.50, 0.78, amp=0.50, harmonic=0.20, decay=2.1)),
            (0.34, _tone(783.99, 783.99, 0.78, amp=0.28, harmonic=0.14, decay=2.2)),
            (0.34, _tone(659.25, 659.25, 0.78, amp=0.26, harmonic=0.14, decay=2.2)),
            (0.55, _tone(1318.51, 1318.51, 0.50, amp=0.22, harmonic=0.10, decay=2.8)),
        ]),
    )

    # 6. Warm ding-dong bell for parent messages & countdown warnings
    _write_wav(
        OUT_DIR / "sfx_notify.wav",
        _mix([
            (0.00, _tone(880.0, 880.0, 0.28, amp=0.48, harmonic=0.20, decay=3.2)),
            (0.19, _tone(659.25, 659.25, 0.36, amp=0.46, harmonic=0.18, decay=2.6)),
        ]),
    )

    # 7. Gentle sleepy descending chime for timeout / bedtime
    _write_wav(
        OUT_DIR / "sfx_timeout.wav",
        _mix([
            (0.00, _tone(659.25, 659.25, 0.24, amp=0.42, harmonic=0.14, decay=3.0)),
            (0.18, _tone(523.25, 523.25, 0.26, amp=0.40, harmonic=0.14, decay=2.8)),
            (0.36, _tone(392.00, 392.00, 0.36, amp=0.40, harmonic=0.12, decay=2.4)),
        ]),
    )

    print(f"Generated 7 SFX WAV files in {OUT_DIR}")


if __name__ == "__main__":
    main()
