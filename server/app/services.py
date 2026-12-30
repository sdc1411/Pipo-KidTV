from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any

from app.audit import write_audit
from app.db.database import OWNER_FAMILY_ID
from app.integrations.web_push import notify_web_push
from app.quiz.engine import compute_daily_limit_min, get_or_create_daily_usage
from app.timeutil import now_iso, now_local, today_str

logger = logging.getLogger(__name__)


async def send_lock_command(
    app_state: Any, *, family_id: str = OWNER_FAMILY_ID, device_id: str | None = None
) -> int:
    hub = app_state.hub
    clean_id = (device_id or "").strip() or None
    if clean_id:
        targets = [clean_id] if hub.device_family_map.get(clean_id) == family_id else []
    else:
        targets = [
            did for did, st in hub.device_states.items() if st.get("family_id") == family_id
        ]
    for tid in targets:
        hub.update_live(
            family_id=family_id,
            device_id=tid,
            mode="lock",
            adult_mode=False,
            adult_expires_at=None,
        )
    sent = await hub.broadcast_to_tv(
        "control_command",
        {"command": "lock"},
        family_id=family_id,
        device_id=clean_id,
    )
    await hub.broadcast_to_parents(
        "live_update",
        hub.snapshot_live(family_id=family_id, device_id=clean_id),
        family_id=family_id,
    )
    return sent


async def send_adult_mode_command(
    app_state: Any,
    enabled: bool,
    duration_min: int | None = 120,
    *,
    family_id: str = OWNER_FAMILY_ID,
    device_id: str | None = None,
) -> dict[str, Any]:
    hub = app_state.hub
    tz = app_state.db.settings.timezone
    clean_id = (device_id or "").strip() or None
    exp = None
    if enabled and duration_min:
        exp = (now_local(tz) + timedelta(minutes=duration_min)).isoformat(timespec="seconds")
    if clean_id:
        targets = [clean_id] if hub.device_family_map.get(clean_id) == family_id else []
    else:
        targets = [
            did for did, st in hub.device_states.items() if st.get("family_id") == family_id
        ]
    for tid in targets:
        hub.update_live(
            family_id=family_id,
            device_id=tid,
            mode="adult" if enabled else "lock",
            adult_mode=enabled,
            adult_expires_at=exp,
        )
    adult_payload = {
        "command": "adult_mode",
        "enabled": enabled,
        "duration_min": duration_min,
        "expires_at": exp,
    }
    await hub.broadcast_to_tv(
        "control_command",
        adult_payload,
        family_id=family_id,
        device_id=clean_id,
    )
    await hub.broadcast_to_parents(
        "live_update",
        hub.snapshot_live(family_id=family_id, device_id=clean_id),
        family_id=family_id,
    )
    return {"ok": True, "adult_mode": enabled, "expires_at": exp, "device_id": clean_id}


async def send_standby_command(
    app_state: Any, *, family_id: str = OWNER_FAMILY_ID, device_id: str | None = None
) -> int:
    hub = app_state.hub
    clean_id = (device_id or "").strip() or None
    if clean_id:
        targets = [clean_id] if hub.device_family_map.get(clean_id) == family_id else []
    else:
        targets = [
            did for did, st in hub.device_states.items() if st.get("family_id") == family_id
        ]
    for tid in targets:
        hub.update_live(
            family_id=family_id,
            device_id=tid,
            mode="timeout",
            adult_mode=False,
            adult_expires_at=None,
        )
    sent = await hub.broadcast_to_tv(
        "control_command",
        {"command": "standby"},
        family_id=family_id,
        device_id=clean_id,
    )
    await hub.broadcast_to_parents(
        "live_update",
        hub.snapshot_live(family_id=family_id, device_id=clean_id),
        family_id=family_id,
    )
    return sent


