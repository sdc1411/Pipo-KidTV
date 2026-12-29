"""Question packs added in an update reach databases that are already in use, exactly once."""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from pathlib import Path

from app.config import Settings
from app.db.database import Database
from app.quiz.engine import generate_quiz_pack
from app.quiz.seed_bank import SEED_PACKS, SEED_QUESTIONS

PACK = SEED_PACKS["grade8_v1"]


def _normalize_prompt(prompt: str) -> str:
    collapsed = re.sub(r"\s+", " ", prompt.strip().lower())
    return collapsed.rstrip(":?.,!")


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "kid.db",
        media_dir=tmp_path / "media",
        apk_dir=tmp_path / "apk",
        static_dir=tmp_path / "static",
        secret_key="x" * 32,
        tv_token="tv-test-token",
        enable_background_workers=False,
    )


def test_grade8_pack_is_well_formed() -> None:
    assert Counter(q["subject_id"] for q in PACK) == {"math": 30, "eng": 30, "hist": 30, "geo": 30}
    prompts = [q["prompt"] for q in PACK]
    assert len(set(prompts)) == 120 and not set(prompts) & {q["prompt"] for q in SEED_QUESTIONS}
    for q in PACK:
        assert q["grade_group"] == "Lớp 8" and q["explain"]
        assert len(set(q["options"])) == 4 and q["answer_index"] in range(4)
        if "___" in q["prompt"]:
            assert q["tts_text"] == q["prompt"].replace("___", "blank")  # the voice must not say the answer


def test_pack_reaches_a_database_in_use_only_once(tmp_path: Path) -> None:
    async def scenario() -> list[int]:
        settings = Settings(
            db_path=tmp_path / "kid.db", media_dir=tmp_path / "media", apk_dir=tmp_path / "apk",
            static_dir=tmp_path / "static", secret_key="x" * 32, tv_token="tv-test-token", enable_background_workers=False,
        )  # fmt: skip

        async def restart(*statements: str) -> int:
            db = Database(settings)
            await db.connect()
            for sql in statements:
                await db.execute(sql)
            row = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_grade8_v1_%'")
            await db.close()
            return int(row["c"]) if row else -1

        return [
            await restart(),
            # as in a database from before the pack existed
            await restart(
                "DELETE FROM questions WHERE id LIKE 'seed_grade8_v1_%'",
                "DELETE FROM system_settings WHERE key = 'seed_pack_grade8_v1'",
            ),
            await restart(),
            # a question the parents remove stays removed
            await restart("DELETE FROM questions WHERE id = 'seed_grade8_v1_001'"),
            await restart(),
        ]

    assert asyncio.run(scenario()) == [120, 0, 120, 119, 119]


def test_grade8_math_never_reaches_a_younger_child(tmp_path: Path) -> None:
    async def scenario() -> set[str]:
        db = Database(
            Settings(
                db_path=tmp_path / "kid.db", media_dir=tmp_path / "media", apk_dir=tmp_path / "apk",
                static_dir=tmp_path / "static", secret_key="x" * 32, tv_token="tv-test-token", enable_background_workers=False,
            )  # fmt: skip
        )
        await db.connect()
        await db.execute(
            "UPDATE child_profiles SET grade_group = 'Lớp 3', quiz_grades_json = '[\"Lớp 3\"]', "
            "subject_weights_json = '{\"math\": 100}' WHERE id = 'na'"
        )
        grades = {q["grade_group"] for _ in range(10) for q in await generate_quiz_pack(db, "na", 10)}
        await db.close()
        return grades

    assert asyncio.run(scenario()) == {"Lớp 3"}


