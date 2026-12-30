from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.audit import actor_label, audit_from_principal
from app.quiz.badges import compute_badges_for_children
from app.security import ActiveFamilyDep, ParentDep, Principal
from app.services import decide_reward_redemption
from app.timeutil import now_iso

rewards_router = APIRouter(prefix="/api/rewards", tags=["rewards"], dependencies=[ParentDep])


class RewardItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    icon: str = Field(default="🎁", max_length=8)
    description: str = Field(default="", max_length=160)
    star_cost: int = Field(ge=1, le=10000)
    reward_type: Literal["physical", "tv_minutes"] = "physical"
    minutes_value: int = Field(default=0, ge=0, le=240)
    child_id: str = Field(default="", max_length=64)
    enabled: bool = True


class RewardItemPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=8)
    description: str | None = Field(default=None, max_length=160)
    star_cost: int | None = Field(default=None, ge=1, le=10000)
    reward_type: Literal["physical", "tv_minutes"] | None = None
    minutes_value: int | None = Field(default=None, ge=0, le=240)
    child_id: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class RedemptionDecideBody(BaseModel):
    decision: Literal["fulfill", "reject"]


class StarAdjustBody(BaseModel):
    child_id: str
    delta: int = Field(ge=-1000, le=1000)
    reason: str = Field(default="", max_length=160)


def _serialize_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "icon": row["icon"],
        "description": row.get("description") or "",
        "star_cost": int(row["star_cost"]),
        "reward_type": row["reward_type"],
        "minutes_value": int(row.get("minutes_value") or 0),
        "child_id": row.get("child_id") or "",
        "enabled": bool(row["enabled"]),
        "sort_order": int(row.get("sort_order") or 0),
        "created_by": row.get("created_by") or "",
        "created_by_name": row.get("created_by_name") or "",
        "created_at": row["created_at"],
    }


async def _notify_rewards_changed(request: Request) -> None:
    fam_id = request.state.family_id
    await request.app.state.hub.broadcast_to_tv(
        "config_updated", {"scope": "rewards"}, family_id=fam_id
    )
    await request.app.state.hub.broadcast_to_parents(
        "config_updated", {"scope": "rewards"}, family_id=fam_id
    )


