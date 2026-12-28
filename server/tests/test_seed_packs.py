"""Question packs added in an update reach databases that are already in use, exactly once."""

from __future__ import annotations

import asyncio
from collections import Counter
from pathlib import Path

from app.config import Settings
from app.db.database import Database
from app.quiz.engine import generate_quiz_pack
from app.quiz.seed_bank import SEED_PACKS, SEED_QUESTIONS

PACK = SEED_PACKS["grade8_v1"]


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
