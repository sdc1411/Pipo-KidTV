from __future__ import annotations

from typing import Any

from app.quiz.seed_packs.g1_ai import G1_AI
from app.quiz.seed_packs.g1_eng import G1_ENG
from app.quiz.seed_packs.g1_geo import G1_GEO
from app.quiz.seed_packs.g1_hist import G1_HIST
from app.quiz.seed_packs.g1_life import G1_LIFE
from app.quiz.seed_packs.g1_lit import G1_LIT
from app.quiz.seed_packs.g1_math import G1_MATH
from app.quiz.seed_packs.g1_music import G1_MUSIC
from app.quiz.seed_packs.g1_tech import G1_TECH
from app.quiz.seed_packs.g2_ai import G2_AI
from app.quiz.seed_packs.g2_eng import G2_ENG
from app.quiz.seed_packs.g2_geo import G2_GEO
from app.quiz.seed_packs.g2_hist import G2_HIST
from app.quiz.seed_packs.g2_life import G2_LIFE
from app.quiz.seed_packs.g2_lit import G2_LIT
from app.quiz.seed_packs.g2_math import G2_MATH
from app.quiz.seed_packs.g2_music import G2_MUSIC
from app.quiz.seed_packs.g2_tech import G2_TECH
from app.quiz.seed_packs.g3_ai import G3_AI
from app.quiz.seed_packs.g3_eng import G3_ENG
from app.quiz.seed_packs.g3_geo import G3_GEO
from app.quiz.seed_packs.g3_hist import G3_HIST
from app.quiz.seed_packs.g3_life import G3_LIFE
from app.quiz.seed_packs.g3_lit import G3_LIT
from app.quiz.seed_packs.g3_math import G3_MATH
from app.quiz.seed_packs.g3_music import G3_MUSIC
from app.quiz.seed_packs.g3_tech import G3_TECH
from app.quiz.seed_packs.g4_ai import G4_AI
from app.quiz.seed_packs.g4_eng import G4_ENG
from app.quiz.seed_packs.g4_geo import G4_GEO
from app.quiz.seed_packs.g4_hist import G4_HIST
from app.quiz.seed_packs.g4_life import G4_LIFE
from app.quiz.seed_packs.g4_lit import G4_LIT
from app.quiz.seed_packs.g4_math import G4_MATH
from app.quiz.seed_packs.g4_music import G4_MUSIC
from app.quiz.seed_packs.g4_tech import G4_TECH
from app.quiz.seed_packs.g5_ai import G5_AI
from app.quiz.seed_packs.g5_eng import G5_ENG
from app.quiz.seed_packs.g5_geo import G5_GEO
from app.quiz.seed_packs.g5_hist import G5_HIST
from app.quiz.seed_packs.g5_life import G5_LIFE
from app.quiz.seed_packs.g5_lit import G5_LIT
from app.quiz.seed_packs.g5_math import G5_MATH
from app.quiz.seed_packs.g5_music import G5_MUSIC
from app.quiz.seed_packs.g5_tech import G5_TECH
from app.quiz.seed_packs.g6_ai import G6_AI
from app.quiz.seed_packs.g6_bio import G6_BIO
from app.quiz.seed_packs.g6_chem import G6_CHEM
from app.quiz.seed_packs.g6_cs import G6_CS
from app.quiz.seed_packs.g6_eng import G6_ENG
from app.quiz.seed_packs.g6_geo import G6_GEO
from app.quiz.seed_packs.g6_hist import G6_HIST
from app.quiz.seed_packs.g6_lit import G6_LIT
from app.quiz.seed_packs.g6_math import G6_MATH
from app.quiz.seed_packs.g6_music import G6_MUSIC
from app.quiz.seed_packs.g6_phys import G6_PHYS
from app.quiz.seed_packs.g6_sci import G6_SCI
from app.quiz.seed_packs.g6_tech import G6_TECH
from app.quiz.seed_packs.g7_ai import G7_AI
from app.quiz.seed_packs.g7_bio import G7_BIO
from app.quiz.seed_packs.g7_chem import G7_CHEM
from app.quiz.seed_packs.g7_cs import G7_CS
from app.quiz.seed_packs.g7_eng import G7_ENG
from app.quiz.seed_packs.g7_geo import G7_GEO
from app.quiz.seed_packs.g7_hist import G7_HIST
from app.quiz.seed_packs.g7_lit import G7_LIT
from app.quiz.seed_packs.g7_math import G7_MATH
from app.quiz.seed_packs.g7_music import G7_MUSIC
from app.quiz.seed_packs.g7_phys import G7_PHYS
from app.quiz.seed_packs.g7_sci import G7_SCI
from app.quiz.seed_packs.g7_tech import G7_TECH
from app.quiz.seed_packs.g8_ai import G8_AI
from app.quiz.seed_packs.g8_bio import G8_BIO
from app.quiz.seed_packs.g8_chem import G8_CHEM
from app.quiz.seed_packs.g8_cs import G8_CS
from app.quiz.seed_packs.g8_eng import G8_ENG
from app.quiz.seed_packs.g8_geo import G8_GEO
from app.quiz.seed_packs.g8_hist import G8_HIST
from app.quiz.seed_packs.g8_lit import G8_LIT
from app.quiz.seed_packs.g8_math import G8_MATH
from app.quiz.seed_packs.g8_music import G8_MUSIC
from app.quiz.seed_packs.g8_phys import G8_PHYS
from app.quiz.seed_packs.g8_sci import G8_SCI
from app.quiz.seed_packs.g8_tech import G8_TECH
from app.quiz.seed_packs.g9_ai import G9_AI
from app.quiz.seed_packs.g9_bio import G9_BIO
from app.quiz.seed_packs.g9_chem import G9_CHEM
from app.quiz.seed_packs.g9_cs import G9_CS
from app.quiz.seed_packs.g9_eng import G9_ENG
from app.quiz.seed_packs.g9_geo import G9_GEO
from app.quiz.seed_packs.g9_hist import G9_HIST
from app.quiz.seed_packs.g9_lit import G9_LIT
from app.quiz.seed_packs.g9_math import G9_MATH
from app.quiz.seed_packs.g9_music import G9_MUSIC
from app.quiz.seed_packs.g9_phys import G9_PHYS
from app.quiz.seed_packs.g9_sci import G9_SCI
from app.quiz.seed_packs.g9_tech import G9_TECH