@rewards_router.get("/overview")
async def rewards_overview(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    fam_id = request.state.family_id
    items_rows = await db.fetch_all(
        "SELECT * FROM reward_items WHERE family_id = ? ORDER BY sort_order ASC, created_at ASC",
        (fam_id,),
    )
    items = [_serialize_item(r) for r in items_rows]

    redemptions = await db.fetch_all(
        """
        SELECT r.*, p.name AS child_name, p.avatar AS child_avatar, p.avatar_url AS child_avatar_url,
               COALESCE(d.name, '') AS device_name
        FROM reward_redemptions r
        LEFT JOIN child_profiles p ON p.id = r.child_id
        LEFT JOIN devices d ON d.id = r.device_id
        WHERE r.family_id = ?
        ORDER BY CASE WHEN r.status = 'pending' THEN 0 ELSE 1 END, r.created_at DESC
        LIMIT 50
        """,
        (fam_id,),
    )

    profiles = await db.fetch_all(
        "SELECT id, name, avatar, avatar_url, grade, color, bg_soft, stars, streak "
        "FROM child_profiles WHERE family_id = ? AND archived = 0 ORDER BY sort_order, created_at",
        (fam_id,),
    )
    tx_agg_rows = await db.fetch_all(
        """
        SELECT child_id,
               SUM(CASE WHEN delta > 0 AND source IN ('quiz', 'manual') THEN delta ELSE 0 END) AS total_earned,
               SUM(CASE WHEN source = 'redeem' THEN -delta ELSE 0 END) AS raw_spent,
               SUM(CASE WHEN source = 'refund' THEN delta ELSE 0 END) AS total_refund
        FROM star_transactions
        WHERE family_id = ?
        GROUP BY child_id
        """,
        (fam_id,),
    )
    tx_by_child = {r["child_id"]: r for r in tx_agg_rows}
    pending_rows = await db.fetch_all(
        "SELECT child_id, COUNT(*) AS cnt FROM reward_redemptions WHERE family_id = ? AND status = 'pending' GROUP BY child_id",
        (fam_id,),
    )
    pending_by_child = {r["child_id"]: int(r["cnt"]) for r in pending_rows}

    earned_by_child: dict[str, int] = {}
    spent_by_child: dict[str, int] = {}
    for p in profiles:
        agg = tx_by_child.get(p["id"], {})
        cur_stars = int(p["stars"])
        total_spent = max(0, int(agg.get("raw_spent") or 0) - int(agg.get("total_refund") or 0))
        total_earned = max(int(agg.get("total_earned") or 0), cur_stars + total_spent)
        earned_by_child[p["id"]] = total_earned
        spent_by_child[p["id"]] = total_spent

    badges_by_child = await compute_badges_for_children(db, profiles, earned_by_child)

    star_stats = []
    for p in profiles:
        b_list = badges_by_child.get(p["id"], [])
        star_stats.append(
            {
                "child_id": p["id"],
                "name": p["name"],
                "avatar": p["avatar"],
                "avatar_url": p.get("avatar_url") or "",
                "grade": p["grade"],
                "color": p["color"],
                "bg_soft": p["bg_soft"],
                "stars": int(p["stars"]),
                "streak": int(p["streak"]),
                "total_earned": earned_by_child[p["id"]],
                "total_spent": spent_by_child[p["id"]],
                "pending_count": pending_by_child.get(p["id"], 0),
                "badges": b_list,
                "badges_unlocked": sum(1 for b in b_list if b["unlocked"]),
            }
        )

    transactions = await db.fetch_all(
        """
        SELECT t.*, p.name AS child_name, p.avatar AS child_avatar, p.avatar_url AS child_avatar_url
        FROM star_transactions t
        LEFT JOIN child_profiles p ON p.id = t.child_id
        WHERE t.family_id = ?
        ORDER BY t.created_at DESC, t.rowid DESC
        LIMIT 30
        """,
        (fam_id,),
    )

    return {
        "items": items,
        "redemptions": redemptions,
        "star_stats": star_stats,
        "transactions": transactions,
    }


@rewards_router.post("/items", status_code=status.HTTP_201_CREATED, dependencies=[ActiveFamilyDep])
async def create_reward_item(body: RewardItemCreate, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    fam_id = request.state.family_id
    target_child = body.child_id.strip()
    if target_child:
        c = await db.fetch_one(
            "SELECT id FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (target_child, fam_id),
        )
        if not c:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    rid = f"rw_{uuid.uuid4().hex[:8]}"
    ts = now_iso(db.settings.timezone)
    mins = body.minutes_value if body.reward_type == "tv_minutes" else 0
    if body.reward_type == "tv_minutes" and mins < 1:
        raise HTTPException(status_code=400, detail="Quà cộng phút TV phải có số phút lớn hơn 0.")
    cnt_row = await db.fetch_one(
        "SELECT COALESCE(MAX(sort_order), -1) AS m FROM reward_items WHERE family_id = ?",
        (fam_id,),
    )
    next_sort = int(cnt_row["m"]) + 1 if cnt_row else 0
    principal: Principal = request.state.principal
    creator_name = actor_label(principal)
    await db.execute(
        """
        INSERT INTO reward_items (
            id, family_id, title, icon, description, star_cost, reward_type,
            minutes_value, child_id, enabled, sort_order, created_by, created_by_name, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rid,
            fam_id,
            body.title.strip(),
            body.icon.strip() or "🎁",
            body.description.strip(),
            body.star_cost,
            body.reward_type,
            mins,
            target_child,
            1 if body.enabled else 0,
            next_sort,
            principal.user_id,
            creator_name,
            ts,
        ),
    )
    await audit_from_principal(
        db,
        principal,
        category="reward",
        action="create_item",
        summary=f"{creator_name} tạo món quà mới: {body.title.strip()} ({body.star_cost} ⭐)",
        target_type="reward_item",
        target_id=rid,
        meta={"star_cost": body.star_cost, "reward_type": body.reward_type},
    )
    await _notify_rewards_changed(request)
    row = await db.fetch_one(
        "SELECT * FROM reward_items WHERE id = ? AND family_id = ?", (rid, fam_id)
    )
    assert row is not None
    return _serialize_item(row)


@rewards_router.patch("/items/{item_id}", dependencies=[ActiveFamilyDep])
async def update_reward_item(item_id: str, body: RewardItemPatch, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT * FROM reward_items WHERE id = ? AND family_id = ?", (item_id, fam_id)
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy món quà.")

    data = body.model_dump(exclude_unset=True)
    if "title" in data and data["title"] is not None:
        data["title"] = data["title"].strip()
    if "icon" in data and data["icon"] is not None:
        data["icon"] = data["icon"].strip() or "🎁"
    if "description" in data and data["description"] is not None:
        data["description"] = data["description"].strip()
    if "child_id" in data and data["child_id"] is not None:
        cid = data["child_id"].strip()
        if cid:
            c = await db.fetch_one(
                "SELECT id FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
                (cid, fam_id),
            )
            if not c:
                raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
        data["child_id"] = cid
    if "enabled" in data and data["enabled"] is not None:
        data["enabled"] = 1 if data["enabled"] else 0

    next_type = data.get("reward_type", existing["reward_type"])
    if next_type == "physical":
        data["minutes_value"] = 0
    elif int(data.get("minutes_value", existing["minutes_value"] or 0)) < 1:
        raise HTTPException(status_code=400, detail="Quà cộng phút TV phải có số phút lớn hơn 0.")

    if data:
        set_clause = ", ".join(f"{k} = ?" for k in data)
        await db.execute(
            f"UPDATE reward_items SET {set_clause} WHERE id = ? AND family_id = ?",
            (*data.values(), item_id, fam_id),
        )
        principal: Principal = request.state.principal
        await audit_from_principal(
            db,
            principal,
            category="reward",
            action="update_item",
            summary=f"{actor_label(principal)} cập nhật món quà: {data.get('title') or existing['title']}",
            target_type="reward_item",
            target_id=item_id,
        )
        await _notify_rewards_changed(request)
    row = await db.fetch_one(
        "SELECT * FROM reward_items WHERE id = ? AND family_id = ?", (item_id, fam_id)
    )
    assert row is not None
    return _serialize_item(row)


@rewards_router.delete("/items/{item_id}", dependencies=[ActiveFamilyDep])
async def delete_reward_item(item_id: str, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    fam_id = request.state.family_id
    existing = await db.fetch_one(
        "SELECT id, title FROM reward_items WHERE id = ? AND family_id = ?", (item_id, fam_id)
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy món quà.")
    await db.execute("DELETE FROM reward_items WHERE id = ? AND family_id = ?", (item_id, fam_id))
    principal: Principal = request.state.principal
    await audit_from_principal(
        db,
        principal,
        category="reward",
        action="delete_item",
        summary=f"{actor_label(principal)} xóa món quà: {existing['title']}",
        target_type="reward_item",
        target_id=item_id,
    )
    await _notify_rewards_changed(request)
    return {"ok": True}


@rewards_router.post("/redemptions/{redemption_id}/decide", dependencies=[ActiveFamilyDep])
async def decide_redemption(
    redemption_id: str, body: RedemptionDecideBody, request: Request
) -> dict[str, Any]:
    principal: Principal = request.state.principal
    try:
        return await decide_reward_redemption(
            request.app.state,
            redemption_id,
            body.decision,
            family_id=request.state.family_id,
            decided_by=principal.user_id,
            decided_by_name=actor_label(principal),
            actor_kind="user",
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@rewards_router.post("/stars/adjust", dependencies=[ActiveFamilyDep])
async def adjust_child_stars(body: StarAdjustBody, request: Request) -> dict[str, Any]:
    if body.delta == 0:
        raise HTTPException(status_code=400, detail="Số sao điều chỉnh phải khác 0.")
    db = request.app.state.db
    fam_id = request.state.family_id
    profile = await db.fetch_one(
        "SELECT id, name, stars FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
        (body.child_id, fam_id),
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")

    ts = now_iso(db.settings.timezone)
    principal: Principal = request.state.principal
    aname = actor_label(principal)
    reason = body.reason.strip() or (f"{aname} thưởng sao" if body.delta > 0 else f"{aname} trừ sao")

    # Only write over the balance that was read; retry if a quiz or a redemption changed it.
    for _ in range(10):
        old_stars = int(profile["stars"])
        new_stars = max(0, old_stars + body.delta)
        actual_delta = new_stars - old_stars
        cur = await db.conn.execute(
            "UPDATE child_profiles SET stars = ? WHERE id = ? AND family_id = ? AND stars = ?",
            (new_stars, body.child_id, fam_id, old_stars),
        )
        updated = cur.rowcount == 1
        await cur.close()
        if updated:
            break
        profile = await db.fetch_one(
            "SELECT id, name, stars FROM child_profiles WHERE id = ? AND family_id = ? AND archived = 0",
            (body.child_id, fam_id),
        )
        if not profile:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé.")
    else:
        raise HTTPException(status_code=409, detail="Số sao vừa thay đổi. Vui lòng thử lại.")
    await db.conn.execute(
        """
        INSERT INTO star_transactions (
            id, family_id, child_id, delta, balance_after, source, reason, ref_id,
            actor_user_id, actor_name, created_at
        )
        VALUES (?, ?, ?, ?, ?, 'manual', ?, '', ?, ?, ?)
        """,
        (
            f"stx_{uuid.uuid4().hex[:12]}",
            fam_id,
            body.child_id,
            actual_delta,
            new_stars,
            reason,
            principal.user_id,
            aname,
            ts,
        ),
    )
    await db.conn.commit()
    sign = "+" if actual_delta > 0 else ""
    await audit_from_principal(
        db,
        principal,
        category="reward",
        action="adjust_stars",
        summary=f"{aname} điều chỉnh {sign}{actual_delta} ⭐ cho {profile['name']} ({reason})",
        target_type="child",
        target_id=body.child_id,
        meta={"delta": actual_delta, "balance_after": new_stars},
    )
    await _notify_rewards_changed(request)
    return {
        "ok": True,
        "child_id": body.child_id,
        "child_name": profile["name"],
        "delta": actual_delta,
        "stars": new_stars,
        "reason": reason,
        "actor_name": aname,
    }
