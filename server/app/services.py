from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any

from app.integrations.web_push import notify_web_push
from app.quiz.engine import get_or_create_daily_usage
from app.timeutil import now_iso, now_local, today_str

logger = logging.getLogger(__name__)


def run_in_background(app_state: Any, *jobs: Coroutine[Any, Any, Any]) -> None:
    """Run slow outbound notifications after the response, so the TV never waits for them."""

    async def _run() -> None:
        for res in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(res, Exception):
                logger.warning("Background notification failed: %s", res)

    task = asyncio.create_task(_run())
    # Keep a strong reference: the event loop itself only holds weak ones.
    app_state.background_tasks.add(task)
    task.add_done_callback(app_state.background_tasks.discard)


def notify_parents(app_state: Any, text: str, push_title: str = "", push_body: str = "") -> None:
    """Send a text to Telegram/Zalo (and optionally Web Push) without blocking the caller."""
    jobs: list[Coroutine[Any, Any, Any]] = [
        app_state.telegram.send_message(text),
        app_state.zalo.send_message(text),
    ]
    if push_title:
        jobs.append(notify_web_push(app_state.db, push_title, push_body))
    run_in_background(app_state, *jobs)


async def send_tv_message(
    app_state: Any,
    *,
    text: str,
    display_type: str = "banner",
    tts: bool = True,
    duration_sec: int = 20,
    sender: str = "Bố Mẹ",
) -> dict[str, Any]:
    db = app_state.db
    msg_id = f"msg_{uuid.uuid4().hex[:10]}"
    ts = now_iso(db.settings.timezone)
    dtype = "popup" if display_type == "popup" else "banner"
    dur = 0 if dtype == "popup" else max(5, min(120, int(duration_sec or 20)))

    await db.conn.execute(
        """
        INSERT INTO tv_messages (id, sender, text, display_type, tts, duration_sec, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'sent', ?)
        """,
        (msg_id, sender, text.strip(), dtype, 1 if tts else 0, dur, ts),
    )
    await db.conn.commit()

    payload = {
        "id": msg_id,
        "sender": sender,
        "text": text.strip(),
        "display_type": dtype,
        "tts": bool(tts),
        "duration_sec": dur,
        "status": "sent",
        "acked_by": None,
        "created_at": ts,
        "acked_at": None,
    }
    await app_state.hub.broadcast_to_tv("tv_message", payload)
    await app_state.hub.broadcast_to_parents("tv_message", payload)
    return payload


async def grant_bonus_minutes(
    app_state: Any, child_id: str, minutes: int, *, notify_tv: bool = True
) -> dict[str, Any]:
    """Raise today's quota. Pass notify_tv=False when another TV event already carries the minutes."""
    db = app_state.db
    tz_name = db.settings.timezone
    today = today_str(tz_name)
    now_dt = now_local(tz_name)
    usage = await get_or_create_daily_usage(db, child_id, today)

    # Extend session_expires_at if active or in the past
    current_exp_str = usage.get("session_expires_at")
    base_dt = now_dt
    if current_exp_str:
        try:
            parsed = now_dt.fromisoformat(current_exp_str)
            if parsed > now_dt:
                base_dt = parsed
        except ValueError:
            pass
    new_exp = (base_dt + timedelta(minutes=int(minutes))).isoformat(timespec="seconds")

    await db.conn.execute(
        """
        UPDATE daily_usage
        SET bonus_minutes_granted = bonus_minutes_granted + ?, session_expires_at = ?
        WHERE date_str = ? AND child_id = ?
        """,
        (int(minutes), new_exp, today, child_id),
    )
    await db.conn.commit()
    updated = await get_or_create_daily_usage(db, child_id, today)
    new_bonus = int(updated["bonus_minutes_granted"])

    if notify_tv:
        cmd = {
            "command": "add_minutes",
            "child_id": child_id,
            "minutes": int(minutes),
            "session_expires_at": new_exp,
        }
        await app_state.hub.broadcast_to_tv("control_command", cmd)
    return {"child_id": child_id, "minutes": int(minutes), "bonus_minutes_granted": new_bonus, "session_expires_at": new_exp}


async def decide_overtime_request(
    app_state: Any,
    request_id: str,
    decision: str,
    approved_minutes: int | None = None,
    decided_by: str = "parent_pwa",
) -> dict[str, Any]:
    db = app_state.db
    row = await db.fetch_one(
        """
        SELECT r.*, p.name AS child_name
        FROM overtime_requests r
        LEFT JOIN child_profiles p ON p.id = r.child_id
        WHERE r.id = ?
        """,
        (request_id,),
    )
    if not row:
        raise KeyError("Không tìm thấy yêu cầu xin thêm giờ.")
    if row["status"] != "pending":
        raise ValueError("Yêu cầu này đã được xử lý trước đó.")

    ts = now_iso(db.settings.timezone)
    if decision == "approve":
        mins = int(approved_minutes) if approved_minutes is not None else int(row["requested_minutes"])
        if not (1 <= mins <= 180):
            raise ValueError("Số phút duyệt phải nằm trong khoảng 1 đến 180.")
        status = "approved"
    elif decision == "deny":
        mins = 0
        status = "denied"
    else:
        raise ValueError("Quyết định phải là 'approve' hoặc 'deny'.")

    # Claim the request atomically: two parents tapping "approve" at once must only grant once.
    cur = await db.conn.execute(
        """
        UPDATE overtime_requests
        SET status = ?, approved_minutes = ?, decided_by = ?, decided_at = ?
        WHERE id = ? AND status = 'pending'
        """,
        (status, mins, decided_by, ts, request_id),
    )
    claimed = cur.rowcount == 1
    await cur.close()
    await db.conn.commit()
    if not claimed:
        raise ValueError("Yêu cầu này đã được xử lý trước đó.")
    if status == "approved":
        # The overtime_decided event below carries the minutes; sending add_minutes too
        # would make the TV add them twice.
        await grant_bonus_minutes(app_state, row["child_id"], mins, notify_tv=False)

    payload = {
        "id": request_id,
        "child_id": row["child_id"],
        "child_name": row.get("child_name") or row["child_id"],
        "requested_minutes": int(row["requested_minutes"]),
        "approved_minutes": mins,
        "reason": row["reason"],
        "status": status,
        "decided_by": decided_by,
        "created_at": row["created_at"],
        "decided_at": ts,
    }
    await app_state.hub.broadcast_to_tv("overtime_decided", payload)
    await app_state.hub.broadcast_to_parents("overtime_decided", payload)
    await notify_web_push(
        db,
        "Pipo KidTV",
        f"Đã duyệt +{mins} phút cho {payload['child_name']}" if status == "approved" else f"Đã từ chối yêu cầu của {payload['child_name']}",
    )
    return payload
