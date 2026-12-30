from __future__ import annotations

import json
import random
import uuid
from datetime import timedelta
from typing import Any

from app.db.database import Database
from app.quiz.grades import grade_number, normalize_grade, sanitize_quiz_grades
from app.quiz.math_generator import generate_math_question
from app.timeutil import is_weekend, now_local, today_str, yesterday_str


def _format_db_question(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "subject_id": row["subject_id"],
        "grade_group": row["grade_group"],
        "topic": row["topic"],
        "prompt": row["prompt"],
        "options": json.loads(row["options_json"]),
        "answer_index": row["answer_index"],
        "explain": row["explain"],
        "tts_text": row["tts_text"],
        "image_url": row.get("image_url"),
        "exam_pack": row.get("exam_pack") or "",
        "source": row["source"],
    }


def _allocate_counts(weights: dict[str, int], total: int) -> dict[str, int]:
    active = [(sid, max(0, int(w))) for sid, w in weights.items() if int(w) > 0]
    if not active or total <= 0:
        return {}
    weight_sum = sum(w for _, w in active)
    exact = [(sid, (w / weight_sum) * total) for sid, w in active]
    counts = {sid: int(val) for sid, val in exact}
    remainder = total - sum(counts.values())
    for sid, _val in sorted(exact, key=lambda x: x[1] - int(x[1]), reverse=True)[:remainder]:
        counts[sid] += 1
    return {sid: c for sid, c in counts.items() if c > 0}


