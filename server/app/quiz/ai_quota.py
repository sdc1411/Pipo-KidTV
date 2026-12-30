from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from app.quiz.ai_providers import resolve_ai_connections
from app.timeutil import today_str

VALID_AI_ROUTING = ("own_first", "pool_first")
UNLIMITED_AI_THRESHOLD = 999
_DEFAULT_QUOTA_LOCK = asyncio.Lock()


class AiQuotaExceededError(RuntimeError):
    pass


async def get_family_ai_routing(db: Any, family_id: str) -> str:
    raw = (await db.get_family_setting(family_id, "ai_routing", "own_first")).strip().lower()
    return raw if raw in VALID_AI_ROUTING else "own_first"


async def get_family_ai_usage_snapshot(db: Any, family_id: str) -> dict[str, Any]:
    month_s = today_str(db.settings.timezone)[:7]
    fam = await db.fetch_one(
        "SELECT ai_monthly_quota FROM families WHERE id = ?",
        (family_id,),
    )
    quota = int(fam["ai_monthly_quota"]) if fam else 0
    unlimited = quota >= UNLIMITED_AI_THRESHOLD

    usage_row = await db.fetch_one(
        "SELECT used_count FROM ai_usage WHERE family_id = ? AND month_str = ?",
        (family_id, month_s),
    )
    used = int(usage_row["used_count"]) if usage_row else 0

    own_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM ai_connections WHERE enabled = 1 AND family_id = ?",
        (family_id,),
    )
    own_cnt = int(own_row["c"]) if own_row else 0
    legacy_key = (await db.get_family_setting(family_id, "ai_api_key", "")).strip()
    if not legacy_key and family_id == "fam_owner":
        legacy_key = (await db.get_setting("ai_api_key", "")).strip()
    has_legacy = bool(legacy_key)

    pool_row = await db.fetch_one(
        "SELECT COUNT(*) AS c FROM ai_connections WHERE enabled = 1 AND family_id IS NULL"
    )
    pool_cnt = int(pool_row["c"]) if pool_row else 0
    routing = await get_family_ai_routing(db, family_id)

    return {
        "month": month_s,
        "used": used,
        "quota": quota,
        "remaining": None if unlimited else max(0, quota - used),
        "unlimited": unlimited,
        "ai_routing": routing,
        "has_own_key": (own_cnt > 0) or has_legacy,
        "own_connections_count": own_cnt,
        "system_pool_available": pool_cnt > 0,
    }


async def reserve_pool_quota(
    db: Any,
    family_id: str,
    *,
    lock: asyncio.Lock | None = None,
) -> dict[str, Any]:
    month_s = today_str(db.settings.timezone)[:7]
    guard = lock if lock is not None else _DEFAULT_QUOTA_LOCK
    async with guard:
        fam = await db.fetch_one(
            "SELECT ai_monthly_quota FROM families WHERE id = ?",
            (family_id,),
        )
        quota = int(fam["ai_monthly_quota"]) if fam else 0
        unlimited = quota >= UNLIMITED_AI_THRESHOLD
        server_cap = int(await db.get_setting("server_ai_monthly_cap", "150") or "150")

        await db.conn.execute(
            "INSERT OR IGNORE INTO ai_usage (family_id, month_str, used_count) VALUES (?, ?, 0)",
            (family_id, month_s),
        )

        if not unlimited:
            if quota <= 0:
                await db.conn.commit()
                raise AiQuotaExceededError(
                    "Gia đình chưa được cấp lượt AI Pipo dùng chung. "
                    "Vui lòng thêm API Key riêng trong mục Hệ thống."
                )
            row = await db.fetch_one(
                "SELECT used_count FROM ai_usage WHERE family_id = ? AND month_str = ?",
                (family_id, month_s),
            )
            used_now = int(row["used_count"]) if row else 0
            if used_now >= quota:
                await db.conn.commit()
                raise AiQuotaExceededError(
                    f"Gia đình đã dùng hết {used_now}/{quota} lượt AI Pipo tháng này. "
                    "Hãy thêm API Key riêng trong mục Hệ thống để dùng không giới hạn."
                )
            if server_cap > 0:
                tot_row = await db.fetch_one(
                    "SELECT COALESCE(SUM(used_count), 0) AS total FROM ai_usage WHERE month_str = ?",
                    (month_s,),
                )
                total_used = int(tot_row["total"]) if tot_row else 0
                if total_used >= server_cap:
                    await db.conn.commit()
                    raise AiQuotaExceededError(
                        "Hạn mức AI dùng chung toàn hệ thống tháng này đã tạm hết. "
                        "Vui lòng thêm API Key riêng trong mục Hệ thống để tiếp tục."
                    )
            cur = await db.conn.execute(
                """
                UPDATE ai_usage
                SET used_count = used_count + 1
                WHERE family_id = ? AND month_str = ? AND used_count < ?
                """,
                (family_id, month_s, quota),
            )
            ok = cur.rowcount == 1
            await cur.close()
            if not ok:
                # Nothing was counted; a rollback here would also undo other requests' writes.
                await db.conn.commit()
                raise AiQuotaExceededError(
                    f"Gia đình đã dùng hết {quota}/{quota} lượt AI Pipo tháng này. "
                    "Hãy thêm API Key riêng trong mục Hệ thống để dùng không giới hạn."
                )
        else:
            await db.conn.execute(
                "UPDATE ai_usage SET used_count = used_count + 1 WHERE family_id = ? AND month_str = ?",
                (family_id, month_s),
            )

        await db.conn.commit()
        after = await db.fetch_one(
            "SELECT used_count FROM ai_usage WHERE family_id = ? AND month_str = ?",
            (family_id, month_s),
        )
        new_used = int(after["used_count"]) if after else 0
        return {
            "month": month_s,
            "used": new_used,
            "quota": quota,
            "unlimited": unlimited,
        }