GRADE1_V1: list[dict[str, Any]] = [*G1_MATH, *G1_ENG, *G1_HIST, *G1_GEO, *G1_LIT]
GRADE2_V1: list[dict[str, Any]] = [*G2_MATH, *G2_ENG, *G2_HIST, *G2_GEO, *G2_LIT]
GRADE3_V1: list[dict[str, Any]] = [*G3_MATH, *G3_ENG, *G3_HIST, *G3_GEO, *G3_LIT]
GRADE4_V1: list[dict[str, Any]] = [*G4_MATH, *G4_ENG, *G4_HIST, *G4_GEO, *G4_LIT]
GRADE5_V1: list[dict[str, Any]] = [*G5_MATH, *G5_ENG, *G5_HIST, *G5_GEO, *G5_LIT]
GRADE6_V1: list[dict[str, Any]] = [*G6_MATH, *G6_ENG, *G6_HIST, *G6_GEO, *G6_LIT]
GRADE7_V1: list[dict[str, Any]] = [*G7_MATH, *G7_ENG, *G7_HIST, *G7_GEO, *G7_LIT]
GRADE8_V2: list[dict[str, Any]] = [*G8_MATH, *G8_ENG, *G8_HIST, *G8_GEO, *G8_LIT]
GRADE9_V1: list[dict[str, Any]] = [*G9_MATH, *G9_ENG, *G9_HIST, *G9_GEO, *G9_LIT]
GRADE6_STEM_V1: list[dict[str, Any]] = [*G6_SCI, *G6_PHYS, *G6_CHEM, *G6_BIO, *G6_CS, *G6_TECH, *G6_AI, *G6_MUSIC]
GRADE7_STEM_V1: list[dict[str, Any]] = [*G7_SCI, *G7_PHYS, *G7_CHEM, *G7_BIO, *G7_CS, *G7_TECH, *G7_AI, *G7_MUSIC]
GRADE8_STEM_V1: list[dict[str, Any]] = [*G8_SCI, *G8_PHYS, *G8_CHEM, *G8_BIO, *G8_CS, *G8_TECH, *G8_AI, *G8_MUSIC]
GRADE9_STEM_V1: list[dict[str, Any]] = [*G9_SCI, *G9_PHYS, *G9_CHEM, *G9_BIO, *G9_CS, *G9_TECH, *G9_AI, *G9_MUSIC]
GRADE1_EXTRA_V1: list[dict[str, Any]] = [*G1_TECH, *G1_AI, *G1_MUSIC, *G1_LIFE]
GRADE2_EXTRA_V1: list[dict[str, Any]] = [*G2_TECH, *G2_AI, *G2_MUSIC, *G2_LIFE]
GRADE3_EXTRA_V1: list[dict[str, Any]] = [*G3_TECH, *G3_AI, *G3_MUSIC, *G3_LIFE]
GRADE4_EXTRA_V1: list[dict[str, Any]] = [*G4_TECH, *G4_AI, *G4_MUSIC, *G4_LIFE]
GRADE5_EXTRA_V1: list[dict[str, Any]] = [*G5_TECH, *G5_AI, *G5_MUSIC, *G5_LIFE]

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
    "GRADE6_STEM_V1",
    "GRADE7_STEM_V1",
    "GRADE8_STEM_V1",
    "GRADE9_STEM_V1",
    "GRADE1_EXTRA_V1",
    "GRADE2_EXTRA_V1",
    "GRADE3_EXTRA_V1",
    "GRADE4_EXTRA_V1",
    "GRADE5_EXTRA_V1",
]