def test_new_subject_packs_are_well_formed() -> None:
    expected_counts = {"math": 50, "eng": 50, "hist": 50, "geo": 50, "lit": 50}
    pack_grades = (
        ("grade1_v1", "Lớp 1"),
        ("grade2_v1", "Lớp 2"),
        ("grade3_v1", "Lớp 3"),
        ("grade4_v1", "Lớp 4"),
        ("grade5_v1", "Lớp 5"),
        ("grade6_v1", "Lớp 6"),
        ("grade7_v1", "Lớp 7"),
        ("grade8_v2", "Lớp 8"),
        ("grade9_v1", "Lớp 9"),
    )
    for pack_name, expected_grade in pack_grades:
        pack = SEED_PACKS[pack_name]
        assert Counter(q["subject_id"] for q in pack) == expected_counts
        answer_dist = Counter(q["answer_index"] for q in pack)
        assert set(answer_dist) == {0, 1, 2, 3}
        assert all(c >= 40 for c in answer_dist.values()), f"Unbalanced answers in {pack_name}: {answer_dist}"
        for q in pack:
            assert q["grade_group"] == expected_grade
            assert q["topic"].strip() and q["explain"].strip()
            opts = [o.strip().lower() for o in q["options"]]
            assert len(opts) == 4 and len(set(opts)) == 4, f"Bad options in {q['prompt']}"
            assert q["answer_index"] in range(4)
            if q["subject_id"] == "eng":
                assert q.get("tts_text"), f"Missing tts_text in {q['prompt']}"
                if "___" in q["prompt"]:
                    assert q["tts_text"] == q["prompt"].replace("___", "blank")
            else:
                assert "tts_text" not in q


def test_all_seed_prompts_are_globally_unique() -> None:
    # Legacy SEED_QUESTIONS reuses generic listening prompts distinguished by tts_text.
    legacy_keys: set[tuple[str, str]] = set()
    legacy_prompts: set[str] = set()
    for idx, q in enumerate(SEED_QUESTIONS):
        norm = _normalize_prompt(q["prompt"])
        key = (norm, str(q.get("tts_text") or "").strip().lower())
        assert key not in legacy_keys, f"Duplicate legacy question SEED_QUESTIONS[{idx}]: {q['prompt']!r}"
        legacy_keys.add(key)
        legacy_prompts.add(norm)

    seen_in_packs: dict[str, str] = {}
    for pack_name, questions in SEED_PACKS.items():
        for idx, q in enumerate(questions):
            norm = _normalize_prompt(q["prompt"])
            label = f"{pack_name}[{idx}] ({q['subject_id']} {q['grade_group']})"
            assert norm not in legacy_prompts, f"{label} duplicates SEED_QUESTIONS: {q['prompt']!r}"
            assert norm not in seen_in_packs, f"Duplicate prompt: {label} matches {seen_in_packs[norm]} -> {q['prompt']!r}"
            seen_in_packs[norm] = label


def test_lit_subject_and_new_packs_reach_existing_db_once(tmp_path: Path) -> None:
    async def scenario() -> tuple[list[tuple[bool, int, int]], bool]:
        settings = _make_settings(tmp_path)

        async def restart(*statements: str) -> tuple[bool, int, int]:
            db = Database(settings)
            await db.connect()
            for sql in statements:
                await db.execute(sql)
            lit = await db.fetch_one("SELECT id FROM subjects WHERE id = 'lit'")
            g8 = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_grade8_v2_%'")
            g9 = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_grade9_v1_%'")
            await db.close()
            return (lit is not None, int(g8["c"]) if g8 else -1, int(g9["c"]) if g9 else -1)

        states = [
            await restart(),
            # simulate a database from before lit, grade8_v2, and grade9_v1 existed
            await restart(
                "DELETE FROM questions WHERE id LIKE 'seed_grade8_v2_%'",
                "DELETE FROM questions WHERE id LIKE 'seed_grade9_v1_%'",
                "DELETE FROM subjects WHERE id = 'lit'",
                "DELETE FROM system_settings WHERE key IN ('seed_subject_lit', 'seed_pack_grade8_v2', 'seed_pack_grade9_v1')",
            ),
            await restart(),
            # questions the parents delete stay deleted
            await restart(
                "DELETE FROM questions WHERE id = 'seed_grade8_v2_001'",
                "DELETE FROM questions WHERE id = 'seed_grade9_v1_001'",
            ),
            await restart(),
        ]
        # deleting the lit subject afterwards must keep it deleted
        await restart("DELETE FROM subjects WHERE id = 'lit'")
        after_lit_delete = await restart()
        return states, after_lit_delete[0]

    states, lit_exists_after_delete = asyncio.run(scenario())
    assert states == [
        (True, 250, 250),
        (False, 0, 0),
        (True, 250, 250),
        (True, 249, 249),
        (True, 249, 249),
    ]
    assert lit_exists_after_delete is False


