from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.quiz.ai_generator import generate_questions_with_ai
from app.quiz.ai_providers import resolve_ai_connections
from app.quiz.exam_importer import (
    analyze_with_ai,
    extract_document,
    parse_tools_questions,
    remove_orphan_media,
    suggest_metadata_from_filename,
)
from app.quiz.grades import normalize_grade, sanitize_quiz_grades
from app.quiz.importer import import_questions_into_db
from app.security import ParentDep
from app.timeutil import now_iso

subjects_router = APIRouter(prefix="/api/subjects", tags=["subjects"], dependencies=[ParentDep])
questions_router = APIRouter(prefix="/api/questions", tags=["questions"], dependencies=[ParentDep])


class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    icon: str = "📘"
    color: str = "#8B5CF6"
    bg: str = "#EDE9FE"
    tts_enabled: bool = False


class SubjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    icon: str | None = None
    color: str | None = None
    bg: str | None = None
    tts_enabled: bool | None = None


class QuestionCreate(BaseModel):
    subject_id: str
    grade_group: str = "Lớp 4"
    topic: str = "Tổng hợp"
    prompt: str = Field(min_length=3, max_length=500)
    options: list[str] = Field(min_length=4, max_length=4)
    answer_index: int = Field(ge=0, le=3)
    explain: str = ""
    tts_text: str | None = None
    image_url: str | None = None
    exam_pack: str = ""
    enabled: bool = True


class QuestionPatch(BaseModel):
    subject_id: str | None = None
    grade_group: str | None = None
    topic: str | None = None
    prompt: str | None = Field(default=None, min_length=3, max_length=500)
    options: list[str] | None = Field(default=None, min_length=4, max_length=4)
    answer_index: int | None = Field(default=None, ge=0, le=3)
    explain: str | None = None
    tts_text: str | None = None
    image_url: str | None = None
    exam_pack: str | None = None
    enabled: bool | None = None


class SmartImportQuestionItem(BaseModel):
    topic: str = "Ôn thi"
    prompt: str = Field(min_length=1, max_length=1000)
    options: list[str] = Field(min_length=4, max_length=4)
    answer_index: int = Field(ge=0, le=3)
    explain: str = ""
    tts_text: str | None = None
    image_url: str | None = None


class SmartImportCommitRequest(BaseModel):
    subject_id: str | None = None
    new_subject: SubjectCreate | None = None
    grade_group: str = "Lớp 4"
    exam_pack: str = Field(min_length=1, max_length=120)
    source: str = "import"
    assign_child_ids: list[str] = Field(default_factory=list)
    pin_exam_pack: bool = False
    questions: list[SmartImportQuestionItem] = Field(min_length=1, max_length=100)


class RawImportRequest(BaseModel):
    content: str
    format: str = "auto"
    default_subject_id: str | None = None
    default_grade_group: str | None = None


class AiGenerateRequest(BaseModel):
    subject_id: str
    grade_group: str = "Lớp 4"
    prompt: str = Field(min_length=3, max_length=500)
    count: int = Field(default=5, ge=1, le=30)
    save: bool = False
    connection_id: str | None = None
    thinking_level: str | None = None


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return f"sub_{slug[:16]}_{uuid.uuid4().hex[:6]}" if slug else f"sub_{uuid.uuid4().hex[:8]}"


def _serialize_question(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": r["id"],
        "subject_id": r["subject_id"],
        "grade_group": r["grade_group"],
        "topic": r["topic"],
        "prompt": r["prompt"],
        "options": json.loads(r["options_json"]),
        "answer_index": int(r["answer_index"]),
        "explain": r["explain"],
        "tts_text": r["tts_text"],
        "image_url": r.get("image_url"),
        "exam_pack": r.get("exam_pack") or "",
        "source": r["source"],
        "enabled": bool(r["enabled"]),
        "created_at": r["created_at"],
    }


@subjects_router.get("")
async def list_subjects(request: Request) -> dict:
    db = request.app.state.db
    rows = await db.fetch_all(
        """
        SELECT s.*,
               (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id) AS question_count
        FROM subjects s
        ORDER BY s.sort_order, s.created_at
        """
    )
    return {
        "subjects": [
            {
                "id": r["id"],
                "name": r["name"],
                "icon": r["icon"],
                "color": r["color"],
                "bg": r["bg"],
                "tts_enabled": bool(r["tts_enabled"]),
                "is_builtin": bool(r["is_builtin"]),
                "has_generator": bool(r["has_generator"]),
                "question_count": int(r["question_count"] or 0),
                "sort_order": int(r["sort_order"]),
            }
            for r in rows
        ]
    }