async def release_pool_quota(
    db: Any,
    family_id: str,
    month_str: str,
    *,
    lock: asyncio.Lock | None = None,
) -> None:
    guard = lock if lock is not None else _DEFAULT_QUOTA_LOCK
    async with guard:
        await db.conn.execute(
            """
            UPDATE ai_usage
            SET used_count = CASE WHEN used_count > 0 THEN used_count - 1 ELSE 0 END
            WHERE family_id = ? AND month_str = ?
            """,
            (family_id, month_str),
        )
        await db.conn.commit()


async def run_hybrid_ai(
    db: Any,
    family_id: str,
    run_fn: Callable[[list[dict[str, Any]]], Awaitable[tuple[Any, dict[str, Any]]]],
    *,
    connection_id: str | None = None,
    lock: asyncio.Lock | None = None,
) -> tuple[Any, dict[str, Any]]:
    routing = await get_family_ai_routing(db, family_id)

    if connection_id and connection_id.strip():
        conns = await resolve_ai_connections(db, connection_id, family_id=family_id, routing=routing)
        conn = conns[0]
        if conn.get("is_pool"):
            res_info = await reserve_pool_quota(db, family_id, lock=lock)
            try:
                result, usage = await run_fn([conn])
            except Exception:
                await release_pool_quota(db, family_id, res_info["month"], lock=lock)
                raise
            merged_usage = {
                **usage,
                "source": "pool",
                "quota_charged": True,
                "quota_used": res_info["used"],
                "quota_limit": res_info["quota"],
                "quota_remaining": (
                    None if res_info["unlimited"] else max(0, res_info["quota"] - res_info["used"])
                ),
                "ai_routing": routing,
            }
            return result, merged_usage

        result, usage = await run_fn([conn])
        snap = await get_family_ai_usage_snapshot(db, family_id)
        merged_usage = {
            **usage,
            "source": "own",
            "quota_charged": False,
            "quota_used": snap["used"],
            "quota_limit": snap["quota"],
            "quota_remaining": snap["remaining"],
            "ai_routing": routing,
        }
        return result, merged_usage

    all_conns = await resolve_ai_connections(db, None, family_id=family_id, routing=routing)
    own_conns = [c for c in all_conns if not c.get("is_pool")]
    pool_conns = [c for c in all_conns if c.get("is_pool")]
    if not own_conns and not pool_conns:
        raise ValueError(
            "Chưa có kết nối AI nào đang bật. Vui lòng thêm API Key riêng trong mục Hệ thống."
        )

    tiers: list[tuple[str, list[dict[str, Any]]]] = (
        [("own", own_conns), ("pool", pool_conns)]
        if routing == "own_first"
        else [("pool", pool_conns), ("own", own_conns)]
    )
    active_tiers = [(name, cs) for name, cs in tiers if cs]

    extra_notes: list[str] = []
    quota_err: AiQuotaExceededError | None = None
    last_err: Exception | None = None

    for tier_name, tier_conns in active_tiers:
        if tier_name == "own":
            try:
                result, usage = await run_fn(tier_conns)
                snap = await get_family_ai_usage_snapshot(db, family_id)
                fb_notes = [*extra_notes, *(usage.get("fallback_notes") or [])]
                merged_usage = {
                    **usage,
                    "source": "own",
                    "quota_charged": False,
                    "quota_used": snap["used"],
                    "quota_limit": snap["quota"],
                    "quota_remaining": snap["remaining"],
                    "ai_routing": routing,
                    "fallback_notes": fb_notes,
                }
                return result, merged_usage
            except Exception as exc:
                last_err = exc
                extra_notes.append(f"Key riêng: {exc}")
                continue

        # tier_name == "pool"
        try:
            res_info = await reserve_pool_quota(db, family_id, lock=lock)
        except AiQuotaExceededError as exc:
            quota_err = exc
            extra_notes.append(f"AI Pipo dùng chung: {exc}")
            continue

        try:
            result, usage = await run_fn(tier_conns)
            fb_notes = [*extra_notes, *(usage.get("fallback_notes") or [])]
            merged_usage = {
                **usage,
                "source": "pool",
                "quota_charged": True,
                "quota_used": res_info["used"],
                "quota_limit": res_info["quota"],
                "quota_remaining": (
                    None if res_info["unlimited"] else max(0, res_info["quota"] - res_info["used"])
                ),
                "ai_routing": routing,
                "fallback_notes": fb_notes,
            }
            return result, merged_usage
        except Exception as exc:
            await release_pool_quota(db, family_id, res_info["month"], lock=lock)
            last_err = exc
            extra_notes.append(f"AI Pipo dùng chung: {exc}")
            continue

    if quota_err is not None and last_err is None:
        raise quota_err
    raise ValueError("Không thể gọi AI: " + "; ".join(extra_notes))