def test_grade3_and_grade4_packs_reach_existing_db_once(tmp_path: Path) -> None:
    async def scenario() -> list[tuple[int, int]]:
        settings = _make_settings(tmp_path)

        async def restart(*statements: str) -> tuple[int, int]:
            db = Database(settings)
            await db.connect()
            for sql in statements:
                await db.execute(sql)
            g3 = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_grade3_v1_%'")
            g4 = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_grade4_v1_%'")
            await db.close()
            return (int(g3["c"]) if g3 else -1, int(g4["c"]) if g4 else -1)

        return [
            await restart(),
            # simulate a database from before grade3_v1 and grade4_v1 existed
            await restart(
                "DELETE FROM questions WHERE id LIKE 'seed_grade3_v1_%'",
                "DELETE FROM questions WHERE id LIKE 'seed_grade4_v1_%'",
                "DELETE FROM system_settings WHERE key IN ('seed_pack_grade3_v1', 'seed_pack_grade4_v1')",
            ),
            await restart(),
            # questions the parents delete stay deleted
            await restart(
                "DELETE FROM questions WHERE id = 'seed_grade3_v1_001'",
                "DELETE FROM questions WHERE id = 'seed_grade4_v1_001'",
            ),
            await restart(),
        ]

    assert asyncio.run(scenario()) == [(250, 250), (0, 0), (250, 250), (249, 249), (249, 249)]


def test_grade1_2_5_6_7_packs_reach_existing_db_once(tmp_path: Path) -> None:
    new_packs = ("grade1_v1", "grade2_v1", "grade5_v1", "grade6_v1", "grade7_v1")

    async def scenario() -> list[tuple[int, ...]]:
        settings = _make_settings(tmp_path)

        async def restart(*statements: str) -> tuple[int, ...]:
            db = Database(settings)
            await db.connect()
            for sql in statements:
                await db.execute(sql)
            counts = []
            for p in new_packs:
                row = await db.fetch_one(f"SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_{p}_%'")
                counts.append(int(row["c"]) if row else -1)
            await db.close()
            return tuple(counts)

        reset_sql = [f"DELETE FROM questions WHERE id LIKE 'seed_{p}_%'" for p in new_packs]
        key_list = ", ".join(f"'seed_pack_{p}'" for p in new_packs)
        reset_sql.append(f"DELETE FROM system_settings WHERE key IN ({key_list})")
        delete_one_sql = [f"DELETE FROM questions WHERE id = 'seed_{p}_001'" for p in new_packs]
        return [
            await restart(),
            await restart(*reset_sql),
            await restart(),
            await restart(*delete_one_sql),
            await restart(),
        ]

    assert asyncio.run(scenario()) == [
        (250, 250, 250, 250, 250),
        (0, 0, 0, 0, 0),
        (250, 250, 250, 250, 250),
        (249, 249, 249, 249, 249),
        (249, 249, 249, 249, 249),
    ]


def test_existing_custom_literature_subject_is_reused(tmp_path: Path) -> None:
    lit_packs = tuple(p for p, qs in SEED_PACKS.items() if any(q["subject_id"] == "lit" for q in qs))

    async def scenario() -> tuple[list[str], int, int]:
        settings = _make_settings(tmp_path)
        db = Database(settings)
        await db.connect()
        for pack in lit_packs:
            await db.execute(f"DELETE FROM questions WHERE id LIKE 'seed_{pack}_%'")
        await db.execute("DELETE FROM subjects WHERE id = 'lit'")
        keys = ", ".join(["'seed_subject_lit'", *(f"'seed_pack_{p}'" for p in lit_packs)])
        await db.execute(f"DELETE FROM system_settings WHERE key IN ({keys})")
        await db.execute(
            """
            INSERT INTO subjects (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order, created_at)
            VALUES ('sub_ngu_van_custom', 'Ngữ văn', '📚', '#8B5CF6', '#EDE9FE', 0, 0, 0, 10, '2026-01-01T00:00:00+07:00')
            """
        )
        await db.close()

        db = Database(settings)
        await db.connect()
        lit_rows = await db.fetch_all(
            "SELECT id FROM subjects WHERE id = 'lit' OR py_lower(trim(name)) IN ('văn học', 'ngữ văn', 'môn văn')"
        )
        custom_cnt = await db.fetch_one(
            "SELECT COUNT(*) AS c FROM questions WHERE subject_id = 'sub_ngu_van_custom'"
        )
        lit_cnt = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE subject_id = 'lit'")
        await db.close()
        return ([r["id"] for r in lit_rows], int(custom_cnt["c"]) if custom_cnt else 0, int(lit_cnt["c"]) if lit_cnt else 0)

    assert asyncio.run(scenario()) == (["sub_ngu_van_custom"], 450, 0)