@subjects_router.post("", status_code=status.HTTP_201_CREATED)
async def create_subject(body: SubjectCreate, request: Request) -> dict:
    db = request.app.state.db
    sid = _slugify(body.name)
    ts = now_iso(db.settings.timezone)
    max_order_row = await db.fetch_one("SELECT COALESCE(MAX(sort_order), 0) AS m FROM subjects")
    sort_order = int(max_order_row["m"]) + 1 if max_order_row else 1

    await db.conn.execute(
        """
        INSERT INTO subjects (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
        """,
        (sid, body.name.strip(), body.icon, body.color, body.bg, 1 if body.tts_enabled else 0, sort_order, ts),
    )

    # Ensure every existing child profile has a 0% default entry for the new subject
    profiles = await db.fetch_all("SELECT id, subject_weights_json FROM child_profiles")
    for p in profiles:
        weights = json.loads(p["subject_weights_json"] or "{}")
        weights.setdefault(sid, 0)
        await db.conn.execute(
            "UPDATE child_profiles SET subject_weights_json = ? WHERE id = ?",
            (json.dumps(weights), p["id"]),
        )
    await db.conn.commit()
    await request.app.state.hub.broadcast_to_tv("config_updated", {"scope": "subjects"})
    return {
        "id": sid,
        "name": body.name.strip(),
        "icon": body.icon,
        "color": body.color,
        "bg": body.bg,
        "tts_enabled": body.tts_enabled,
        "is_builtin": False,
        "has_generator": False,
        "question_count": 0,
        "sort_order": sort_order,
    }


