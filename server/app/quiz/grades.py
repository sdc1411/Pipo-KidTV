from __future__ import annotations

import re

ALL_GRADES: list[str] = [f"Lớp {i}" for i in range(1, 10)]
_GRADE_ORDER = {g: i for i, g in enumerate(ALL_GRADES)}


def grade_number(raw: str) -> int | None:
    m = re.search(r"([1-9])", str(raw or ""))
    if m:
        return int(m.group(1))
    return None


def normalize_grade(raw: str | None, fallback: str = "Lớp 4") -> str:
    """Normalize arbitrary grade labels into exact 'Lớp 1' .. 'Lớp 9'."""
    if not raw:
        return fallback
    s = str(raw).strip()
    if s in _GRADE_ORDER:
        return s
    # Handle legacy range 'Lớp 3–5' / 'Lớp 3-5'
    if "3" in s and "5" in s:
        return "Lớp 4"
    num = grade_number(s)
    if num is not None and 1 <= num <= 9:
        return f"Lớp {num}"
    return fallback


def sanitize_quiz_grades(grades: list[str] | None, primary_grade: str) -> list[str]:
    """Return sorted unique grades from ALL_GRADES; always non-empty."""
    primary = normalize_grade(primary_grade)
    if not grades:
        return [primary]
    cleaned = {normalize_grade(g, primary) for g in grades if str(g).strip()}
    if not cleaned:
        return [primary]
    return sorted(cleaned, key=lambda g: _GRADE_ORDER.get(g, 99))