def test_stem_and_extra_packs_are_well_formed() -> None:
    stem_counts = {"sci": 50, "phys": 50, "chem": 50, "bio": 50, "cs": 50, "tech": 50, "ai": 50, "music": 50}
    extra_counts = {"tech": 50, "ai": 50, "music": 50, "life": 50}
    specs = (
        ("grade6_stem_v1", "Lớp 6", stem_counts),
        ("grade7_stem_v1", "Lớp 7", stem_counts),
        ("grade8_stem_v1", "Lớp 8", stem_counts),
        ("grade9_stem_v1", "Lớp 9", stem_counts),
        ("grade1_extra_v1", "Lớp 1", extra_counts),
        ("grade2_extra_v1", "Lớp 2", extra_counts),
        ("grade3_extra_v1", "Lớp 3", extra_counts),
        ("grade4_extra_v1", "Lớp 4", extra_counts),
        ("grade5_extra_v1", "Lớp 5", extra_counts),
    )
    for pack_name, expected_grade, expected_counts in specs:
        pack = SEED_PACKS[pack_name]
        assert Counter(q["subject_id"] for q in pack) == expected_counts
        for sid in expected_counts:
            dist = Counter(q["answer_index"] for q in pack if q["subject_id"] == sid)
            assert dict(sorted(dist.items())) == {0: 13, 1: 13, 2: 12, 3: 12}, (
                f"Unbalanced answers in {pack_name}/{sid}: {dist}"
            )
        for q in pack:
            assert q["grade_group"] == expected_grade
            assert q["topic"].strip() and q["explain"].strip()
            opts = [o.strip().lower() for o in q["options"]]
            assert len(opts) == 4 and len(set(opts)) == 4, f"Bad options in {pack_name}: {q['prompt']}"
            assert q["answer_index"] in range(4)
            assert "tts_text" not in q


def test_new_subjects_and_stem_extra_packs_reach_existing_db_once(tmp_path: Path) -> None:
    new_sids = ("sci", "phys", "chem", "bio", "cs", "tech", "ai", "music", "life")
    new_packs = ("grade8_stem_v1", "grade9_stem_v1", "grade3_extra_v1", "grade4_extra_v1", "grade5_extra_v1")

    async def scenario() -> tuple[list[tuple[int, tuple[int, ...]]], bool]:
        settings = _make_settings(tmp_path)

        async def restart(*statements: str) -> tuple[int, tuple[int, ...]]:
            db = Database(settings)
            await db.connect()
            for sql in statements:
                await db.execute(sql)
            sid_placeholders = ", ".join(f"'{s}'" for s in new_sids)
            sub_row = await db.fetch_one(f"SELECT COUNT(*) AS c FROM subjects WHERE id IN ({sid_placeholders})")
            counts = []
            for p in new_packs:
                row = await db.fetch_one(f"SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_{p}_%'")
                counts.append(int(row["c"]) if row else -1)
            await db.close()
            return (int(sub_row["c"]) if sub_row else -1, tuple(counts))

        sid_list = ", ".join(f"'{s}'" for s in new_sids)
        key_list = ", ".join([*(f"'seed_subject_{s}'" for s in new_sids), *(f"'seed_pack_{p}'" for p in new_packs)])
        reset_sql = [
            *(f"DELETE FROM questions WHERE id LIKE 'seed_{p}_%'" for p in new_packs),
            f"DELETE FROM subjects WHERE id IN ({sid_list})",
            f"DELETE FROM system_settings WHERE key IN ({key_list})",
        ]
        delete_one_sql = [f"DELETE FROM questions WHERE id = 'seed_{p}_001'" for p in new_packs]
        states = [
            await restart(),
            await restart(*reset_sql),
            await restart(),
            await restart(*delete_one_sql),
            await restart(),
        ]
        await restart("DELETE FROM subjects WHERE id = 'music'")
        after_music_delete = await restart()
        return states, after_music_delete[0] == len(new_sids)

    states, music_still_present = asyncio.run(scenario())
    assert states == [
        (9, (400, 400, 200, 200, 200)),
        (0, (0, 0, 0, 0, 0)),
        (9, (400, 400, 200, 200, 200)),
        (9, (399, 399, 199, 199, 199)),
        (9, (399, 399, 199, 199, 199)),
    ]
    assert music_still_present is False


