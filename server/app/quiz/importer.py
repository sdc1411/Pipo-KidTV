from __future__ import annotations

import csv
import io
import json
import uuid
from typing import Any

from app.db.database import OWNER_FAMILY_ID, Database
from app.quiz.grades import normalize_grade
from app.timeutil import now_iso

_ANSWER_LETTERS = {"A": 0, "B": 1, "C": 2, "D": 3}

_FIELD_ALIASES = {
    "subject_id": ("subject_id", "subject", "monhoc", "mon_hoc", "môn học", "mon"),
    "grade_group": ("grade_group", "grade", "lop", "lớp", "caplop"),
    "topic": ("topic", "chude", "chu_de", "chủ đề"),
    "prompt": ("prompt", "question", "cauhoi", "cau_hoi", "câu hỏi"),
    "opt_a": ("a", "opt_a", "option_a", "dapan_a"),
    "opt_b": ("b", "opt_b", "option_b", "dapan_b"),
    "opt_c": ("c", "opt_c", "option_c", "dapan_c"),
    "opt_d": ("d", "opt_d", "option_d", "dapan_d"),
    "answer": ("answer", "answer_index", "dapandung", "dap_an_dung", "đáp án đúng", "correct"),
    "explain": ("explain", "explanation", "giaithich", "giai_thich", "giải thích"),
    "tts_text": ("tts_text", "tts", "audio_text"),
}


def _norm_key(k: str) -> str:
    return k.lstrip("\ufeff").strip().lower().replace(" ", "_")


def _get_field(row: dict[str, Any], name: str, default: Any = "") -> Any:
    norm_row = {_norm_key(str(k)): v for k, v in row.items()}
    for alias in _FIELD_ALIASES[name]:
        ak = _norm_key(alias)
        if ak in norm_row and norm_row[ak] is not None and str(norm_row[ak]).strip() != "":
            return norm_row[ak]
    return default


def _numeric_answer_base(rows: list[dict[str, Any]]) -> int | None:
    """Do the numeric answers of this file count from 0 or from 1? None when it cannot be told."""
    numbers = {str(_get_field(row, "answer")).strip() for row in rows}
    if "0" in numbers:
        return 0
    if "4" in numbers:
        return 1
    # `answer_index` is the name of our own 0-based field.
    if any(_norm_key(str(k)) == "answer_index" for row in rows for k in row):
        return 0
    return None


def _parse_answer_index(raw: Any, base: int | None) -> int:
    s = str(raw).strip().upper()
    if s in _ANSWER_LETTERS:
        return _ANSWER_LETTERS[s]
    if not s:
        raise ValueError("Câu hỏi chưa có đáp án đúng (dùng A/B/C/D).")
    if s in {"0", "1", "2", "3", "4"}:
        if base is None:
            raise ValueError(
                f"Đáp án đúng ghi bằng số ({s}) nhưng không rõ đếm từ 0 hay từ 1. Hãy đổi cột đáp án sang A/B/C/D."
            )
        idx = int(s) - base
        if 0 <= idx <= 3:
            return idx
    raise ValueError(f"Đáp án đúng không hợp lệ: {raw!r} (dùng A/B/C/D)")


def parse_questions_payload(content: str, fmt: str = "auto") -> list[dict[str, Any]]:
    stripped = content.lstrip("\ufeff").strip()
    if not stripped:
        return []

    detected = fmt.lower()
    if detected == "auto":
        detected = "json" if stripped.startswith("[") or stripped.startswith("{") else "csv"

    raw_rows: list[dict[str, Any]]
    if detected == "json":
        parsed = json.loads(stripped)
        if isinstance(parsed, dict) and "questions" in parsed:
            raw_rows = parsed["questions"]
        elif isinstance(parsed, list):
            raw_rows = parsed
        else:
            raise ValueError("JSON phải là danh sách câu hỏi hoặc đối tượng có khóa 'questions'.")
    elif detected == "csv":
        reader = csv.DictReader(io.StringIO(stripped))
        raw_rows = [dict(r) for r in reader]
    else:
        raise ValueError(f"Định dạng import không hỗ trợ: {fmt}")

    answer_base = _numeric_answer_base(raw_rows)
    normalized: list[dict[str, Any]] = []
    for row in raw_rows:
        prompt = str(_get_field(row, "prompt")).strip()
        if not prompt:
            continue

        if "options" in row and isinstance(row["options"], list) and len(row["options"]) >= 4:
            options = [str(o).strip() for o in row["options"][:4]]
        else:
            options = [
                str(_get_field(row, "opt_a")).strip(),
                str(_get_field(row, "opt_b")).strip(),
                str(_get_field(row, "opt_c")).strip(),
                str(_get_field(row, "opt_d")).strip(),
            ]
        if any(not o for o in options):
            raise ValueError(f"Câu hỏi thiếu đủ 4 đáp án A/B/C/D: {prompt[:40]}")

        try:
            ans_idx = _parse_answer_index(_get_field(row, "answer"), answer_base)
        except ValueError as exc:
            raise ValueError(f"{exc} Câu: {prompt[:40]}") from exc
        normalized.append(
            {
                "subject_id": str(_get_field(row, "subject_id", "math")).strip(),
                "grade_group": normalize_grade(str(_get_field(row, "grade_group", "Lớp 4"))),
                "topic": str(_get_field(row, "topic", "Import")).strip(),
                "prompt": prompt,
                "options": options,
                "answer_index": ans_idx,
                "explain": str(_get_field(row, "explain", "")).strip(),
                "tts_text": str(_get_field(row, "tts_text", "")).strip() or None,
            }
        )
    return normalized


async def import_questions_into_db(
    db: Database,
    content: str,
    fmt: str = "auto",
    default_subject_id: str | None = None,
    default_grade_group: str | None = None,
    source: str = "import",
    *,
    family_id: str = OWNER_FAMILY_ID,
) -> dict[str, Any]:
    parsed = parse_questions_payload(content, fmt)
    existing_subjects = {
        r["id"]
        for r in await db.fetch_all(
            "SELECT id FROM subjects WHERE family_id IS NULL OR family_id = ?",
            (family_id,),
        )
    }
    ts = now_iso(db.settings.timezone)

    inserted = 0
    errors: list[str] = []
    for i, item in enumerate(parsed):
        sid = default_subject_id or item["subject_id"]
        if sid not in existing_subjects:
            errors.append(f"Dòng {i + 1}: môn học '{sid}' không tồn tại.")
            continue
        gg = default_grade_group or item["grade_group"]
        qid = f"imp_{uuid.uuid4().hex[:12]}"
        await db.conn.execute(
            """
            INSERT INTO questions (
                id, family_id, subject_id, grade_group, topic, prompt, options_json,
                answer_index, explain, tts_text, source, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                qid,
                family_id,
                sid,
                gg,
                item["topic"],
                item["prompt"],
                json.dumps(item["options"], ensure_ascii=False),
                item["answer_index"],
                item["explain"],
                item["tts_text"],
                source,
                ts,
            ),
        )
        inserted += 1

    await db.conn.commit()
    return {"inserted": inserted, "total_parsed": len(parsed), "errors": errors}