async def generate_quiz_pack(
    db: Database,
    child_id: str,
    count: int | None = None,
    exclude_ids: list[str] | None = None,
    subject_id: str | None = None,
    *,
    family_id: str | None = None,
) -> list[dict[str, Any]]:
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
        raise ValueError(f"Không tìm thấy hồ sơ bé: {child_id}")

    fam_id = str(profile.get("family_id") or family_id or "fam_owner")
    total = int(count) if count and count > 0 else int(profile["questions_to_unlock"])
    primary_grade = normalize_grade(profile.get("grade_group") or profile.get("grade"))
    raw_qg = profile.get("quiz_grades_json") or "[]"
    try:
        parsed_qg = json.loads(raw_qg)
    except json.JSONDecodeError:
        parsed_qg = []
    quiz_grades = sanitize_quiz_grades(parsed_qg if isinstance(parsed_qg, list) else None, primary_grade)
    target_num = grade_number(primary_grade) or 4

    raw_weights = json.loads(profile["subject_weights_json"] or "{}")
    subjects_rows = await db.fetch_all(
        "SELECT * FROM subjects WHERE family_id IS NULL OR family_id = ? ORDER BY sort_order, created_at",
        (fam_id,),
    )
    subjects_by_id = {s["id"]: s for s in subjects_rows}

    valid_weights = {
        sid: int(w)
        for sid, w in raw_weights.items()
        if sid in subjects_by_id and int(w) > 0
    }
    forced_subject = (subject_id or "").strip()
    if forced_subject and forced_subject in subjects_by_id:
        valid_weights = {forced_subject: 100}
    elif not valid_weights:
        valid_weights = {sid: 1 for sid in list(subjects_by_id.keys())[:2]}

    # Look up questions this child answered correctly in the last 24h AND spaced-repetition history (14 days)
    now_dt = now_local(db.settings.timezone)
    cutoff_iso = (now_dt - timedelta(hours=24)).isoformat(timespec="seconds")
    cutoff_14d_iso = (now_dt - timedelta(days=14)).isoformat(timespec="seconds")
    recent_rows = await db.fetch_all(
        """
        SELECT DISTINCT question_id FROM quiz_attempts
        WHERE child_id = ? AND is_correct = 1 AND created_at >= ?
        """,
        (child_id, cutoff_iso),
    )
    recent_correct_ids = {str(r["question_id"]) for r in recent_rows if r.get("question_id")}

    hist_rows = await db.fetch_all(
        """
        SELECT question_id, subject_id, topic, is_correct, created_at
        FROM quiz_attempts
        WHERE child_id = ? AND created_at >= ?
        ORDER BY created_at DESC, rowid DESC
        """,
        (child_id, cutoff_14d_iso),
    )
    latest_by_q: dict[str, int] = {}
    topic_stats: dict[tuple[str, str], list[int]] = {}
    for hr in hist_rows:
        qid = str(hr.get("question_id") or "")
        is_ok = int(hr.get("is_correct") or 0)
        if qid and qid not in latest_by_q:
            latest_by_q[qid] = is_ok
        sub_id = str(hr.get("subject_id") or "")
        t_name = str(hr.get("topic") or "").strip()
        if sub_id and t_name:
            st = topic_stats.setdefault((sub_id, t_name), [0, 0])
            st[0] += 1
            if not is_ok:
                st[1] += 1

    exclude_set = {str(x).strip() for x in (exclude_ids or []) if str(x).strip()}
    review_wrong_ids = {
        qid for qid, ok in latest_by_q.items() if ok == 0 and qid not in exclude_set
    }
    weak_topics = {
        key
        for key, (total_cnt, wrong_cnt) in topic_stats.items()
        if wrong_cnt > 0 and (wrong_cnt / total_cnt) >= 0.35
    }

    rng = random.Random()

    def prioritize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        review_wrong: list[dict[str, Any]] = []
        weak_fresh: list[dict[str, Any]] = []
        fresh: list[dict[str, Any]] = []
        recent_ok: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []
        for r in rows:
            qid = str(r.get("id") or "")
            topic_key = (str(r.get("subject_id") or ""), str(r.get("topic") or "").strip())
            if qid in exclude_set:
                excluded.append(r)
            elif qid in review_wrong_ids:
                review_wrong.append(r)
            elif qid in recent_correct_ids:
                recent_ok.append(r)
            elif topic_key in weak_topics:
                weak_fresh.append(r)
            else:
                fresh.append(r)
        rng.shuffle(review_wrong)
        rng.shuffle(weak_fresh)
        rng.shuffle(fresh)
        rng.shuffle(recent_ok)
        rng.shuffle(excluded)
        return review_wrong + weak_fresh + fresh + recent_ok + excluded

    picked: list[dict[str, Any]] = []
    used_prompts: set[str] = set()
    used_ids: set[str] = set()

    # Prioritize pinned exam packs ("Ghim bộ đề ôn thi") when configured for this child
    try:
        raw_pinned = json.loads(profile.get("pinned_exam_packs_json") or "[]")
    except json.JSONDecodeError:
        raw_pinned = []
    pinned_packs = [str(p).strip() for p in raw_pinned if str(p).strip()] if isinstance(raw_pinned, list) else []
    if pinned_packs and not (forced_subject and forced_subject in subjects_by_id):
        pin_ph = ",".join("?" for _ in pinned_packs)
        pinned_rows = await db.fetch_all(
            f"""
            SELECT * FROM questions
            WHERE exam_pack IN ({pin_ph}) AND enabled = 1
              AND (family_id IS NULL OR family_id = ?)
            """,
            (*pinned_packs, fam_id),
        )
        for row in prioritize_rows(pinned_rows):
            if len(picked) >= total:
                break
            q = _format_db_question(row)
            if q["prompt"] in used_prompts or q["id"] in used_ids:
                continue
            used_prompts.add(q["prompt"])
            used_ids.add(q["id"])
            picked.append(q)

    remaining_needed = total - len(picked)
    if remaining_needed <= 0:
        return picked[:total]

    alloc = _allocate_counts(valid_weights, remaining_needed)
    placeholders = ",".join("?" for _ in quiz_grades)
    for sid, needed in alloc.items():
        subject = subjects_by_id[sid]
        db_exact = await db.fetch_all(
            f"""
            SELECT * FROM questions
            WHERE subject_id = ? AND grade_group IN ({placeholders}) AND enabled = 1
              AND (family_id IS NULL OR family_id = ?)
            """,
            (sid, *quiz_grades, fam_id),
        )
        db_exact = prioritize_rows(db_exact)

        # Fallback only if exact grades don't have enough questions: sort nearest grades first
        db_other = await db.fetch_all(
            f"""
            SELECT * FROM questions
            WHERE subject_id = ? AND grade_group NOT IN ({placeholders}) AND enabled = 1
              AND (family_id IS NULL OR family_id = ?)
            """,
            (sid, *quiz_grades, fam_id),
        )
        db_other = prioritize_rows(db_other)
        # Stable sort after the shuffle: nearest grade first, questions the TV asked to skip last.
        db_other.sort(
            key=lambda r: (
                str(r["id"]) in exclude_set,
                abs((grade_number(r["grade_group"]) or target_num) - target_num),
            )
        )
        # A generator always has a question of the right grade, so never borrow one from another grade.
        pool = db_exact if subject["has_generator"] else db_exact + db_other

        for _ in range(needed):
            chosen_grade = rng.choice(quiz_grades)
            if subject["has_generator"] and (not db_exact or rng.random() < 0.75):
                gen_q = generate_math_question(chosen_grade, rng)
                for _attempt in range(6):
                    if gen_q["prompt"] not in used_prompts:
                        break
                    gen_q = generate_math_question(chosen_grade, rng)
                used_prompts.add(gen_q["prompt"])
                used_ids.add(gen_q["id"])
                picked.append(gen_q)
            else:
                chosen_db: dict[str, Any] | None = None
                while pool:
                    row = pool.pop(0)
                    cand = _format_db_question(row)
                    if cand["prompt"] in used_prompts or cand["id"] in used_ids:
                        continue
                    chosen_db = cand
                    break
                if chosen_db is not None:
                    used_prompts.add(chosen_db["prompt"])
                    used_ids.add(chosen_db["id"])
                    picked.append(chosen_db)
                else:
                    gen_q = generate_math_question(chosen_grade, rng)
                    for _attempt in range(6):
                        if gen_q["prompt"] not in used_prompts:
                            break
                        gen_q = generate_math_question(chosen_grade, rng)
                    used_prompts.add(gen_q["prompt"])
                    used_ids.add(gen_q["id"])
                    picked.append(gen_q)

    guard = 0
    while len(picked) < total and guard < total * 4:
        guard += 1
        chosen_grade = rng.choice(quiz_grades)
        gen_q = generate_math_question(chosen_grade, rng)
        if gen_q["prompt"] in used_prompts:
            continue
        used_prompts.add(gen_q["prompt"])
        picked.append(gen_q)

    return picked[:total]


