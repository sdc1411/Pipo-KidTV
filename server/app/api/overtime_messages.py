from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from app.audit import actor_label
from app.security import ActiveFamilyDep, ParentDep, Principal
from app.services import decide_overtime_request, send_tv_message

overtime_router = APIRouter(prefix="/api/overtime", tags=["overtime"], dependencies=[ParentDep])
messages_router = APIRouter(prefix="/api/messages", tags=["messages"], dependencies=[ParentDep])


class OvertimeDecisionBody(BaseModel):
    decision: str = Field(pattern="^(approve|deny)$")
    approved_minutes: int | None = Field(default=None, ge=1, le=180)


class SendMessageBody(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    display_type: str = Field(default="banner", pattern="^(banner|popup)$")
    tts: bool = True
    duration_sec: int = Field(default=20, ge=0, le=120)
    sender: str | None = Field(default=None, max_length=60)
    device_id: str | None = None


class TemplateCreateBody(BaseModel):
    emoji: str = Field(default="💬", max_length=8)
    text: str = Field(min_length=1, max_length=180)


@overtime_router.get("")
async def list_overtime_requests(
    request: Request,
    status_filter: str = Query(default="all", alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    if status_filter == "pending":
        rows = await db.fetch_all(
            """
            SELECT r.*, p.name AS child_name, p.grade AS child_grade,
                   d.name AS device_name, d.device_type AS device_type
            FROM overtime_requests r
            LEFT JOIN child_profiles p ON p.id = r.child_id
            LEFT JOIN devices d ON d.id = r.device_id
            WHERE r.family_id = ? AND r.status = 'pending'
            ORDER BY r.created_at DESC LIMIT ?
            """,
            (fam_id, limit),
        )
    else:
        rows = await db.fetch_all(
            """
            SELECT r.*, p.name AS child_name, p.grade AS child_grade,
                   d.name AS device_name, d.device_type AS device_type
            FROM overtime_requests r
            LEFT JOIN child_profiles p ON p.id = r.child_id
            LEFT JOIN devices d ON d.id = r.device_id
            WHERE r.family_id = ?
            ORDER BY r.created_at DESC LIMIT ?
            """,
            (fam_id, limit),
        )
    return {"requests": rows}


@overtime_router.post("/{request_id}/decide", dependencies=[ActiveFamilyDep])
async def decide_overtime(
    request_id: str, body: OvertimeDecisionBody, request: Request
) -> dict:
    principal: Principal = request.state.principal
    try:
        return await decide_overtime_request(
            request.app.state,
            request_id,
            body.decision,
            approved_minutes=body.approved_minutes,
            decided_by=principal.user_id,
            decided_by_name=actor_label(principal),
            actor_kind="user",
            family_id=request.state.family_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@messages_router.get("")
async def list_messages(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict:
    rows = await request.app.state.db.fetch_all(
        "SELECT * FROM tv_messages WHERE family_id = ? ORDER BY created_at DESC LIMIT ?",
        (request.state.family_id, limit),
    )
    for r in rows:
        r["tts"] = bool(r["tts"])
    return {"messages": rows}


@messages_router.post("/send", status_code=status.HTTP_201_CREATED, dependencies=[ActiveFamilyDep])
async def send_message(body: SendMessageBody, request: Request) -> dict:
    fam_id = request.state.family_id
    target_dev = (body.device_id or "").strip() or None
    if target_dev:
        dev = await request.app.state.db.fetch_one(
            "SELECT id FROM devices WHERE id = ? AND family_id = ?",
            (target_dev, fam_id),
        )
        if not dev:
            raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")
    principal: Principal = request.state.principal
    raw_sender = (body.sender or "").strip()
    sender_name = actor_label(principal) if raw_sender in ("", "Bố Mẹ") else raw_sender
    return await send_tv_message(
        request.app.state,
        family_id=fam_id,
        text=body.text,
        display_type=body.display_type,
        tts=body.tts,
        duration_sec=body.duration_sec,
        sender=sender_name,
        device_id=target_dev,
        actor_user_id=principal.user_id,
        actor_kind="user",
    )


@messages_router.get("/templates")
async def list_templates(request: Request) -> dict:
    rows = await request.app.state.db.fetch_all(
        "SELECT * FROM message_templates WHERE family_id = ? ORDER BY sort_order, id",
        (request.state.family_id,),
    )
    return {"templates": rows}


@messages_router.post("/templates", status_code=status.HTTP_201_CREATED, dependencies=[ActiveFamilyDep])
async def create_template(body: TemplateCreateBody, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    tid = f"tpl_{uuid.uuid4().hex[:8]}"
    row_max = await db.fetch_one(
        "SELECT COALESCE(MAX(sort_order), 0) AS m FROM message_templates WHERE family_id = ?",
        (fam_id,),
    )
    order = int(row_max["m"]) + 1 if row_max else 1
    await db.execute(
        "INSERT INTO message_templates (id, family_id, emoji, text, sort_order) VALUES (?, ?, ?, ?, ?)",
        (tid, fam_id, body.emoji.strip() or "💬", body.text.strip(), order),
    )
    return {"id": tid, "emoji": body.emoji.strip() or "💬", "text": body.text.strip(), "sort_order": order}


@messages_router.delete("/templates/{template_id}", dependencies=[ActiveFamilyDep])
async def delete_template(template_id: str, request: Request) -> dict:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT id FROM message_templates WHERE id = ? AND family_id = ?",
        (template_id, fam_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy mẫu tin nhắn.")
    await db.execute(
        "DELETE FROM message_templates WHERE id = ? AND family_id = ?",
        (template_id, fam_id),
    )
    return {"ok": True}
