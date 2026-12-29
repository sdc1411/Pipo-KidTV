from __future__ import annotations

from typing import Any

BADGE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "first_quiz",
        "title": "Khởi đầu rực rỡ",
        "icon": "🌟",
        "description": "Hoàn thành bài tập đầu tiên",
        "target": 1,
    },
    {
        "id": "streak_3",
        "title": "Chăm chỉ 3 ngày",
        "icon": "🔥",
        "description": "Chuỗi học 3 ngày liên tiếp",
        "target": 3,
    },
    {
        "id": "streak_7",
        "title": "Siêu chuỗi 7 ngày",
        "icon": "🏆",
        "description": "Chuỗi học 7 ngày liên tiếp",
        "target": 7,
    },
    {
        "id": "perfect_quiz",
        "title": "Bách phát bách trúng",
        "icon": "🎯",
        "description": "1 lượt bài tập ≥ 5 câu đúng 100%",
        "target": 1,
    },
    {
        "id": "stars_100",
        "title": "Thợ săn 100 sao",
        "icon": "⭐",
        "description": "Tổng sao đã kiếm đạt 100 sao",
        "target": 100,
    },
    {
        "id": "stars_500",
        "title": "Kiện tướng 500 sao",
        "icon": "👑",
        "description": "Tổng sao đã kiếm đạt 500 sao",
        "target": 500,
    },
    {
        "id": "scholar_50",
        "title": "Học giả nhí",
        "icon": "📚",
        "description": "Trả lời đúng tổng cộng 50 câu",
        "target": 50,
    },
    {
        "id": "first_gift",
        "title": "Quà thưởng đầu tiên",
        "icon": "🎁",
        "description": "Đổi quà thành công lần đầu tiên",
        "target": 1,
    },
)


def _build_badge_list(
    *,
    streak: int,
    total_earned: int,
    total_attempts: int,
    total_correct: int,
    perfect_rounds: int,
    gift_count: int,
) -> list[dict[str, Any]]:
    raw_progress = {
        "first_quiz": 1 if total_attempts > 0 else 0,
        "streak_3": max(0, streak),
        "streak_7": max(0, streak),
        "perfect_quiz": 1 if perfect_rounds > 0 else 0,
        "stars_100": max(0, total_earned),
        "stars_500": max(0, total_earned),
        "scholar_50": max(0, total_correct),
        "first_gift": 1 if gift_count > 0 else 0,
    }
    out: list[dict[str, Any]] = []
    for spec in BADGE_CATALOG:
        target = int(spec["target"])
        prog = int(raw_progress[spec["id"]])
        out.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "icon": spec["icon"],
                "description": spec["description"],
                "unlocked": prog >= target,
                "progress": min(prog, target),
                "target": target,
            }
        )
    return out


async def compute_badges_for_children(
    db: Any,
    profiles: list[dict[str, Any]],
    earned_by_child: dict[str, int] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Compute the 8 achievements for every given profile in a few batched queries."""
    if not profiles:
        return {}
    child_ids = [str(p.get("id") or p.get("child_id")) for p in profiles if p.get("id") or p.get("child_id")]
    if not child_ids:
        return {}

    placeholders = ", ".join("?" for _ in child_ids)

    att_rows = await db.fetch_all(
        f"""
        SELECT child_id,
               COUNT(*) AS total_attempts,
               SUM(CASE WHEN is_correct = 1 THEN 1 ELSE 0 END) AS total_correct
        FROM quiz_attempts
        WHERE child_id IN ({placeholders})
        GROUP BY child_id
        """,
        tuple(child_ids),
    )
    att_map = {r["child_id"]: r for r in att_rows}

    # Group quiz_attempts per timestamp (a quiz completion inserts all rows with identical created_at)
    perf_rows = await db.fetch_all(
        f"""
        SELECT child_id, COUNT(*) AS perfect_rounds
        FROM (
            SELECT child_id, created_at,
                   COUNT(*) AS cnt,
                   SUM(CASE WHEN is_correct = 1 THEN 1 ELSE 0 END) AS cor
            FROM quiz_attempts
            WHERE child_id IN ({placeholders})
            GROUP BY child_id, created_at
            HAVING cnt >= 5 AND cnt = cor
        )
        GROUP BY child_id
        """,
        tuple(child_ids),
    )
    perf_map = {r["child_id"]: int(r["perfect_rounds"] or 0) for r in perf_rows}

    # Redeemed gifts count (pending or fulfilled — rejected/refunded do not count)
    gift_rows = await db.fetch_all(
        f"""
        SELECT child_id, COUNT(*) AS cnt
        FROM reward_redemptions
        WHERE child_id IN ({placeholders}) AND status != 'rejected'
        GROUP BY child_id
        """,
        tuple(child_ids),
    )
    gift_map = {r["child_id"]: int(r["cnt"] or 0) for r in gift_rows}

    # Compute earned_by_child if not provided by caller (e.g., bootstrap / quiz complete)
    earned_map: dict[str, int] = dict(earned_by_child or {})
    missing_earned = [cid for cid in child_ids if cid not in earned_map]
    if missing_earned:
        mp = ", ".join("?" for _ in missing_earned)
        tx_rows = await db.fetch_all(
            f"""
            SELECT child_id,
                   SUM(CASE WHEN delta > 0 AND source IN ('quiz', 'manual') THEN delta ELSE 0 END) AS total_earned,
                   SUM(CASE WHEN source = 'redeem' THEN -delta ELSE 0 END) AS raw_spent,
                   SUM(CASE WHEN source = 'refund' THEN delta ELSE 0 END) AS total_refund
            FROM star_transactions
            WHERE child_id IN ({mp})
            GROUP BY child_id
            """,
            tuple(missing_earned),
        )
        tx_map = {r["child_id"]: r for r in tx_rows}
        stars_by_id = {str(p.get("id") or p.get("child_id")): int(p.get("stars") or 0) for p in profiles}
        for cid in missing_earned:
            agg = tx_map.get(cid, {})
            spent = max(0, int(agg.get("raw_spent") or 0) - int(agg.get("total_refund") or 0))
            earned_map[cid] = max(int(agg.get("total_earned") or 0), stars_by_id.get(cid, 0) + spent)

    result: dict[str, list[dict[str, Any]]] = {}
    for p in profiles:
        cid = str(p.get("id") or p.get("child_id"))
        att = att_map.get(cid, {})
        total_attempts = int(att.get("total_attempts") or 0)
        total_correct = int(att.get("total_correct") or 0)
        result[cid] = _build_badge_list(
            streak=int(p.get("streak") or 0),
            total_earned=int(earned_map.get(cid, int(p.get("stars") or 0))),
            total_attempts=total_attempts,
            total_correct=total_correct,
            perfect_rounds=perf_map.get(cid, 0),
            gift_count=gift_map.get(cid, 0),
        )
    return result