async def get_or_create_daily_usage(db: Database, child_id: str, date_s: str | None = None) -> dict[str, Any]:
    d = date_s or today_str(db.settings.timezone)
    await db.conn.execute(
        "INSERT OR IGNORE INTO daily_usage (date_str, child_id) VALUES (?, ?)",
        (d, child_id),
    )
    await db.conn.commit()
    row = await db.fetch_one(
        "SELECT * FROM daily_usage WHERE date_str = ? AND child_id = ?", (d, child_id)
    )
    assert row is not None
    return row


async def add_used_seconds(db: Database, child_id: str, date_s: str, seconds: int) -> dict[str, Any]:
    await get_or_create_daily_usage(db, child_id, date_s)
    await db.execute(
        "UPDATE daily_usage SET used_seconds = used_seconds + ? WHERE date_str = ? AND child_id = ?",
        (int(seconds), date_s, child_id),
    )
    return await get_or_create_daily_usage(db, child_id, date_s)


async def add_app_used_seconds(
    db: Database,
    child_id: str,
    date_s: str,
    package_name: str,
    app_label: str,
    seconds: int,
) -> None:
    if seconds <= 0 or not package_name:
        return
    clean_label = (app_label or package_name).strip()[:100]
    await db.execute(
        """
        INSERT INTO daily_app_usage (date_str, child_id, package_name, app_label, used_seconds)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(date_str, child_id, package_name) DO UPDATE SET
            app_label = excluded.app_label,
            used_seconds = daily_app_usage.used_seconds + excluded.used_seconds
        """,
        (date_s, child_id, package_name.strip(), clean_label, int(seconds)),
    )


async def has_completed_quiz_today(db: Database, child_id: str) -> bool:
    """Attempts are only stored when a whole quiz is finished, so one row today is enough."""
    row = await db.fetch_one(
        "SELECT 1 AS ok FROM quiz_attempts WHERE child_id = ? AND created_at >= ? LIMIT 1",
        (child_id, today_str(db.settings.timezone)),
    )
    return row is not None