async def redeem_child_stars(
    app_state: Any,
    child_id: str,
    *,
    family_id: str | None = None,
    notify_tv: bool = True,
) -> dict[str, Any]:
    db = app_state.db
    if family_id:
        profile = await db.fetch_one(
            "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (child_id, family_id),
        )
    else:
        profile = await db.fetch_one(
            "SELECT * FROM child_profiles WHERE id = ? AND archived = 0", (child_id,)
        )
    if not profile:
        raise KeyError("Không tìm thấy hồ sơ bé.")

    fam_id = str(profile.get("family_id") or family_id or OWNER_FAMILY_ID)
    target = int(profile["star_reward_target"])
    reward_min = int(profile["star_reward_min"])

    cur = await db.conn.execute(
        """
        UPDATE child_profiles
        SET stars = stars - ?
        WHERE id = ? AND family_id = ? AND archived = 0 AND stars >= ?
        """,
        (target, child_id, fam_id, target),
    )
    claimed = cur.rowcount == 1
    await cur.close()
    await db.conn.commit()
    if not claimed:
        raise ValueError(f"Bé cần ít nhất {target} sao để đổi +{reward_min} phút thưởng.")

    updated = await db.fetch_one("SELECT stars FROM child_profiles WHERE id = ?", (child_id,))
    remaining_stars = int(updated["stars"]) if updated else 0
    ts = now_iso(db.settings.timezone)
    await db.conn.execute(
        """
        INSERT INTO star_transactions (id, family_id, child_id, delta, balance_after, source, reason, ref_id, created_at)
        VALUES (?, ?, ?, ?, ?, 'redeem', ?, '', ?)
        """,
        (
            f"stx_{uuid.uuid4().hex[:12]}",
            fam_id,
            child_id,
            -target,
            remaining_stars,
            f"Đổi +{reward_min} phút xem TV",
            ts,
        ),
    )
    await db.conn.commit()
    bonus = await grant_bonus_minutes(
        app_state, child_id, reward_min, family_id=fam_id, notify_tv=notify_tv
    )
    return {
        "ok": True,
        "child_name": profile["name"],
        "stars_spent": target,
        "remaining_stars": remaining_stars,
        "granted_seconds": reward_min * 60,
        **bonus,
    }