def test_grade1_2_extra_and_grade6_7_stem_packs_reach_existing_db_once(tmp_path: Path) -> None:
    new_packs = ("grade1_extra_v1", "grade2_extra_v1", "grade6_stem_v1", "grade7_stem_v1")

    async def scenario() -> list[tuple[int, ...]]:
        settings = _make_settings(tmp_path)

        async def restart(*statements: str) -> tuple[int, ...]:
            db = Database(settings)
            await db.connect()
            for sql in statements:
                await db.execute(sql)
            counts = []
            for p in new_packs:
                row = await db.fetch_one(f"SELECT COUNT(*) AS c FROM questions WHERE id LIKE 'seed_{p}_%'")
                counts.append(int(row["c"]) if row else -1)
            await db.close()
            return tuple(counts)

        reset_sql = [f"DELETE FROM questions WHERE id LIKE 'seed_{p}_%'" for p in new_packs]
        key_list = ", ".join(f"'seed_pack_{p}'" for p in new_packs)
        reset_sql.append(f"DELETE FROM system_settings WHERE key IN ({key_list})")
        delete_one_sql = [f"DELETE FROM questions WHERE id = 'seed_{p}_001'" for p in new_packs]
        return [
            await restart(),
            await restart(*reset_sql),
            await restart(),
            await restart(*delete_one_sql),
            await restart(),
        ]

    assert asyncio.run(scenario()) == [
        (200, 200, 400, 400),
        (0, 0, 0, 0),
        (200, 200, 400, 400),
        (199, 199, 399, 399),
        (199, 199, 399, 399),
    ]


def test_existing_custom_cs_and_tech_subjects_are_reused(tmp_path: Path) -> None:
    target_packs = (
        "grade1_extra_v1",
        "grade2_extra_v1",
        "grade3_extra_v1",
        "grade4_extra_v1",
        "grade5_extra_v1",
        "grade6_stem_v1",
        "grade7_stem_v1",
        "grade8_stem_v1",
        "grade9_stem_v1",
    )

    async def scenario() -> tuple[list[str], list[str], int, int, int, int]:
        settings = _make_settings(tmp_path)
        db = Database(settings)
        await db.connect()
        for pack in target_packs:
            await db.execute(f"DELETE FROM questions WHERE id LIKE 'seed_{pack}_%'")
        await db.execute("DELETE FROM subjects WHERE id IN ('cs', 'tech')")
        keys = ", ".join(["'seed_subject_cs'", "'seed_subject_tech'", *(f"'seed_pack_{p}'" for p in target_packs)])
        await db.execute(f"DELETE FROM system_settings WHERE key IN ({keys})")
        await db.execute(
            """
            INSERT INTO subjects (id, name, icon, color, bg, tts_enabled, is_builtin, has_generator, sort_order, created_at)
            VALUES
              ('sub_tin_h_c_72758a', 'Tin học', '💻', '#4F46E5', '#E0E7FF', 0, 0, 0, 10, '2026-01-01T00:00:00+07:00'),
              ('sub_c_ng_ngh_6332fb', 'Công nghệ', '⚙️', '#D97706', '#FEF3C7', 0, 0, 0, 11, '2026-01-01T00:00:00+07:00')
            """
        )
        await db.close()

        db = Database(settings)
        await db.connect()
        cs_rows = await db.fetch_all("SELECT id FROM subjects WHERE id = 'cs' OR py_lower(trim(name)) IN ('tin học', 'môn tin')")
        tech_rows = await db.fetch_all(
            "SELECT id FROM subjects WHERE id = 'tech' OR py_lower(trim(name)) IN ('công nghệ', 'môn công nghệ')"
        )
        custom_cs = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE subject_id = 'sub_tin_h_c_72758a'")
        custom_tech = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE subject_id = 'sub_c_ng_ngh_6332fb'")
        default_cs = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE subject_id = 'cs'")
        default_tech = await db.fetch_one("SELECT COUNT(*) AS c FROM questions WHERE subject_id = 'tech'")
        await db.close()
        return (
            [r["id"] for r in cs_rows],
            [r["id"] for r in tech_rows],
            int(custom_cs["c"]) if custom_cs else 0,
            int(custom_tech["c"]) if custom_tech else 0,
            int(default_cs["c"]) if default_cs else 0,
            int(default_tech["c"]) if default_tech else 0,
        )

    assert asyncio.run(scenario()) == (["sub_tin_h_c_72758a"], ["sub_c_ng_ngh_6332fb"], 200, 450, 0, 0)