@subjects_router.patch("/{subject_id}")
async def update_subject(subject_id: str, body: SubjectPatch, request: Request) -> dict:
    db = request.app.state.db
    existing = await db.fetch_one("SELECT * FROM subjects WHERE id = ?", (subject_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "tts_enabled" in data:
        data["tts_enabled"] = 1 if data["tts_enabled"] else 0
    if data:
        set_clause = ", ".join(f"{k} = ?" for k in data)
        await db.execute(f"UPDATE subjects SET {set_clause} WHERE id = ?", (*data.values(), subject_id))
    row = await db.fetch_one(
        """
        SELECT s.*, (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id) AS question_count
        FROM subjects s WHERE s.id = ?
        """,
        (subject_id,),
    )
    assert row is not None
    return {
        "id": row["id"],
        "name": row["name"],
        "icon": row["icon"],
        "color": row["color"],
        "bg": row["bg"],
        "tts_enabled": bool(row["tts_enabled"]),
        "is_builtin": bool(row["is_builtin"]),
        "has_generator": bool(row["has_generator"]),
        "question_count": int(row["question_count"] or 0),
    }


@subjects_router.delete("/{subject_id}")
async def delete_subject(subject_id: str, request: Request) -> dict:
    db = request.app.state.db
    existing = await db.fetch_one("SELECT * FROM subjects WHERE id = ?", (subject_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")
    if existing["is_builtin"]:
        raise HTTPException(status_code=400, detail="Không thể xóa môn học mặc định của hệ thống.")
    await db.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
    # Clean weight references
    profiles = await db.fetch_all("SELECT id, subject_weights_json FROM child_profiles")
    for p in profiles:
        weights = json.loads(p["subject_weights_json"] or "{}")
        if subject_id in weights:
            del weights[subject_id]
            await db.conn.execute(
                "UPDATE child_profiles SET subject_weights_json = ? WHERE id = ?",
                (json.dumps(weights), p["id"]),
            )
    await db.conn.commit()
    return {"ok": True}


class QuestionBulkAction(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    action: Literal["enable", "disable", "delete", "reclassify"]
    grade_group: str | None = None
    subject_id: str | None = None


class ExamPackPatch(BaseModel):
    grade_group: str | None = None
    subject_id: str | None = None
    new_name: str | None = Field(default=None, min_length=1, max_length=120)


def _build_question_filter(
    subject_id: str | None = None,
    grade_group: str | None = None,
    exam_pack: str | None = None,
    enabled: bool | None = None,
    search: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if subject_id:
        clauses.append("subject_id = ?")
        params.append(subject_id)
    if grade_group:
        clauses.append("grade_group = ?")
        params.append(grade_group)
    if exam_pack is not None and exam_pack.strip() != "":
        clauses.append("exam_pack = ?")
        params.append(exam_pack.strip())
    if enabled is not None:
        clauses.append("enabled = ?")
        params.append(1 if enabled else 0)
    if search and search.strip():
        clauses.append(
            "(instr(py_lower(prompt), ?) OR instr(py_lower(topic), ?) OR instr(py_lower(exam_pack), ?))"
        )
        params.extend([search.strip().lower()] * 3)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


@questions_router.get("")
async def list_questions(
    request: Request,
    subject_id: str | None = Query(default=None),
    grade_group: str | None = Query(default=None),
    exam_pack: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict:
    where, params = _build_question_filter(subject_id, grade_group, exam_pack, enabled, search)
    db = request.app.state.db
    count_row = await db.fetch_one(f"SELECT COUNT(*) AS c FROM questions {where}", tuple(params))
    # Questions of one import share created_at: rowid keeps them in exam order and paging stable.
    rows = await db.fetch_all(
        f"SELECT * FROM questions {where} ORDER BY created_at DESC, rowid LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )
    return {
        "questions": [_serialize_question(r) for r in rows],
        "total": int(count_row["c"]) if count_row else 0,
    }


@questions_router.post("/bulk")
async def bulk_questions_action(body: QuestionBulkAction, request: Request) -> dict:
    clean_ids = list(dict.fromkeys(str(qid).strip() for qid in body.ids if str(qid).strip()))
    if not clean_ids:
        raise HTTPException(status_code=400, detail="Danh sách mã câu hỏi trống.")
    placeholders = ", ".join("?" for _ in clean_ids)
    db = request.app.state.db
    if body.action == "delete":
        sql = f"DELETE FROM questions WHERE id IN ({placeholders})"
        params: tuple[Any, ...] = tuple(clean_ids)
    elif body.action == "reclassify":
        updates: list[str] = []
        upd_vals: list[Any] = []
        if body.subject_id is not None and body.subject_id.strip():
            sub_id = body.subject_id.strip()
            if not await db.fetch_one("SELECT id FROM subjects WHERE id = ?", (sub_id,)):
                raise HTTPException(status_code=404, detail="Môn học không tồn tại.")
            updates.append("subject_id = ?")
            upd_vals.append(sub_id)
        if body.grade_group is not None and body.grade_group.strip():
            updates.append("grade_group = ?")
            upd_vals.append(normalize_grade(body.grade_group))
        if not updates:
            raise HTTPException(status_code=400, detail="Cần chọn lớp hoặc môn học mới.")
        sql = f"UPDATE questions SET {', '.join(updates)} WHERE id IN ({placeholders})"
        params = (*upd_vals, *clean_ids)
    else:
        enabled_val = 1 if body.action == "enable" else 0
        sql = f"UPDATE questions SET enabled = ? WHERE id IN ({placeholders})"
        params = (enabled_val, *clean_ids)
    cur = await db.conn.execute(sql, params)
    affected = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
    await cur.close()
    await db.conn.commit()
    return {"ok": True, "action": body.action, "affected": affected}


@questions_router.get("/export")
async def export_questions(
    request: Request,
    fmt: Literal["csv", "json"] = Query(default="csv", alias="format"),
    subject_id: str | None = Query(default=None),
    grade_group: str | None = Query(default=None),
    exam_pack: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
    search: str | None = Query(default=None),
) -> Response:
    where, params = _build_question_filter(subject_id, grade_group, exam_pack, enabled, search)
    db = request.app.state.db
    rows = await db.fetch_all(
        f"SELECT * FROM questions {where} ORDER BY created_at DESC, rowid LIMIT 10000",
        tuple(params),
    )
    items = [_serialize_question(r) for r in rows]

    if fmt == "json":
        payload = {
            "exported_at": now_iso(db.settings.timezone),
            "count": len(items),
            "questions": items,
        }
        return Response(
            content=json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="pipo-kidtv-questions.json"'},
        )

    letters = ("A", "B", "C", "D")
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "subject_id",
            "grade_group",
            "topic",
            "prompt",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "answer",
            "explain",
            "tts_text",
            "exam_pack",
            "enabled",
        ]
    )
    for q in items:
        opts = list(q.get("options") or [])
        while len(opts) < 4:
            opts.append("")
        ans_idx = int(q.get("answer_index") or 0)
        ans_letter = letters[ans_idx] if 0 <= ans_idx < 4 else "A"
        writer.writerow(
            [
                q.get("subject_id", ""),
                q.get("grade_group", ""),
                q.get("topic", ""),
                q.get("prompt", ""),
                opts[0],
                opts[1],
                opts[2],
                opts[3],
                ans_letter,
                q.get("explain", ""),
                q.get("tts_text") or "",
                q.get("exam_pack") or "",
                "1" if q.get("enabled", True) else "0",
            ]
        )
    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pipo-kidtv-questions.csv"'},
    )


@questions_router.get("/exam-packs")
async def list_exam_packs(request: Request) -> dict:
    rows = await request.app.state.db.fetch_all(
        """
        SELECT q.exam_pack,
               q.subject_id,
               COALESCE(s.name, q.subject_id) AS subject_name,
               q.grade_group,
               COUNT(*) AS question_count,
               SUM(CASE WHEN q.image_url IS NOT NULL AND q.image_url != '' THEN 1 ELSE 0 END) AS image_count,
               MAX(q.created_at) AS created_at
        FROM questions q
        LEFT JOIN subjects s ON s.id = q.subject_id
        WHERE q.exam_pack IS NOT NULL AND TRIM(q.exam_pack) != ''
        GROUP BY q.exam_pack, q.subject_id, q.grade_group
        ORDER BY created_at DESC
        """
    )
    return {
        "exam_packs": [
            {
                "exam_pack": r["exam_pack"],
                "subject_id": r["subject_id"],
                "subject_name": r["subject_name"],
                "grade_group": r["grade_group"],
                "question_count": int(r["question_count"] or 0),
                "image_count": int(r["image_count"] or 0),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


# ":path" because a pack name may contain "/", e.g. "Đề 1/2".
@questions_router.patch("/exam-packs/{exam_pack:path}")
async def update_exam_pack(exam_pack: str, body: ExamPackPatch, request: Request) -> dict:
    db = request.app.state.db
    old_name = exam_pack.strip()
    if not old_name:
        raise HTTPException(status_code=400, detail="Tên bộ đề không hợp lệ.")
    existing = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM questions WHERE exam_pack = ?", (old_name,)
    )
    if not existing or int(existing["c"]) == 0:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ đề.")

    updates: list[str] = []
    upd_vals: list[Any] = []
    if body.subject_id is not None and body.subject_id.strip():
        sub_id = body.subject_id.strip()
        if not await db.fetch_one("SELECT id FROM subjects WHERE id = ?", (sub_id,)):
            raise HTTPException(status_code=404, detail="Môn học không tồn tại.")
        updates.append("subject_id = ?")
        upd_vals.append(sub_id)
    if body.grade_group is not None and body.grade_group.strip():
        updates.append("grade_group = ?")
        upd_vals.append(normalize_grade(body.grade_group))

    final_name = old_name
    renamed = False
    if body.new_name is not None:
        clean_new = body.new_name.strip()
        if not clean_new:
            raise HTTPException(status_code=400, detail="Tên bộ đề mới không được để trống.")
        if clean_new != old_name:
            final_name = clean_new
            renamed = True
            updates.append("exam_pack = ?")
            upd_vals.append(clean_new)

    if not updates:
        raise HTTPException(status_code=400, detail="Chưa có thông tin cần cập nhật.")

    cur = await db.conn.execute(
        f"UPDATE questions SET {', '.join(updates)} WHERE exam_pack = ?",
        (*upd_vals, old_name),
    )
    updated = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
    await cur.close()

    if renamed:
        profiles = await db.fetch_all("SELECT id, pinned_exam_packs_json FROM child_profiles")
        for p in profiles:
            try:
                pins = json.loads(p.get("pinned_exam_packs_json") or "[]")
            except json.JSONDecodeError:
                pins = []
            if isinstance(pins, list) and old_name in pins:
                next_pins = list(dict.fromkeys(final_name if x == old_name else x for x in pins))
                await db.conn.execute(
                    "UPDATE child_profiles SET pinned_exam_packs_json = ? WHERE id = ?",
                    (json.dumps(next_pins, ensure_ascii=False), p["id"]),
                )

    await db.conn.commit()
    await request.app.state.hub.broadcast_to_tv("config_updated", {"scope": "profiles"})
    await request.app.state.hub.broadcast_to_parents("config_updated", {"scope": "profiles"})
    return {"ok": True, "exam_pack": final_name, "updated": updated}


@questions_router.delete("/exam-packs/{exam_pack:path}")
async def delete_exam_pack(exam_pack: str, request: Request) -> dict:
    db = request.app.state.db
    pack = exam_pack.strip()
    if not pack:
        raise HTTPException(status_code=400, detail="Tên bộ đề không hợp lệ.")
    cnt_row = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE exam_pack = ?", (pack,))
    deleted = int(cnt_row["c"]) if cnt_row else 0
    await db.execute("DELETE FROM questions WHERE exam_pack = ?", (pack,))

    # Unpin deleted pack from any child profile
    profiles = await db.fetch_all("SELECT id, pinned_exam_packs_json FROM child_profiles")
    for p in profiles:
        try:
            pins = json.loads(p.get("pinned_exam_packs_json") or "[]")
        except json.JSONDecodeError:
            pins = []
        if isinstance(pins, list) and pack in pins:
            next_pins = [x for x in pins if x != pack]
            await db.conn.execute(
                "UPDATE child_profiles SET pinned_exam_packs_json = ? WHERE id = ?",
                (json.dumps(next_pins, ensure_ascii=False), p["id"]),
            )
    await db.conn.commit()
    await request.app.state.hub.broadcast_to_tv("config_updated", {"scope": "profiles"})
    await request.app.state.hub.broadcast_to_parents("config_updated", {"scope": "profiles"})
    return {"ok": True, "deleted": deleted}


@questions_router.post("", status_code=status.HTTP_201_CREATED)
async def create_question(body: QuestionCreate, request: Request) -> dict:
    db = request.app.state.db
    sub = await db.fetch_one("SELECT id FROM subjects WHERE id = ?", (body.subject_id,))
    if not sub:
        raise HTTPException(status_code=404, detail="Môn học không tồn tại.")
    qid = f"q_{uuid.uuid4().hex[:12]}"
    ts = now_iso(db.settings.timezone)
    await db.execute(
        """
        INSERT INTO questions (
            id, subject_id, grade_group, topic, prompt, options_json,
            answer_index, explain, tts_text, image_url, exam_pack, source, enabled, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?, ?)
        """,
        (
            qid,
            body.subject_id,
            normalize_grade(body.grade_group),
            body.topic.strip(),
            body.prompt.strip(),
            json.dumps([o.strip() for o in body.options], ensure_ascii=False),
            body.answer_index,
            body.explain.strip(),
            body.tts_text.strip() if body.tts_text else None,
            body.image_url.strip() if body.image_url else None,
            body.exam_pack.strip(),
            1 if body.enabled else 0,
            ts,
        ),
    )
    row = await db.fetch_one("SELECT * FROM questions WHERE id = ?", (qid,))
    assert row is not None
    return _serialize_question(row)


@questions_router.patch("/{question_id}")
async def update_question(question_id: str, body: QuestionPatch, request: Request) -> dict:
    db = request.app.state.db
    existing = await db.fetch_one("SELECT * FROM questions WHERE id = ?", (question_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy câu hỏi.")
    nullable = {"tts_text", "image_url"}
    data = {
        k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k in nullable
    }
    if "subject_id" in data and not await db.fetch_one(
        "SELECT id FROM subjects WHERE id = ?", (data["subject_id"],)
    ):
        raise HTTPException(status_code=404, detail="Môn học không tồn tại.")
    if "grade_group" in data:
        data["grade_group"] = normalize_grade(data["grade_group"])
    if "topic" in data:
        data["topic"] = str(data["topic"]).strip()
    if "prompt" in data:
        clean_prompt = str(data["prompt"]).strip()
        if len(clean_prompt) < 3:
            raise HTTPException(status_code=400, detail="Nội dung câu hỏi quá ngắn.")
        data["prompt"] = clean_prompt
    if "explain" in data:
        data["explain"] = str(data["explain"]).strip()
    if "exam_pack" in data:
        data["exam_pack"] = str(data["exam_pack"]).strip()
    if "options" in data:
        clean_opts = [str(o).strip() for o in data.pop("options")]
        if len(clean_opts) != 4 or any(not o for o in clean_opts):
            raise HTTPException(status_code=400, detail="Cần nhập đủ 4 đáp án A/B/C/D không để trống.")
        data["options_json"] = json.dumps(clean_opts, ensure_ascii=False)
    if "enabled" in data:
        data["enabled"] = 1 if data["enabled"] else 0
    if data:
        set_clause = ", ".join(f"{k} = ?" for k in data)
        await db.execute(f"UPDATE questions SET {set_clause} WHERE id = ?", (*data.values(), question_id))
    row = await db.fetch_one("SELECT * FROM questions WHERE id = ?", (question_id,))
    assert row is not None
    return _serialize_question(row)


@questions_router.delete("/{question_id}")
async def delete_question(question_id: str, request: Request) -> dict:
    await request.app.state.db.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    return {"ok": True}


@questions_router.post("/import")
async def import_questions_raw(body: RawImportRequest, request: Request) -> dict:
    try:
        return await import_questions_into_db(
            request.app.state.db,
            body.content,
            fmt=body.format,
            default_subject_id=body.default_subject_id,
            default_grade_group=body.default_grade_group,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@questions_router.post("/import-file")
async def import_questions_file(
    request: Request,
    file: UploadFile = File(...),
    default_subject_id: str | None = Form(default=None),
    default_grade_group: str | None = Form(default=None),
) -> dict:
    raw_bytes = await file.read()
    try:
        content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="File phải sử dụng mã hóa UTF-8.") from exc
    fmt = "json" if (file.filename or "").lower().endswith(".json") else "csv"
    try:
        return await import_questions_into_db(
            request.app.state.db,
            content,
            fmt=fmt,
            default_subject_id=default_subject_id,
            default_grade_group=default_grade_group,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@questions_router.post("/ai-generate")
async def ai_generate_questions(body: AiGenerateRequest, request: Request) -> dict:
    db = request.app.state.db
    sub = await db.fetch_one("SELECT * FROM subjects WHERE id = ?", (body.subject_id,))
    if not sub:
        raise HTTPException(status_code=404, detail="Môn học không tồn tại.")

    try:
        connections = await resolve_ai_connections(db, body.connection_id)
        items, ai_usage = await generate_questions_with_ai(
            connections=connections,
            thinking_level_override=body.thinking_level,
            subject_name=sub["name"],
            grade_group=body.grade_group,
            prompt_text=body.prompt,
            count=body.count,
            tts_enabled=bool(sub["tts_enabled"]),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không sinh được đề AI: {exc}") from exc

    saved_count = 0
    if body.save and items:
        ts = now_iso(db.settings.timezone)
        for item in items:
            await db.conn.execute(
                """
                INSERT INTO questions (
                    id, subject_id, grade_group, topic, prompt, options_json,
                    answer_index, explain, tts_text, source, enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ai', 1, ?)
                """,
                (
                    f"ai_{uuid.uuid4().hex[:12]}",
                    body.subject_id,
                    body.grade_group,
                    item["topic"],
                    item["prompt"],
                    json.dumps(item["options"], ensure_ascii=False),
                    item["answer_index"],
                    item["explain"],
                    item["tts_text"],
                    ts,
                ),
            )
            saved_count += 1
        await db.conn.commit()

    return {"generated": items, "saved_count": saved_count, "ai_usage": ai_usage}


@questions_router.post("/smart-import/analyze")
async def smart_import_analyze(
    request: Request,
    file: UploadFile | None = File(default=None),
    pasted_text: str | None = Form(default=None),
    mode: str = Form(default="tools"),
    subject_id: str | None = Form(default=None),
    subject_name: str | None = Form(default=None),
    grade_group: str | None = Form(default=None),
    exam_pack: str | None = Form(default=None),
    page_range: str | None = Form(default=None),
    max_questions: int = Form(default=25),
    connection_id: str | None = Form(default=None),
    thinking_level: str | None = Form(default=None),
) -> dict:
    db = request.app.state.db
    media_dir = request.app.state.settings.media_dir
    filename = file.filename if file and file.filename else ""
    raw_bytes = await file.read() if file is not None else None
    if raw_bytes is not None and len(raw_bytes) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Tệp vượt quá giới hạn 25 MB.")

    meta = suggest_metadata_from_filename(filename) if filename else {
        "detected_grade": None,
        "detected_subject_name": None,
        "suggested_exam_pack": "Đề ôn thi",
    }

    subjects_rows = await db.fetch_all("SELECT * FROM subjects ORDER BY sort_order, created_at")
    matched_subject: dict[str, Any] | None = None
    if subject_id:
        matched_subject = next((s for s in subjects_rows if s["id"] == subject_id), None)
    if not matched_subject and meta.get("detected_subject_name"):
        det_low = str(meta["detected_subject_name"]).lower()
        matched_subject = next((s for s in subjects_rows if s["name"].lower() == det_low), None)

    resolved_subject_id = matched_subject["id"] if matched_subject else (subject_id or "")
    resolved_subject_name = (
        subject_name.strip()
        if subject_name and subject_name.strip()
        else (matched_subject["name"] if matched_subject else (meta.get("detected_subject_name") or "Tổng hợp"))
    )
    resolved_grade = normalize_grade(grade_group or meta.get("detected_grade") or "Lớp 4")
    resolved_pack = (exam_pack or "").strip() or (meta.get("suggested_exam_pack") or "Đề ôn thi")
    tts_enabled = bool(matched_subject["tts_enabled"]) if matched_subject else (resolved_subject_name.lower() == "tiếng anh")

    used = await db.fetch_all("SELECT DISTINCT image_url FROM questions WHERE image_url IS NOT NULL")
    await asyncio.to_thread(remove_orphan_media, media_dir, {str(r["image_url"]) for r in used})

    try:
        # Reading a PDF or DOCX takes seconds: in a thread, so the TV and other phones keep being served.
        extracted = await asyncio.to_thread(
            extract_document,
            filename=filename,
            raw_bytes=raw_bytes,
            pasted_text=pasted_text,
            media_dir=media_dir,
            page_range=page_range,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không đọc được tệp đề thi: {exc}") from exc

    use_mode = mode.strip().lower()
    if use_mode not in ("tools", "ai"):
        use_mode = "tools"

    ai_usage: dict[str, Any] | None = None
    try:
        if use_mode == "ai":
            connections = await resolve_ai_connections(db, connection_id)
            items, warnings, ai_usage = await analyze_with_ai(
                extracted,
                connections=connections,
                thinking_level_override=thinking_level,
                subject_id=resolved_subject_id,
                subject_name=resolved_subject_name,
                grade_group=resolved_grade,
                tts_enabled=tts_enabled,
                max_questions=max_questions,
            )
        else:
            items, warnings = await asyncio.to_thread(
                parse_tools_questions,
                extracted,
                subject_id=resolved_subject_id,
                grade_group=resolved_grade,
                max_questions=min(max(max_questions, 1), 60),
            )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Phân tích đề thi thất bại: {exc}") from exc

    return {
        "mode": use_mode,
        "source_type": extracted.source_type,
        "detected_grade": meta.get("detected_grade"),
        "detected_subject_name": meta.get("detected_subject_name"),
        "matched_subject_id": matched_subject["id"] if matched_subject else None,
        "suggested_exam_pack": resolved_pack,
        "resolved_grade": resolved_grade,
        "page_count": extracted.page_count,
        "pages_processed": extracted.pages_processed,
        "needs_multimodal": extracted.needs_multimodal,
        "extracted_images": extracted.images,
        "warnings": warnings,
        "questions": items,
        "ai_usage": ai_usage,
    }


@questions_router.post("/smart-import/commit", status_code=status.HTTP_201_CREATED)
async def smart_import_commit(body: SmartImportCommitRequest, request: Request) -> dict:
    db = request.app.state.db
    ts = now_iso(db.settings.timezone)

    subject_id = (body.subject_id or "").strip()
    created_subject: dict[str, Any] | None = None

    if not subject_id and body.new_subject is not None:
        sid = _slugify(body.new_subject.name)
        max_order_row = await db.fetch_one("SELECT COALESCE(MAX(sort_order), 0) AS m FROM subjects")
        sort_order = int(max_order_row["m"]) + 1 if max_order_row else 1
        await db.conn.execute(
            """
            INSERT INTO subjects (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                sid,
                body.new_subject.name.strip(),
                body.new_subject.icon,
                body.new_subject.color,
                body.new_subject.bg,
                1 if body.new_subject.tts_enabled else 0,
                sort_order,
                ts,
            ),
        )
        profiles_all = await db.fetch_all("SELECT id, subject_weights_json FROM child_profiles")
        for p in profiles_all:
            weights = json.loads(p["subject_weights_json"] or "{}")
            weights.setdefault(sid, 0)
            await db.conn.execute(
                "UPDATE child_profiles SET subject_weights_json = ? WHERE id = ?",
                (json.dumps(weights), p["id"]),
            )
        subject_id = sid
        created_subject = {
            "id": sid,
            "name": body.new_subject.name.strip(),
            "icon": body.new_subject.icon,
            "color": body.new_subject.color,
            "bg": body.new_subject.bg,
            "tts_enabled": body.new_subject.tts_enabled,
        }

    if not subject_id:
        raise HTTPException(status_code=400, detail="Vui lòng chọn môn học hoặc tạo môn học mới.")
    sub_exists = await db.fetch_one("SELECT id FROM subjects WHERE id = ?", (subject_id,))
    if not sub_exists:
        raise HTTPException(status_code=404, detail="Môn học không tồn tại.")

    norm_grade = normalize_grade(body.grade_group)
    pack_name = body.exam_pack.strip()
    source_tag = "ai" if body.source.lower() == "ai" else "import"

    saved_ids: list[str] = []
    for item in body.questions:
        qid = f"imp_{uuid.uuid4().hex[:12]}"
        await db.conn.execute(
            """
            INSERT INTO questions (
                id, subject_id, grade_group, topic, prompt, options_json,
                answer_index, explain, tts_text, image_url, exam_pack, source, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                qid,
                subject_id,
                norm_grade,
                item.topic.strip() or "Ôn thi",
                item.prompt.strip(),
                json.dumps([o.strip() for o in item.options], ensure_ascii=False),
                item.answer_index,
                item.explain.strip(),
                item.tts_text.strip() if item.tts_text else None,
                item.image_url.strip() if item.image_url else None,
                pack_name,
                source_tag,
                ts,
            ),
        )
        saved_ids.append(qid)

    # Optionally assign grade, minimum subject weight, and pinned exam pack to selected children
    updated_children: list[str] = []
    for child_id in dict.fromkeys(c.strip() for c in body.assign_child_ids if c.strip()):
        profile = await db.fetch_one(
            "SELECT * FROM child_profiles WHERE id = ? AND archived = 0", (child_id,)
        )
        if not profile:
            continue
        primary_g = normalize_grade(profile.get("grade_group") or profile.get("grade"))
        try:
            cur_qg = json.loads(profile.get("quiz_grades_json") or "[]")
        except json.JSONDecodeError:
            cur_qg = []
        next_qg = sanitize_quiz_grades([*(cur_qg if isinstance(cur_qg, list) else []), norm_grade], primary_g)

        weights = json.loads(profile.get("subject_weights_json") or "{}")
        if int(weights.get(subject_id, 0) or 0) <= 0:
            weights[subject_id] = 30

        try:
            cur_pins = json.loads(profile.get("pinned_exam_packs_json") or "[]")
        except json.JSONDecodeError:
            cur_pins = []
        next_pins = [str(x).strip() for x in cur_pins if str(x).strip()] if isinstance(cur_pins, list) else []
        if body.pin_exam_pack and pack_name not in next_pins:
            next_pins.append(pack_name)

        await db.conn.execute(
            """
            UPDATE child_profiles
            SET quiz_grades_json = ?, subject_weights_json = ?, pinned_exam_packs_json = ?
            WHERE id = ?
            """,
            (
                json.dumps(next_qg, ensure_ascii=False),
                json.dumps(weights),
                json.dumps(next_pins, ensure_ascii=False),
                child_id,
            ),
        )
        updated_children.append(child_id)

    await db.conn.commit()
    await request.app.state.hub.broadcast_to_tv("config_updated", {"scope": "profiles"})
    await request.app.state.hub.broadcast_to_parents("config_updated", {"scope": "profiles"})

    return {
        "ok": True,
        "saved_count": len(saved_ids),
        "subject_id": subject_id,
        "created_subject": created_subject,
        "exam_pack": pack_name,
        "grade_group": norm_grade,
        "assigned_child_ids": updated_children,
        "pinned": body.pin_exam_pack,
    }