def compute_daily_limit_min(profile: dict[str, Any], usage: dict[str, Any], tz_name: str) -> int:
    dt = now_local(tz_name)
    base = int(profile["weekend_limit_min"]) if is_weekend(dt) else int(profile["weekday_limit_min"])
    return base + int(usage.get("bonus_minutes_granted", 0))


def compute_quiz_stars(results: list[dict[str, Any]], base_goal: int) -> dict[str, int]:
    """New anti-farming star rule: +5 primary correct, -1 wrong, +2 makeup correct (capped by wrongs)."""
    goal = max(1, int(base_goal or 1))
    wrong_count = sum(1 for r in results if not r.get("is_correct"))
    explicit_makeup = sum(1 for r in results if r.get("is_correct") and r.get("is_makeup"))
    explicit_primary = sum(1 for r in results if r.get("is_correct") and not r.get("is_makeup"))

    if wrong_count > 0:
        if explicit_makeup > 0:
            max_primary = max(0, goal - wrong_count)
            if explicit_primary > max_primary and explicit_primary + explicit_makeup > goal:
                overflow = explicit_primary - max_primary
                primary_correct = max_primary
                makeup_correct = explicit_makeup + overflow
            else:
                primary_correct = explicit_primary
                makeup_correct = explicit_makeup
        elif explicit_primary > goal:
            primary_correct = max(0, goal - wrong_count)
            makeup_correct = explicit_primary - primary_correct
        else:
            primary_correct = explicit_primary
            makeup_correct = 0
        credited_makeup = min(makeup_correct, wrong_count)
    else:
        primary_correct = explicit_primary + explicit_makeup
        makeup_correct = 0
        credited_makeup = 0

    raw_stars = primary_correct * 5 + credited_makeup * 2 - wrong_count
    return {
        "primary_correct": primary_correct,
        "makeup_correct": makeup_correct,
        "credited_makeup": credited_makeup,
        "wrong_count": wrong_count,
        "stars_earned": max(0, raw_stars),
    }


