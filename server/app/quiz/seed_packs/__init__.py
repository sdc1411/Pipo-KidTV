from __future__ import annotations

from typing import Any

from app.quiz.seed_packs.g1_eng import G1_ENG
from app.quiz.seed_packs.g1_geo import G1_GEO
from app.quiz.seed_packs.g1_hist import G1_HIST
from app.quiz.seed_packs.g1_lit import G1_LIT
from app.quiz.seed_packs.g1_math import G1_MATH
from app.quiz.seed_packs.g2_eng import G2_ENG
from app.quiz.seed_packs.g2_geo import G2_GEO
from app.quiz.seed_packs.g2_hist import G2_HIST
from app.quiz.seed_packs.g2_lit import G2_LIT
from app.quiz.seed_packs.g2_math import G2_MATH
from app.quiz.seed_packs.g3_eng import G3_ENG
from app.quiz.seed_packs.g3_geo import G3_GEO
from app.quiz.seed_packs.g3_hist import G3_HIST
from app.quiz.seed_packs.g3_lit import G3_LIT
from app.quiz.seed_packs.g3_math import G3_MATH
from app.quiz.seed_packs.g4_eng import G4_ENG
from app.quiz.seed_packs.g4_geo import G4_GEO
from app.quiz.seed_packs.g4_hist import G4_HIST
from app.quiz.seed_packs.g4_lit import G4_LIT
from app.quiz.seed_packs.g4_math import G4_MATH
from app.quiz.seed_packs.g5_eng import G5_ENG
from app.quiz.seed_packs.g5_geo import G5_GEO
from app.quiz.seed_packs.g5_hist import G5_HIST
from app.quiz.seed_packs.g5_lit import G5_LIT
from app.quiz.seed_packs.g5_math import G5_MATH
from app.quiz.seed_packs.g6_eng import G6_ENG
from app.quiz.seed_packs.g6_geo import G6_GEO
from app.quiz.seed_packs.g6_hist import G6_HIST
from app.quiz.seed_packs.g6_lit import G6_LIT
from app.quiz.seed_packs.g6_math import G6_MATH
from app.quiz.seed_packs.g7_eng import G7_ENG
from app.quiz.seed_packs.g7_geo import G7_GEO
from app.quiz.seed_packs.g7_hist import G7_HIST
from app.quiz.seed_packs.g7_lit import G7_LIT
from app.quiz.seed_packs.g7_math import G7_MATH
from app.quiz.seed_packs.g8_eng import G8_ENG
from app.quiz.seed_packs.g8_geo import G8_GEO
from app.quiz.seed_packs.g8_hist import G8_HIST
from app.quiz.seed_packs.g8_lit import G8_LIT
from app.quiz.seed_packs.g8_math import G8_MATH
from app.quiz.seed_packs.g9_eng import G9_ENG
from app.quiz.seed_packs.g9_geo import G9_GEO
from app.quiz.seed_packs.g9_hist import G9_HIST
from app.quiz.seed_packs.g9_lit import G9_LIT
from app.quiz.seed_packs.g9_math import G9_MATH

GRADE1_V1: list[dict[str, Any]] = [*G1_MATH, *G1_ENG, *G1_HIST, *G1_GEO, *G1_LIT]
GRADE2_V1: list[dict[str, Any]] = [*G2_MATH, *G2_ENG, *G2_HIST, *G2_GEO, *G2_LIT]
GRADE3_V1: list[dict[str, Any]] = [*G3_MATH, *G3_ENG, *G3_HIST, *G3_GEO, *G3_LIT]
GRADE4_V1: list[dict[str, Any]] = [*G4_MATH, *G4_ENG, *G4_HIST, *G4_GEO, *G4_LIT]
GRADE5_V1: list[dict[str, Any]] = [*G5_MATH, *G5_ENG, *G5_HIST, *G5_GEO, *G5_LIT]
GRADE6_V1: list[dict[str, Any]] = [*G6_MATH, *G6_ENG, *G6_HIST, *G6_GEO, *G6_LIT]
GRADE7_V1: list[dict[str, Any]] = [*G7_MATH, *G7_ENG, *G7_HIST, *G7_GEO, *G7_LIT]
GRADE8_V2: list[dict[str, Any]] = [*G8_MATH, *G8_ENG, *G8_HIST, *G8_GEO, *G8_LIT]
GRADE9_V1: list[dict[str, Any]] = [*G9_MATH, *G9_ENG, *G9_HIST, *G9_GEO, *G9_LIT]

__all__ = [
    "GRADE1_V1",
    "GRADE2_V1",
    "GRADE3_V1",
    "GRADE4_V1",
    "GRADE5_V1",
    "GRADE6_V1",
    "GRADE7_V1",
    "GRADE8_V2",
    "GRADE9_V1",
]