async def redeem_reward_item(
    app_state: Any,
    child_id: str,
    reward_id: str,
    *,
    family_id: str | None = None,
    device_id: str = "",
) -> dict[str, Any]:
    db = app_state.db
    if family_id:
        profile = await db.fetch_one(
            "SELECT * FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (child_id, family_id),
        )
    else:
        profile = await db.fetch_one(
            "SELECT * FROM child_profiles WHERE id = ? AND archived = 0", (child_id,)
        )
    if not profile:
        raise KeyError("Không tìm thấy hồ sơ bé.")

    fam_id = str(profile.get("family_id") or family_id or OWNER_FAMILY_ID)
    reward = await db.fetch_one(
        "SELECT * FROM reward_items WHERE id = ? AND family_id = ? AND enabled = 1",
        (reward_id, fam_id),
    )
    if not reward:
        raise KeyError("Không tìm thấy món quà hoặc quà đã tạm ẩn.")
    if reward["child_id"] and reward["child_id"] != child_id:
        raise ValueError("Món quà này không dành cho bé hiện tại.")

    cost = int(reward["star_cost"])
    cur = await db.conn.execute(
        """
        UPDATE child_profiles
        SET stars = stars - ?
        WHERE id = ? AND family_id = ? AND archived = 0 AND stars >= ?
        """,
        (cost, child_id, fam_id, cost),
    )
    claimed = cur.rowcount == 1
    await cur.close()
    if not claimed:
        await db.conn.commit()
        raise ValueError(f"Bé cần ít nhất {cost} sao để đổi \"{reward['title']}\".")

    updated = await db.fetch_one("SELECT stars FROM child_profiles WHERE id = ?", (child_id,))
    remaining_stars = int(updated["stars"]) if updated else 0
    ts = now_iso(db.settings.timezone)
    rd_id = f"rd_{uuid.uuid4().hex[:10]}"
    rtype = str(reward["reward_type"])
    mins = int(reward["minutes_value"] or 0) if rtype == "tv_minutes" else 0
    status_val = "fulfilled" if rtype == "tv_minutes" else "pending"
    decided_by = "auto_system" if rtype == "tv_minutes" else None
    decided_at = ts if rtype == "tv_minutes" else None

    await db.conn.execute(
        """
        INSERT INTO reward_redemptions (
            id, family_id, child_id, reward_id, device_id, reward_title, reward_icon,
            reward_type, star_cost, minutes_value, status, decided_by, created_at, decided_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rd_id,
            fam_id,
            child_id,
            reward_id,
            (device_id or "").strip(),
            reward["title"],
            reward["icon"],
            rtype,
            cost,
            mins,
            status_val,
            decided_by,
            ts,
            decided_at,
        ),
    )
    await db.conn.execute(
        """
        INSERT INTO star_transactions (id, family_id, child_id, delta, balance_after, source, reason, ref_id, created_at)
        VALUES (?, ?, ?, ?, ?, 'redeem', ?, ?, ?)
        """,
        (
            f"stx_{uuid.uuid4().hex[:12]}",
            fam_id,
            child_id,
            -cost,
            remaining_stars,
            f"Đổi quà: {reward['title']}",
            rd_id,
            ts,
        ),
    )
    await db.conn.commit()

    granted_seconds = 0
    session_expires_at = None
    if rtype == "tv_minutes" and mins > 0:
        bonus = await grant_bonus_minutes(
            app_state, child_id, mins, family_id=fam_id, notify_tv=True
        )
        granted_seconds = mins * 60
        session_expires_at = bonus.get("session_expires_at")

    return {
        "ok": True,
        "id": rd_id,
        "child_id": child_id,
        "child_name": profile["name"],
        "reward_id": reward_id,
        "reward_title": reward["title"],
        "reward_icon": reward["icon"],
        "reward_type": rtype,
        "star_cost": cost,
        "minutes_value": mins,
        "status": status_val,
        "remaining_stars": remaining_stars,
        "granted_seconds": granted_seconds,
        "session_expires_at": session_expires_at,
        "created_at": ts,
    }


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


def notify_parents(
    app_state: Any,
    text: str,
    push_title: str = "",
    push_body: str = "",
    *,
    family_id: str = OWNER_FAMILY_ID,
) -> None:
    """Send a text to the family's Telegram/Zalo bots and Web Push without blocking."""
    jobs: list[Coroutine[Any, Any, Any]] = [
        app_state.bot_manager.send_message(family_id, text)
    ]
    if push_title:
        jobs.append(notify_web_push(app_state.db, push_title, push_body, family_id=family_id))
    run_in_background(app_state, *jobs)


def _default_actor_name(decided_by: str, decided_by_name: str) -> str:
    clean = (decided_by_name or "").strip()
    if clean:
        return clean
    low = (decided_by or "").lower()
    if "telegram" in low:
        return "Telegram Bot"
    if "zalo" in low:
        return "Zalo Bot"
    return decided_by


async def send_tv_message(
    app_state: Any,
    *,
    family_id: str = OWNER_FAMILY_ID,
    text: str,
    display_type: str = "banner",
    tts: bool = True,
    duration_sec: int = 20,
    sender: str = "Bố Mẹ",
    device_id: str | None = None,
    actor_user_id: str = "",
    actor_kind: str = "user",
) -> dict[str, Any]:
    db = app_state.db
    msg_id = f"msg_{uuid.uuid4().hex[:10]}"
    ts = now_iso(db.settings.timezone)
    dtype = "popup" if display_type == "popup" else "banner"
    dur = 0 if dtype == "popup" else max(5, min(120, int(duration_sec or 20)))
    target_dev = (device_id or "").strip()

    await db.conn.execute(
        """
        INSERT INTO tv_messages (id, family_id, sender, device_id, text, display_type, tts, duration_sec, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'sent', ?)
        """,
        (msg_id, family_id, sender, target_dev, text.strip(), dtype, 1 if tts else 0, dur, ts),
    )
    await write_audit(
        db,
        family_id=family_id,
        category="message",
        action="send",
        summary=f"{sender} gửi tin nhắn TV: \"{text.strip()}\"",
        actor_user_id=actor_user_id,
        actor_name=sender,
        actor_kind=actor_kind,
        target_type="tv_message",
        target_id=msg_id,
        meta={"display_type": dtype, "device_id": target_dev},
        commit=False,
    )
    await db.conn.commit()

    payload = {
        "id": msg_id,
        "sender": sender,
        "device_id": target_dev,
        "text": text.strip(),
        "display_type": dtype,
        "tts": bool(tts),
        "duration_sec": dur,
        "status": "sent",
        "acked_by": None,
        "created_at": ts,
        "acked_at": None,
    }
    await app_state.hub.broadcast_to_tv(
        "tv_message", payload, family_id=family_id, device_id=target_dev or None
    )
    await app_state.hub.broadcast_to_parents("tv_message", payload, family_id=family_id)
    return payload


async def grant_bonus_minutes(
    app_state: Any,
    child_id: str,
    minutes: int,
    *,
    family_id: str = OWNER_FAMILY_ID,
    notify_tv: bool = True,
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
        await app_state.hub.broadcast_to_tv("control_command", cmd, family_id=family_id)
    return {"child_id": child_id, "minutes": int(minutes), "bonus_minutes_granted": new_bonus, "session_expires_at": new_exp}


async def decide_overtime_request(
    app_state: Any,
    request_id: str,
    decision: str,
    approved_minutes: int | None = None,
    decided_by: str = "parent_pwa",
    *,
    family_id: str | None = None,
    decided_by_name: str = "",
    actor_kind: str = "user",
) -> dict[str, Any]:
    db = app_state.db
    if family_id:
        row = await db.fetch_one(
            """
            SELECT r.*, p.name AS child_name
            FROM overtime_requests r
            LEFT JOIN child_profiles p ON p.id = r.child_id
            WHERE r.id = ? AND r.family_id = ?
            """,
            (request_id, family_id),
        )
    else:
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

    fam_id = str(row.get("family_id") or family_id or OWNER_FAMILY_ID)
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
    actor_name = _default_actor_name(decided_by, decided_by_name)
    cur = await db.conn.execute(
        """
        UPDATE overtime_requests
        SET status = ?, approved_minutes = ?, decided_by = ?, decided_by_name = ?, decided_at = ?
        WHERE id = ? AND family_id = ? AND status = 'pending'
        """,
        (status, mins, decided_by, actor_name, ts, request_id, fam_id),
    )
    claimed = cur.rowcount == 1
    await cur.close()
    await db.conn.commit()
    if not claimed:
        raise ValueError("Yêu cầu này đã được xử lý trước đó.")
    if status == "approved":
        # The overtime_decided event below carries the minutes; sending add_minutes too
        # would make the TV add them twice.
        await grant_bonus_minutes(app_state, row["child_id"], mins, family_id=fam_id, notify_tv=False)

    child_label = row.get("child_name") or row["child_id"]
    await write_audit(
        db,
        family_id=fam_id,
        category="overtime",
        action=status,
        summary=(
            f"{actor_name} duyệt xin thêm +{mins} phút cho {child_label}"
            if status == "approved"
            else f"{actor_name} từ chối xin thêm giờ của {child_label}"
        ),
        actor_user_id=decided_by if actor_kind == "user" else "",
        actor_name=actor_name,
        actor_kind=actor_kind,
        target_type="overtime_request",
        target_id=request_id,
        meta={"child_id": row["child_id"], "approved_minutes": mins},
    )

    payload = {
        "id": request_id,
        "child_id": row["child_id"],
        "child_name": child_label,
        "requested_minutes": int(row["requested_minutes"]),
        "approved_minutes": mins,
        "reason": row["reason"],
        "status": status,
        "decided_by": decided_by,
        "decided_by_name": actor_name,
        "created_at": row["created_at"],
        "decided_at": ts,
    }
    await app_state.hub.broadcast_to_tv("overtime_decided", payload, family_id=fam_id)
    await app_state.hub.broadcast_to_parents("overtime_decided", payload, family_id=fam_id)
    await notify_web_push(
        db,
        "Pipo KidTV",
        f"Đã duyệt +{mins} phút cho {payload['child_name']}" if status == "approved" else f"Đã từ chối yêu cầu của {payload['child_name']}",
        family_id=fam_id,
    )
    return payload


async def decide_reward_redemption(
    app_state: Any,
    redemption_id: str,
    decision: str,
    *,
    family_id: str | None = None,
    decided_by: str = "parent_pwa",
    decided_by_name: str = "",
    actor_kind: str = "user",
) -> dict[str, Any]:
    if decision not in ("fulfill", "reject"):
        raise ValueError("Quyết định phải là 'fulfill' hoặc 'reject'.")
    db = app_state.db
    if family_id:
        row = await db.fetch_one(
            """
            SELECT r.*, p.name AS child_name
            FROM reward_redemptions r
            LEFT JOIN child_profiles p ON p.id = r.child_id
            WHERE r.id = ? AND r.family_id = ?
            """,
            (redemption_id, family_id),
        )
    else:
        row = await db.fetch_one(
            """
            SELECT r.*, p.name AS child_name
            FROM reward_redemptions r
            LEFT JOIN child_profiles p ON p.id = r.child_id
            WHERE r.id = ?
            """,
            (redemption_id,),
        )
    if not row:
        raise KeyError("Không tìm thấy yêu cầu đổi quà.")
    if row["status"] != "pending":
        raise ValueError("Yêu cầu này đã được xử lý trước đó.")

    fam_id = str(row.get("family_id") or family_id or OWNER_FAMILY_ID)
    next_status = "fulfilled" if decision == "fulfill" else "rejected"
    ts = now_iso(db.settings.timezone)
    actor_name = _default_actor_name(decided_by, decided_by_name)
    actor_uid = decided_by if actor_kind == "user" else ""
    cur = await db.conn.execute(
        """
        UPDATE reward_redemptions
        SET status = ?, decided_by = ?, decided_by_name = ?, decided_at = ?
        WHERE id = ? AND family_id = ? AND status = 'pending'
        """,
        (next_status, decided_by, actor_name, ts, redemption_id, fam_id),
    )
    claimed = cur.rowcount == 1
    await cur.close()
    if not claimed:
        await db.conn.commit()
        raise ValueError("Yêu cầu này đã được xử lý trước đó.")

    refunded_stars = 0
    if next_status == "rejected":
        cost = int(row["star_cost"])
        refunded_stars = cost
        await db.conn.execute(
            "UPDATE child_profiles SET stars = stars + ? WHERE id = ? AND family_id = ?",
            (cost, row["child_id"], fam_id),
        )
        updated = await db.fetch_one("SELECT stars FROM child_profiles WHERE id = ?", (row["child_id"],))
        bal = int(updated["stars"]) if updated else cost
        await db.conn.execute(
            """
            INSERT INTO star_transactions (
                id, family_id, child_id, delta, balance_after, source, reason, ref_id,
                actor_user_id, actor_name, created_at
            )
            VALUES (?, ?, ?, ?, ?, 'refund', ?, ?, ?, ?, ?)
            """,
            (
                f"stx_{uuid.uuid4().hex[:12]}",
                fam_id,
                row["child_id"],
                cost,
                bal,
                f"Hoàn sao do hủy đổi: {row['reward_title']}",
                redemption_id,
                actor_uid,
                actor_name,
                ts,
            ),
        )
    child_label = row.get("child_name") or row["child_id"]
    await write_audit(
        db,
        family_id=fam_id,
        category="reward",
        action=next_status,
        summary=(
            f"{actor_name} xác nhận trao {row['reward_title']} ({row['star_cost']} ⭐) cho {child_label}"
            if next_status == "fulfilled"
            else f"{actor_name} từ chối đổi quà {row['reward_title']} và hoàn {refunded_stars} ⭐ cho {child_label}"
        ),
        actor_user_id=actor_uid,
        actor_name=actor_name,
        actor_kind=actor_kind,
        target_type="reward_redemption",
        target_id=redemption_id,
        meta={"child_id": row["child_id"], "refunded_stars": refunded_stars},
        commit=False,
    )
    await db.conn.commit()

    payload = {
        "ok": True,
        "id": redemption_id,
        "child_id": row["child_id"],
        "child_name": child_label,
        "reward_title": row["reward_title"],
        "reward_icon": row["reward_icon"],
        "star_cost": int(row["star_cost"]),
        "status": next_status,
        "refunded_stars": refunded_stars,
        "decided_by": decided_by,
        "decided_by_name": actor_name,
        "decided_at": ts,
    }
    await app_state.hub.broadcast_to_tv("reward_decided", payload, family_id=fam_id)
    await app_state.hub.broadcast_to_parents("reward_decided", payload, family_id=fam_id)
    await app_state.hub.broadcast_to_tv("config_updated", {"scope": "rewards"}, family_id=fam_id)
    await app_state.hub.broadcast_to_parents("config_updated", {"scope": "rewards"}, family_id=fam_id)
    push_body = (
        f"Đã trao {payload['reward_icon']} {payload['reward_title']} cho {payload['child_name']}"
        if next_status == "fulfilled"
        else f"Đã hủy đổi {payload['reward_title']} và hoàn {refunded_stars} ⭐ cho {payload['child_name']}"
    )
    await notify_web_push(db, "Pipo KidTV — Đổi quà", push_body, family_id=fam_id)
    return payload


async def list_pending_redemptions(db: Any, *, family_id: str = OWNER_FAMILY_ID) -> list[dict[str, Any]]:
    return await db.fetch_all(
        """
        SELECT r.*, p.name AS child_name
        FROM reward_redemptions r
        LEFT JOIN child_profiles p ON p.id = r.child_id
        WHERE r.family_id = ? AND r.status = 'pending'
        ORDER BY r.created_at ASC, r.rowid ASC
        """,
        (family_id,),
    )


def format_pending_redemptions_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "🎁 Hiện không có yêu cầu đổi quà nào đang chờ trao."
    lines = ["🎁 DANH SÁCH ĐỔI QUÀ ĐANG CHỜ TRAO:"]
    for idx, r in enumerate(rows, start=1):
        lines.append(
            f"{idx}. {r.get('child_name') or r['child_id']} · {r.get('reward_icon') or '🎁'} "
            f"{r['reward_title']} ({r['star_cost']} ⭐) · mã {r['id']}"
        )
    lines.append("💡 Trả lời nhanh: /trao <số> hoặc /huyqua <số> (vd: /trao 1)")
    return "\n".join(lines)


async def resolve_pending_redemption_id(
    db: Any, raw_arg: str, *, family_id: str = OWNER_FAMILY_ID
) -> tuple[str | None, str]:
    """Resolve an explicit rd_xxx id, a 1-based queue index, or empty arg (when exactly 1 pending)."""
    arg = (raw_arg or "").strip()
    if arg:
        tok = arg.split()[0]
        if tok.isdigit():
            rows = await list_pending_redemptions(db, family_id=family_id)
            idx = int(tok)
            if 1 <= idx <= len(rows):
                return str(rows[idx - 1]["id"]), ""
            return None, format_pending_redemptions_text(rows)
        return tok, ""

    rows = await list_pending_redemptions(db, family_id=family_id)
    if len(rows) == 1:
        return str(rows[0]["id"]), ""
    if len(rows) == 0:
        return None, "🎁 Hiện không có yêu cầu đổi quà nào đang chờ trao."
    return None, (
        "Có nhiều yêu cầu đang chờ, vui lòng chọn số thứ tự:\n"
        + format_pending_redemptions_text(rows)
    )


async def build_daily_report_text(
    db: Any, date_s: str | None = None, *, family_id: str = OWNER_FAMILY_ID
) -> str:
    tz_name = db.settings.timezone
    d = date_s or today_str(tz_name)
    profiles = await db.fetch_all(
        "SELECT * FROM child_profiles WHERE family_id = ? AND archived = 0 ORDER BY sort_order, created_at",
        (family_id,),
    )
    lines = [f"📊 TỔNG KẾT PIPO KIDTV ({d})"]
    if not profiles:
        lines.append("• Chưa có hồ sơ bé nào.")
        return "\n".join(lines)

    day_start = f"{d}T00:00:00"
    day_end = f"{d}T23:59:59"
    for p in profiles:
        usage = await get_or_create_daily_usage(db, p["id"], d)
        used_min = int(usage["used_seconds"]) // 60
        limit_min = compute_daily_limit_min(p, usage, tz_name)
        att = await db.fetch_one(
            """
            SELECT COUNT(*) AS total, SUM(is_correct) AS correct
            FROM quiz_attempts
            WHERE child_id = ? AND created_at >= ? AND created_at <= ?
            """,
            (p["id"], day_start, day_end),
        )
        total_q = int(att["total"] or 0) if att else 0
        correct_q = int(att["correct"] or 0) if att else 0
        acc = round((correct_q / total_q) * 100) if total_q > 0 else 0

        top_app = await db.fetch_one(
            """
            SELECT app_label, used_seconds
            FROM daily_app_usage
            WHERE date_str = ? AND child_id = ?
            ORDER BY used_seconds DESC
            LIMIT 1
            """,
            (d, p["id"]),
        )
        weak = await db.fetch_one(
            """
            SELECT topic, SUM(CASE WHEN is_correct = 0 THEN 1 ELSE 0 END) AS wrong
            FROM quiz_attempts
            WHERE child_id = ? AND created_at >= ? AND created_at <= ? AND topic != ''
            GROUP BY topic
            HAVING wrong > 0
            ORDER BY wrong DESC
            LIMIT 1
            """,
            (p["id"], day_start, day_end),
        )

        parts = [f"• {p['avatar']} {p['name']}: xem {used_min}/{limit_min}p"]
        if total_q > 0:
            parts.append(f"làm bài {correct_q}/{total_q} đúng ({acc}%)")
        else:
            parts.append("chưa làm bài hôm nay")
        if top_app and int(top_app["used_seconds"]) >= 60:
            parts.append(f"app nhiều nhất: {top_app['app_label']} ({int(top_app['used_seconds']) // 60}p)")
        if weak:
            parts.append(f"hay sai: {weak['topic']}")
        lines.append(" · ".join(parts))

    return "\n".join(lines)