async def record_quiz_completion(
    db: Database,
    child_id: str,
    results: list[dict[str, Any]],
    grant_session: bool = True,
    earn_bonus: bool = False,
    base_goal: int | None = None,
    submission_id: str | None = None,
    *,
    family_id: str | None = None,
) -> dict[str, Any]:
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
        raise ValueError(f"Không tìm thấy hồ sơ bé: {child_id}")
    fam_id = str(profile.get("family_id") or family_id or "fam_owner")

    tz_name = db.settings.timezone
    now_dt = now_local(tz_name)
    ts = now_dt.isoformat(timespec="seconds")
    today = today_str(tz_name)
    yesterday = yesterday_str(tz_name)

    clean_sub_id = (submission_id or "").strip()
    if clean_sub_id:
        cur = await db.conn.execute(
            "INSERT OR IGNORE INTO seen_quiz_submissions (submission_id, child_id, created_at) VALUES (?, ?, ?)",
            (clean_sub_id, child_id, ts),
        )
        inserted = cur.rowcount == 1
        await cur.close()
        if not inserted:
            await db.conn.commit()
            return {
                "duplicate": True,
                "child_id": child_id,
                "child_name": profile["name"],
                "correct_count": 0,
                "total_count": len(results),
                "primary_correct": 0,
                "makeup_correct": 0,
                "wrong_count": 0,
                "stars_earned": 0,
                "total_stars": int(profile["stars"]),
                "streak": int(profile.get("streak") or 0),
                "granted_minutes": 0,
                "granted_seconds": 0,
                "earned_bonus_minutes": 0,
                "remaining_daily_minutes": 0,
                "out_of_quota": False,
                "session_expires_at": None,
                "completed_at": ts,
            }

    correct_count = 0
    for r in results:
        is_ok = bool(r.get("is_correct"))
        if is_ok:
            correct_count += 1
        await db.conn.execute(
            """
            INSERT INTO quiz_attempts (id, child_id, subject_id, topic, question_id, is_correct, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"att_{uuid.uuid4().hex[:12]}",
                child_id,
                str(r.get("subject_id", "math")),
                str(r.get("topic", "")),
                str(r.get("question_id", "")),
                1 if is_ok else 0,
                ts,
            ),
        )

    effective_goal = int(base_goal) if base_goal and base_goal > 0 else int(profile["questions_to_unlock"])
    score = compute_quiz_stars(results, effective_goal)
    stars_earned = score["stars_earned"]

    last_active = profile.get("last_active_date")
    cur_streak = int(profile.get("streak") or 0)
    if last_active == today:
        new_streak = max(1, cur_streak)
    elif last_active == yesterday:
        new_streak = cur_streak + 1
    else:
        new_streak = 1

    # Add to the current balance: it may have changed since `profile` was read.
    star_rows = list(
        await db.conn.execute_fetchall(
            """
            UPDATE child_profiles SET stars = stars + ?, streak = ?, last_active_date = ?
            WHERE id = ? RETURNING stars
            """,
            (stars_earned, new_streak, today, child_id),
        )
    )
    new_stars = int(star_rows[0]["stars"]) if star_rows else int(profile["stars"]) + stars_earned

    if stars_earned > 0:
        reason = (
            f"Làm bài ({score['primary_correct']} đúng, {score['credited_makeup']} bù, "
            f"{score['wrong_count']} sai)"
        )
        await db.conn.execute(
            """
            INSERT INTO star_transactions (id, family_id, child_id, delta, balance_after, source, reason, ref_id, created_at)
            VALUES (?, ?, ?, ?, ?, 'quiz', ?, '', ?)
            """,
            (f"stx_{uuid.uuid4().hex[:12]}", fam_id, child_id, stars_earned, new_stars, reason, ts),
        )

    usage = await get_or_create_daily_usage(db, child_id, today)
    daily_limit_min = compute_daily_limit_min(profile, usage, tz_name)
    remaining_daily_sec = max(0, daily_limit_min * 60 - int(usage["used_seconds"]))

    earned_bonus_min = 0
    if (
        grant_session
        and remaining_daily_sec <= 0
        and earn_bonus
        and bool(profile.get("allow_earn_by_quiz", 1))
        and correct_count >= int(profile["questions_to_unlock"])
    ):
        earned_bonus_min = max(1, int(profile["star_reward_min"]))
        await db.conn.execute(
            """
            UPDATE daily_usage
            SET bonus_minutes_granted = bonus_minutes_granted + ?
            WHERE date_str = ? AND child_id = ?
            """,
            (earned_bonus_min, today, child_id),
        )
        remaining_daily_sec = earned_bonus_min * 60

    granted_sec = 0
    session_expires_at: str | None = usage.get("session_expires_at")
    if grant_session and remaining_daily_sec > 0:
        if earned_bonus_min > 0:
            granted_sec = earned_bonus_min * 60
        elif profile["unlock_mode"] == "daily":
            granted_sec = remaining_daily_sec
        else:
            granted_sec = min(remaining_daily_sec, int(profile["session_duration_min"]) * 60)
        session_expires_at = (now_dt + timedelta(seconds=granted_sec)).isoformat(timespec="seconds")
        await db.conn.execute(
            """
            UPDATE daily_usage
            SET sessions_unlocked = sessions_unlocked + 1,
                session_expires_at = ?
            WHERE date_str = ? AND child_id = ?
            """,
            (session_expires_at, today, child_id),
        )

    await db.conn.commit()
    return {
        "child_id": child_id,
        "child_name": profile["name"],
        "correct_count": correct_count,
        "total_count": len(results),
        "primary_correct": score["primary_correct"],
        "makeup_correct": score["makeup_correct"],
        "wrong_count": score["wrong_count"],
        "stars_earned": stars_earned,
        "total_stars": new_stars,
        "streak": new_streak,
        "granted_minutes": granted_sec // 60,
        "granted_seconds": granted_sec,
        "earned_bonus_minutes": earned_bonus_min,
        "remaining_daily_minutes": remaining_daily_sec // 60,
        "out_of_quota": remaining_daily_sec <= 0,
        "session_expires_at": session_expires_at,
        "completed_at": ts,
    }
