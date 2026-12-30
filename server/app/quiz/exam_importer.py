from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
import time
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from app.quiz.ai_generator import _extract_json_array, call_with_fallback
from app.quiz.grades import normalize_grade
from app.quiz.importer import parse_questions_payload

logger = logging.getLogger(__name__)

MAX_DOCX_UNPACKED_BYTES = 100 * 1024 * 1024
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_V_NS = "urn:schemas-microsoft-com:vml"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

_ALLOWED_IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

_SUBJECT_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("tiếng anh", "tieng anh", "english", "reading", "writing", "listening", "speaking"), "Tiếng Anh"),
    (("tin học", "tin hoc", "tinhoc", "informatics", "computer"), "Tin học"),
    (("trí tuệ nhân tạo", "tri tue nhan tao"), "Trí tuệ nhân tạo"),
    (("công nghệ", "cong nghe", "congnghe"), "Công nghệ"),
    (("tự nhiên", "tu nhien", "tnxh"), "Tự nhiên & Xã hội"),
    (("khoa học tự nhiên", "khoa hoc tu nhien", "khtn"), "Khoa học tự nhiên"),
    (("khoa học", "khoa hoc", "science"), "Khoa học"),
    (("lịch sử", "lich su", "history"), "Lịch sử"),
    (("địa lý", "dia ly", "địa lí", "dia li", "geography"), "Địa lý"),
    (("đạo đức", "dao duc"), "Đạo đức"),
    (("kỹ năng sống", "ky nang song", "kĩ năng sống", "ki nang song"), "Kỹ năng sống"),
    (("âm nhạc", "am nhac", "music"), "Âm nhạc"),
    (("văn học", "van hoc", "ngữ văn", "ngu van", "literature"), "Văn học"),
    (("tiếng việt", "tieng viet"), "Tiếng Việt"),
    (("vật lý", "vat ly", "vật lí", "vat li", "physics"), "Vật lý"),
    (("hóa học", "hoá học", "hoa hoc", "chemistry"), "Hóa học"),
    (("sinh học", "sinh hoc", "biology"), "Sinh học"),
    (("toán", "toan", "detoan", "math"), "Toán"),
]

_VISUAL_CUE_RE = re.compile(
    r"(hình\s*(bên|dưới|trên|ảnh|minh\s*họa|sau)|nhìn\s*hình|quan\s*sát\s*(hình|tranh|ảnh|và\s*cho\s*biết)|"
    r"biểu\s*đồ|nhiệt\s*kế|biển\s*báo|đồng\s*hồ\s*chỉ|picture|illustration|look\s+at\s+the\s+(picture|image|photo|chart)|"
    r"shown\s+(below|above)|following\s+(picture|image))",
    re.IGNORECASE,
)

_IMG_TOKEN_RE = re.compile(r"\[IMAGE:(img_\d+)\]")
# "Câu 1:", "M2-Câu 5.", "Bài 2a.", "Bài 3+4:", "Câu 7" alone, or "Câu 29 Khi..." with the dot forgotten.
_QUESTION_START_RE = re.compile(
    r"^\s*(?:M\d+\s*[-–.:]?\s*)?(?i:Câu|Question|Bài)\s*(\d{1,3})[a-z]?(?:\s*\+\s*\d{1,3})?"
    r"(?:\s*[:.)\-–]\s*|\s+(?=[A-ZĐÂĂÊÔƠƯÁÀẢÃẠÉÍÓÚÝỞ(\"“])|\s*$)(.*)$"
)
_NUMBERED_START_RE = re.compile(r"^\s*(\d{1,3})\s*[.)]\s+(.*)$")
# The space after the dot may be missing before a digit or a capital ("d.566"), but not in "8 a.m.".
_OPT_MARKER_RE = re.compile(r"(?:(?<=^)|(?<=[\s;,|]))([A-Da-d])\s*[.)](?:\s+|(?=[0-9A-ZĐÂĂÊÔƠƯ]))")
_ANSWER_KEY_RE = re.compile(
    r"(?:Đáp\s*án(?:\s*đúng)?|Đ/\s*[áa]n?|Answer|Key)\s*[:\-]\s*([A-Da-d])\b",
    re.IGNORECASE,
)
_ANSWER_LETTERS = {"A": 0, "B": 1, "C": 2, "D": 3}
_PAGE_MARKER_RE = re.compile(r"^--- Trang (\d+) ---$")
# Lines that end the question above them: "TỰ LUẬN", "II. Tự luận (6 điểm)", "ĐỀ 8", "Đề 2: ...", "----- ***** -----".
_SECTION_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:(?:[IVX]+|[A-D])\s*[.):/]\s*)?(?:PHẦN\s+(?:[IVX\d]+\s*[.):/]?\s*)?)?(?:TỰ LUẬN|TRẮC NGHIỆM|THỰC HÀNH|MỨC\s*\d+)\b.{0,40}"
    r"|(?:[IVX]+\s*[.):/]\s*(?i:phần\s+)?|(?i:phần\s+)(?:[IVX\d]+\s*[.):/]?\s*)?)(?i:tự luận|trắc nghiệm|thực hành)\b.{0,40}"
    r"|ĐỀ\s+(?:SỐ\s+)?\d+\b.{0,40}"
    r"|(?i:đề)\s+(?i:số\s+)?\d+\s*(?:[:.].*)?"
    r"|[-–—*=]{4,}.*"
    r")$"
)
_ESSAY_HEADING_RE = re.compile(r"tự luận|thực hành", re.IGNORECASE)
_FILL_IN_LINE_RE = re.compile(r"^[\s.…]+$")
# Exercises whose a/b/c/d are parts to work out or to connect, not choices.
_NOT_CHOICE_RE = re.compile(
    r"đặt\s+tính\s+rồi|\b(?:nối|ghép)\s+(?:mỗi|cột|phép|kết\s+quả|các|nội\s+dung|hình|từ|tên)\b", re.IGNORECASE
)
_PAIRING_RE = re.compile(r"\d\s*[-–→]\s*[a-zđ]\b", re.IGNORECASE)
# "Đúng ghi Đ, sai ghi S": lettered statements, not four choices.
_TRUE_FALSE_RE = re.compile(r"đúng\s+(?:thì\s+)?ghi\s+[\"“']?đ\b|sai\s+(?:thì\s+)?ghi\s+[\"“']?s\b", re.IGNORECASE)
# Box characters of the Wingdings/Symbol fonts, and the hole a drawn box leaves in "42 :   = 7".
_BOX_CHARS = str.maketrans({"\xa0": " ", "\uf0a3": "☐", "\uf06f": "☐", "\uf0a8": "☐", "\uf071": "☐"})
_MISSING_BOX_RE = re.compile(r"(?<=\d)\s*[+\-−–:×x*]\s+(?==\s*\d)")
_BOLD_FONT_RE = re.compile(r"bold|black|heavy", re.IGNORECASE)

_RED_HEX_SET = {"FF0000", "EE0000", "E00000", "D00000", "C00000", "CC0000", "DC2626", "EF4444", "E41E66"}


@dataclass
class LineMeta:
    text: str
    highlighted_letters: set[str] = field(default_factory=set)


@dataclass
class ExtractedDocument:
    source_type: str  # docx | pdf | image | csv | json | text
    text: str
    lines: list[LineMeta] = field(default_factory=list)
    images: dict[str, str] = field(default_factory=dict)  # img_1 -> /api/media/...
    page_count: int | None = None
    pages_processed: list[int] = field(default_factory=list)
    needs_multimodal: bool = False
    warnings: list[str] = field(default_factory=list)
    raw_media_bytes: bytes | None = None
    raw_media_mime: str | None = None
    media_dir: Path | None = None
    # Where each picture sits on its page: img_1 -> (page, left, top, right, bottom), 0..1 from the top left.
    image_boxes: dict[str, tuple[int, float, float, float, float]] = field(default_factory=dict)


def suggest_metadata_from_filename(filename: str) -> dict[str, str | None]:
    """Infer grade (Lớp 1..9), subject name, and clean exam pack label from filename."""
    stem = Path(filename or "").stem
    cleaned = re.sub(r"[_]+", " ", stem)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    low = cleaned.lower()

    detected_subject: str | None = None
    for keywords, label in _SUBJECT_KEYWORDS:
        if any(kw in low for kw in keywords):
            detected_subject = label
            break

    detected_grade: str | None = None
    # Explicit "lớp 3" / "lop 3" / "khối 3" / "grade 3" (require word boundary so "hk1" won't match "k1")
    m_explicit = re.search(r"(?<![a-z0-9])(?:lớp|lop|khối|khoi|grade|k)\s*([1-9])(?![0-9])", low)
    if m_explicit:
        detected_grade = f"Lớp {m_explicit.group(1)}"
    else:
        # Number right after a subject word (e.g., "TIN HỌC 3 gui Gv co 3 muc", "CÔNG NGHỆ 3")
        m_sub_num = re.search(
            r"(?:toán|toan|tiếng\s*anh|tieng\s*anh|tin\s*học|tin\s*hoc|công\s*nghệ|cong\s*nghe|"
            r"khoa\s*học|khoa\s*hoc|lịch\s*sử|lich\s*su|địa\s*lý|dia\s*ly|tiếng\s*việt|tieng\s*viet|"
            r"vật\s*lý|hóa\s*học|sinh\s*học)\s*([1-9])(?![0-9])",
            low,
        )
        if m_sub_num:
            detected_grade = f"Lớp {m_sub_num.group(1)}"

    # Strip trailing teacher notes like "gui Gv co 3 muc" if keeping concise pack name
    pack_label = re.sub(r"\s+", " ", cleaned).strip(" -–_")
    if len(pack_label) > 80:
        pack_label = pack_label[:80].rstrip()
    return {
        "detected_grade": detected_grade,
        "detected_subject_name": detected_subject,
        "suggested_exam_pack": pack_label or "Đề ôn thi",
    }


def _save_media_bytes(media_dir: Path, data: bytes, ext_or_mime: str) -> tuple[str, str] | None:
    if not data or len(data) < 64:
        return None
    low = ext_or_mime.lower().strip()
    if low in _EXT_BY_MIME:
        ext = _EXT_BY_MIME[low]
    else:
        ext = low if low.startswith(".") else f".{low}"
    if ext == ".jpeg":
        ext = ".jpg"
    if ext not in _ALLOWED_IMG_EXTS:
        return None
    media_dir.mkdir(parents=True, exist_ok=True)
    fname = f"imp_{uuid.uuid4().hex[:12]}{ext}"
    (media_dir / fname).write_bytes(data)
    return fname, f"/api/media/{fname}"


_IMPORTED_MEDIA_RE = re.compile(r"^imp_[0-9a-f]{12}\.[a-z]+$")
ORPHAN_MEDIA_MAX_AGE_SEC = 7 * 24 * 3600


def remove_orphan_media(media_dir: Path, used_urls: set[str]) -> int:
    """Delete imported pictures that no question uses.

    Pictures are saved when an exam is analysed, before the parent confirms the questions, so
    recent files are kept: they may belong to an import that is still being reviewed.
    """
    if not media_dir.is_dir():
        return 0
    used_names = {url.rsplit("/", 1)[-1] for url in used_urls}
    cutoff = time.time() - ORPHAN_MEDIA_MAX_AGE_SEC
    removed = 0
    for path in media_dir.iterdir():
        if path.name in used_names or not _IMPORTED_MEDIA_RE.match(path.name):
            continue
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError as exc:
            logger.warning("Could not remove unused picture %s: %s", path.name, exc)
    return removed


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _is_red_hex(hex_val: str | None) -> bool:
    if not hex_val:
        return False
    h = hex_val.strip().lstrip("#").upper()
    if h in _RED_HEX_SET:
        return True
    if len(h) == 6 and re.fullmatch(r"[0-9A-F]{6}", h):
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return r >= 180 and g <= 95 and b <= 110
    return False


_Style = frozenset[str]
_PLAIN: _Style = frozenset()


def _run_style(run_el: ET.Element) -> _Style:
    """How a run stands out: any of bold, underline, red, highlight."""
    rpr = run_el.find(f"{{{_W_NS}}}rPr")
    if rpr is None:
        return _PLAIN

    def value(tag: str, default: str) -> str | None:
        el = rpr.find(f"{{{_W_NS}}}{tag}")
        return None if el is None else (el.attrib.get(f"{{{_W_NS}}}val") or default).lower()

    style: set[str] = set()
    if value("b", "1") not in (None, "0", "false", "off"):
        style.add("bold")
    if value("u", "single") not in (None, "none", "0", "false"):
        style.add("underline")
    if _is_red_hex(value("color", "")):
        style.add("red")
    if value("highlight", "none") not in (None, "none", "white"):
        style.add("highlight")
    return frozenset(style)


@dataclass
class _StyledLine:
    text: str
    styles: list[_Style]  # one per non-space character


def _mark_docx_answers(lines: list[_StyledLine]) -> list[LineMeta]:
    """Find the options that stand out from the other options of the same question.

    Comparing whole questions matters: many exams print every "A." in bold, or a full question in red.
    """
    out = [LineMeta(text=ln.text) for ln in lines]
    # (line, letter, styles of the option text, styles of the letter itself)
    group: list[tuple[int, str, set[str], set[str]]] = []

    def common(styles: list[_Style]) -> set[str]:
        return {k for k in ("bold", "underline", "red", "highlight") if styles
                and sum(k in s for s in styles) >= 0.6 * len(styles)}  # fmt: skip

    def close_group() -> None:
        if len(group) >= 3:
            for which in (2, 3):
                marked: set[int] = set()
                for kind in ("bold", "underline", "red", "highlight"):
                    having = {i for i, entry in enumerate(group) if kind in entry[which]}  # type: ignore[operator]
                    if len(having) < len(group):
                        marked |= having
                if marked:
                    for i in marked:
                        out[group[i][0]].highlighted_letters.add(group[i][1])
                    break
        group.clear()

    for idx, line in enumerate(lines):
        if _QUESTION_START_RE.match(line.text) or _SECTION_HEADING_RE.match(line.text):
            close_group()
        for letter, start, body, end in _option_spans(line.text):
            if letter == "A" and group:
                close_group()
            at = [len(re.sub(r"\s", "", line.text[:pos])) for pos in (start, body, end)]
            text_styles = [] if _IMG_TOKEN_RE.fullmatch(line.text[body:end].strip()) else line.styles[at[1] : at[2]]
            group.append((idx, letter, common(text_styles), common(line.styles[at[0] : at[0] + 1])))
    close_group()
    return out


def _int_to_label(number: int, fmt: str) -> str:
    if fmt in ("lowerLetter", "upperLetter"):
        letter = chr(ord("a") + (number - 1) % 26) * ((number - 1) // 26 + 1)
        return letter.upper() if fmt == "upperLetter" else letter
    if fmt in ("lowerRoman", "upperRoman"):
        roman = ""
        for value, sign in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
            while number >= value:
                roman += sign
                number -= value
        return roman.upper() if fmt == "upperRoman" else roman
    return str(number)


class _DocxNumbering:
    """Labels Word prints by itself ("a.", "Câu 1:"). They are not part of the paragraph text."""

    def __init__(self, numbering_xml: bytes | None) -> None:
        self._levels: dict[str, dict[int, tuple[int, str, str]]] = {}
        self._nums: dict[str, tuple[str, dict[int, int]]] = {}
        self._counters: dict[str, dict[int, int]] = {}
        self._restarted: set[tuple[str, int]] = set()
        if not numbering_xml:
            return

        def val(el: ET.Element | None, default: str) -> str:
            return default if el is None else el.attrib.get(f"{{{_W_NS}}}val", default)

        root = ET.fromstring(numbering_xml)
        for abstract in root.findall(f"{{{_W_NS}}}abstractNum"):
            self._levels[abstract.attrib.get(f"{{{_W_NS}}}abstractNumId", "")] = {
                int(lvl.attrib.get(f"{{{_W_NS}}}ilvl", "0")): (
                    int(val(lvl.find(f"{{{_W_NS}}}start"), "1")),
                    val(lvl.find(f"{{{_W_NS}}}numFmt"), "decimal"),
                    val(lvl.find(f"{{{_W_NS}}}lvlText"), ""),
                )
                for lvl in abstract.findall(f"{{{_W_NS}}}lvl")
            }
        for num in root.findall(f"{{{_W_NS}}}num"):
            restarts = {
                int(o.attrib.get(f"{{{_W_NS}}}ilvl", "0")): int(val(o.find(f"{{{_W_NS}}}startOverride"), "1"))
                for o in num.findall(f"{{{_W_NS}}}lvlOverride")
                if o.find(f"{{{_W_NS}}}startOverride") is not None
            }
            self._nums[num.attrib.get(f"{{{_W_NS}}}numId", "")] = (
                val(num.find(f"{{{_W_NS}}}abstractNumId"), ""),
                restarts,
            )

    def next_label(self, p_el: ET.Element) -> str:
        num_pr = p_el.find(f"{{{_W_NS}}}pPr/{{{_W_NS}}}numPr")
        num_el = num_pr.find(f"{{{_W_NS}}}numId") if num_pr is not None else None
        if num_pr is None or num_el is None:
            return ""
        num_id = num_el.attrib.get(f"{{{_W_NS}}}val", "")
        lvl_el = num_pr.find(f"{{{_W_NS}}}ilvl")
        level = int(lvl_el.attrib.get(f"{{{_W_NS}}}val", "0")) if lvl_el is not None else 0
        abstract_id, restarts = self._nums.get(num_id, ("", {}))
        levels = self._levels.get(abstract_id, {})
        if level not in levels:
            return ""
        counters = self._counters.setdefault(abstract_id, {})
        if level in restarts and (num_id, level) not in self._restarted:
            self._restarted.add((num_id, level))
            counters[level] = restarts[level]
        else:
            counters[level] = counters[level] + 1 if level in counters else levels[level][0]
        for deeper in [k for k in counters if k > level]:
            del counters[deeper]
        if levels[level][1] in ("bullet", "none"):
            return ""

        def number(m: re.Match[str]) -> str:
            ref = int(m.group(1)) - 1
            start, fmt, _text = levels.get(ref, (1, "decimal", ""))
            return _int_to_label(counters.get(ref, start), fmt)

        return re.sub(r"%(\d)", number, levels[level][2]).strip()


def _clean_chars(text: str) -> str:
    """Accents in one piece (some files store "ó" as "o" plus an accent) and readable box characters."""
    return unicodedata.normalize("NFC", text).translate(_BOX_CHARS)


def _crop_picture(data: bytes, crop: tuple[float, ...], suffix: str) -> tuple[bytes, str]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as src:
            left, top, right, bottom = (min(max(v, 0.0), 0.95) for v in crop)
            box = (round(left * src.width), round(top * src.height), round((1 - right) * src.width), round((1 - bottom) * src.height))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                return data, suffix
            buf = io.BytesIO()
            src.convert("RGBA").crop(box).save(buf, format="PNG", optimize=True)
        return buf.getvalue(), ".png"
    except Exception as exc:
        logger.warning("Could not crop a picture: %s", exc)
        return data, suffix


def _is_blank_box(data: bytes) -> bool:
    """A picture of an empty square, which exams use as "fill in here"."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as src:
            rgba = src.convert("RGBA")
        flat = Image.new("RGBA", rgba.size, "white")
        flat.alpha_composite(rgba)
        gray = flat.convert("L")
    except Exception:
        return False
    w, h = gray.size
    if w < 8 or h < 8 or max(w, h) > 4 * min(w, h):
        return False
    dx, dy = max(1, w // 5), max(1, h // 5)
    if gray.crop((dx, dy, w - dx, h - dy)).getextrema()[0] < 235:
        return False
    sides = ((0, h // 3, dx, 2 * h // 3), (w - dx, h // 3, w, 2 * h // 3),
             (w // 3, 0, 2 * w // 3, dy), (w // 3, h - dy, 2 * w // 3, h))  # fmt: skip
    return all(gray.crop(side).getextrema()[0] < 140 for side in sides)


def _omml_to_text(el: ET.Element) -> str:
    """Convert Word OMML (m:oMath) elements into readable plain math text."""
    tag = _local_tag(el.tag)
    if tag == "t":
        return el.text or ""
    if tag == "f":  # fraction
        num_el = el.find(f"{{{_M_NS}}}num")
        den_el = el.find(f"{{{_M_NS}}}den")
        num = _omml_to_text(num_el).strip() if num_el is not None else ""
        den = _omml_to_text(den_el).strip() if den_el is not None else ""
        num_s = f"({num})" if any(op in num for op in ("+", "-", " ")) and len(num) > 2 else num
        den_s = f"({den})" if any(op in den for op in ("+", "-", " ")) and len(den) > 2 else den
        return f"{num_s}/{den_s}" if den_s else num_s
    if tag == "sSup":
        e_el = el.find(f"{{{_M_NS}}}e")
        sup_el = el.find(f"{{{_M_NS}}}sup")
        base = _omml_to_text(e_el).strip() if e_el is not None else ""
        sup = _omml_to_text(sup_el).strip() if sup_el is not None else ""
        return f"{base}^{sup}" if sup else base
    if tag == "sSub":
        e_el = el.find(f"{{{_M_NS}}}e")
        sub_el = el.find(f"{{{_M_NS}}}sub")
        base = _omml_to_text(e_el).strip() if e_el is not None else ""
        sub = _omml_to_text(sub_el).strip() if sub_el is not None else ""
        return f"{base}_{sub}" if sub else base
    if tag == "sSubSup":
        e_el = el.find(f"{{{_M_NS}}}e")
        sub_el = el.find(f"{{{_M_NS}}}sub")
        sup_el = el.find(f"{{{_M_NS}}}sup")
        base = _omml_to_text(e_el).strip() if e_el is not None else ""
        sub = _omml_to_text(sub_el).strip() if sub_el is not None else ""
        sup = _omml_to_text(sup_el).strip() if sup_el is not None else ""
        return f"{base}_{sub}^{sup}"
    if tag == "rad":
        deg_el = el.find(f"{{{_M_NS}}}deg")
        e_el = el.find(f"{{{_M_NS}}}e")
        deg = _omml_to_text(deg_el).strip() if deg_el is not None else ""
        body = _omml_to_text(e_el).strip() if e_el is not None else ""
        return f"{deg}√({body})" if deg else f"√({body})"
    if tag == "d":  # delimiter (parentheses/brackets)
        e_el = el.find(f"{{{_M_NS}}}e")
        body = "".join(_omml_to_text(ch) for ch in el if _local_tag(ch.tag) == "e") if e_el is not None else ""
        return f"({body})"
    # Ignore properties containers
    if tag.endswith("Pr"):
        return ""
    return "".join(_omml_to_text(ch) for ch in el)


def extract_docx_content(raw_bytes: bytes, media_dir: Path) -> ExtractedDocument:
    images: dict[str, str] = {}
    target_to_ref: dict[tuple[str, tuple[float, ...]], str] = {}
    lines: list[_StyledLine] = []
    warnings: list[str] = []

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        # The upload limit only counts compressed bytes.
        if sum(info.file_size for info in zf.infolist()) > MAX_DOCX_UNPACKED_BYTES:
            raise ValueError("File .docx quá lớn sau khi giải nén (tối đa 100 MB).")
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            raise ValueError("File .docx không hợp lệ (thiếu word/document.xml).")

        rels_map: dict[str, str] = {}
        rels_path = "word/_rels/document.xml.rels"
        if rels_path in names:
            rels_root = ET.fromstring(zf.read(rels_path))
            for rel in rels_root.findall(f"{{{_REL_NS}}}Relationship"):
                rid = rel.attrib.get("Id")
                target = rel.attrib.get("Target")
                if rid and target:
                    rels_map[rid] = target

        numbering = _DocxNumbering(zf.read("word/numbering.xml") if "word/numbering.xml" in names else None)

        def resolve_image_ref(rid: str, crop: tuple[float, ...] = ()) -> str | None:
            """Text standing for a picture: its [IMAGE:...] mark, or a box character for an empty square."""
            target = rels_map.get(rid)
            if not target:
                return None
            zip_path = target.lstrip("/")
            if not zip_path.startswith("word/"):
                zip_path = f"word/{zip_path}"
            key = (zip_path, crop)
            if key in target_to_ref:
                return target_to_ref[key]
            if zip_path not in names:
                return None
            data = zf.read(zip_path)
            if _is_blank_box(data):
                target_to_ref[key] = " ☐ "
                return target_to_ref[key]
            suffix = Path(zip_path).suffix
            if crop:
                data, suffix = _crop_picture(data, crop, suffix)
            saved = _save_media_bytes(media_dir, data, suffix)
            if not saved:
                return None
            _fname, url = saved
            ref = f"img_{len(images) + 1}"
            images[ref] = url
            target_to_ref[key] = f" [IMAGE:{ref}] "
            return target_to_ref[key]

        def parse_paragraph(p_el: ET.Element) -> list[_StyledLine]:
            segments: list[tuple[str, _Style]] = []
            text_boxes: list[ET.Element] = []

            def add_pictures(el: ET.Element) -> None:
                found: list[tuple[str | None, tuple[float, ...]]] = []
                for fill in (e for e in el.iter() if _local_tag(e.tag) == "blipFill"):
                    blip, rect = fill.find(f"{{{_A_NS}}}blip"), fill.find(f"{{{_A_NS}}}srcRect")
                    # Hidden edges of a picture cropped in Word: left, top, right, bottom.
                    crop = tuple(int(rect.attrib.get(k, "0")) / 100000 for k in "ltrb") if rect is not None else ()
                    if blip is not None:
                        found.append((blip.attrib.get(f"{{{_R_NS}}}embed"), crop if any(crop) else ()))
                for pic in el.iter(f"{{{_V_NS}}}imagedata"):
                    found.append((pic.attrib.get(f"{{{_R_NS}}}id"), ()))
                for rid, crop in found:
                    mark = resolve_image_ref(rid, crop) if rid else None
                    if mark:
                        segments.append((mark, _PLAIN))
                for box in el.iter(f"{{{_W_NS}}}txbxContent"):
                    text_boxes.extend(box.findall(f"{{{_W_NS}}}p"))

            def walk_node(node: ET.Element) -> None:
                t = _local_tag(node.tag)
                if t in ("oMathPara", "oMath"):
                    math_txt = _omml_to_text(node).strip()
                    if math_txt:
                        segments.append((math_txt, _PLAIN))
                    return
                if t == "r":
                    style = _run_style(node)
                    for child in node:
                        ct = _local_tag(child.tag)
                        if ct == "t":
                            if child.text:
                                segments.append((_clean_chars(child.text), style))
                        elif ct == "tab":
                            segments.append(("  ", _PLAIN))
                        elif ct in ("br", "cr"):
                            segments.append(("\n", _PLAIN))
                        elif ct == "sym":
                            code = child.attrib.get(f"{{{_W_NS}}}char", "")
                            char = chr(int(code, 16)).translate(_BOX_CHARS) if re.fullmatch(r"[0-9A-Fa-f]{4}", code) else ""
                            if char == "☐":
                                segments.append((char, _PLAIN))
                        elif ct in ("drawing", "pict", "object"):
                            add_pictures(child)
                        elif ct == "AlternateContent":
                            # Choice and Fallback hold the same drawing twice.
                            choice = next((c for c in child if _local_tag(c.tag) == "Choice"), None)
                            if choice is not None:
                                add_pictures(choice)
                    return
                if t in ("pPr", "rPr", "bookmarkStart", "bookmarkEnd"):
                    return
                for ch in node:
                    walk_node(ch)

            walk_node(p_el)

            out: list[_StyledLine] = []
            cur_segs: list[tuple[str, _Style]] = []

            def flush_line() -> None:
                # A floating picture is stored before the text it is drawn next to.
                lead = 0
                while lead < len(cur_segs) and (_IMG_TOKEN_RE.search(cur_segs[lead][0]) or not cur_segs[lead][0].strip()):
                    lead += 1
                if lead and _QUESTION_START_RE.match("".join(s for s, _ in cur_segs[lead:])):
                    cur_segs[:] = cur_segs[lead:] + cur_segs[:lead]
                full = "".join(s for s, _ in cur_segs)
                styles = [style for s, style in cur_segs for _c in s]
                for m in reversed(list(_MISSING_BOX_RE.finditer(full))):
                    full = f"{full[: m.end()]}☐ {full[m.end() :]}"
                    styles[m.end() : m.end()] = [_PLAIN, _PLAIN]
                cleaned = re.sub(r"[ \t]+", " ", full).strip()
                if cleaned:
                    out.append(_StyledLine(cleaned, [s for c, s in zip(full, styles, strict=True) if not c.isspace()]))
                cur_segs.clear()

            label = numbering.next_label(p_el)
            if label and not _QUESTION_START_RE.match("".join(s for s, _ in segments)):
                if any(s.strip() for s, _ in segments):
                    segments.insert(0, (f"{label} ", _PLAIN))
            for txt, style in segments:
                if "\n" in txt:
                    parts = txt.split("\n")
                    for idx, part in enumerate(parts):
                        if part:
                            cur_segs.append((part, style))
                        if idx < len(parts) - 1:
                            flush_line()
                else:
                    cur_segs.append((txt, style))
            flush_line()
            for box_p in text_boxes:
                out.extend(parse_paragraph(box_p))
            return out

        def walk_body_element(el: ET.Element) -> None:
            t = _local_tag(el.tag)
            if t == "p":
                lines.extend(parse_paragraph(el))
            elif t == "tbl":
                for tr in el.findall(f"{{{_W_NS}}}tr"):
                    cells = tr.findall(f"{{{_W_NS}}}tc")
                    cell_texts: list[str] = []
                    multi_line_cell = False
                    cell_lines_all: list[_StyledLine] = []
                    for tc in cells:
                        tc_lines: list[_StyledLine] = []
                        for child in tc:
                            ct = _local_tag(child.tag)
                            if ct == "p":
                                tc_lines.extend(parse_paragraph(child))
                            elif ct == "tbl":
                                walk_body_element(child)
                        if len(tc_lines) > 1:
                            multi_line_cell = True
                        cell_lines_all.extend(tc_lines)
                        joined = " ".join(lm.text for lm in tc_lines).strip()
                        if joined:
                            cell_texts.append(joined)
                    if multi_line_cell:
                        lines.extend(cell_lines_all)
                    elif cell_texts:
                        # Join short row cells cleanly so options laid out in a table remain parseable
                        merged = "    ".join(cell_texts)
                        lines.append(_StyledLine(merged, [s for lm in cell_lines_all for s in lm.styles]))
            elif t == "sdt":
                sdt_content = el.find(f"{{{_W_NS}}}sdtContent")
                if sdt_content is not None:
                    for ch in sdt_content:
                        walk_body_element(ch)

        doc_root = ET.fromstring(zf.read("word/document.xml"))
        body = doc_root.find(f"{{{_W_NS}}}body")
        if body is not None:
            for ch in body:
                walk_body_element(ch)

    full_text = "\n".join(lm.text for lm in lines)
    if not full_text.strip():
        warnings.append("Không đọc được nội dung chữ trong file .docx (có thể file chỉ chứa ảnh).")
    return ExtractedDocument(
        source_type="docx",
        text=full_text,
        lines=_mark_docx_answers(lines),
        images=images,
        warnings=warnings,
        media_dir=media_dir,
    )


def _parse_page_range(page_range: str | None, total_pages: int, max_default_pages: int = 10) -> tuple[list[int], list[str]]:
    warnings: list[str] = []
    if total_pages <= 0:
        return [], warnings
    if not page_range or not page_range.strip():
        end = min(total_pages, max_default_pages)
        if total_pages > max_default_pages:
            warnings.append(
                f"PDF có {total_pages} trang — mặc định đọc {end} trang đầu. Bạn có thể nhập khoảng trang (ví dụ 11-20) để đọc thêm."
            )
        return list(range(1, end + 1)), warnings

    pages: list[int] = []
    seen: set[int] = set()
    for part in page_range.replace(";", ",").split(","):
        p = part.strip()
        if not p:
            continue
        m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", p)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                a, b = b, a
            for n in range(max(1, a), min(total_pages, b) + 1):
                if n not in seen:
                    seen.add(n)
                    pages.append(n)
        elif p.isdigit():
            n = int(p)
            if 1 <= n <= total_pages and n not in seen:
                seen.add(n)
                pages.append(n)
    if not pages:
        end = min(total_pages, max_default_pages)
        warnings.append(f"Khoảng trang '{page_range}' không hợp lệ, đã tự đọc trang 1–{end}.")
        return list(range(1, end + 1)), warnings
    if len(pages) > 25:
        pages = pages[:25]
        warnings.append("Giới hạn tối đa 25 trang mỗi lần phân tích để tránh quá tải.")
    return pages, warnings


def _save_pdf_image(
    media_dir: Path,
    img_file: Any,
    seen_hashes: set[str],
    min_side: int = 40,
    min_area: int = 2000,
) -> tuple[str, str] | None:
    """Validate, filter tiny/solid/duplicate PDF images, and normalize format for TV & browsers."""
    from PIL import Image

    raw_data = getattr(img_file, "data", b"") or b""
    pil_img = getattr(img_file, "image", None)
    if pil_img is None:
        if not raw_data:
            return None
        try:
            pil_img = Image.open(io.BytesIO(raw_data))
        except Exception:
            ext = Path(getattr(img_file, "name", "") or "img.png").suffix or ".png"
            return _save_media_bytes(media_dir, raw_data, ext)

    w, h = pil_img.size
    if w < min_side or h < min_side or (w * h) < min_area:
        return None

    # Skip solid-color decorative masks / blank rectangles
    try:
        extrema = pil_img.convert("RGB").getextrema()
        if all((hi - lo) < 6 for lo, hi in extrema):
            return None
    except Exception:
        pass

    # Deduplicate repeated headers/logos across pages
    if raw_data:
        digest = hashlib.sha256(raw_data).hexdigest()
    else:
        digest = hashlib.sha256(pil_img.convert("RGB").resize((16, 16)).tobytes()).hexdigest()
    if digest in seen_hashes:
        return None
    seen_hashes.add(digest)

    img_out = pil_img.copy()
    if max(w, h) > 1280:
        img_out.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        w, h = img_out.size

    out_buf = io.BytesIO()
    if img_out.mode in ("RGBA", "LA", "PA"):
        img_out = img_out.convert("RGBA")
        img_out.save(out_buf, format="PNG", optimize=True)
        ext = ".png"
    else:
        img_out = img_out.convert("RGB")
        if max(w, h) <= 450:
            img_out.save(out_buf, format="PNG", optimize=True)
            ext = ".png"
        else:
            img_out.save(out_buf, format="JPEG", quality=86, optimize=True)
            ext = ".jpg"

    return _save_media_bytes(media_dir, out_buf.getvalue(), ext)


def _bold_option_letters(text: str, bold: list[bool]) -> set[str]:
    """Letters of the options printed in bold on this line. `bold` has one flag per non-space character."""
    letters: set[str] = set()
    for letter, _start, body, end in _option_spans(text):
        # Look at the option itself: some exams print every "A." in bold.
        flags = bold[len(re.sub(r"\s", "", text[:body])) : len(re.sub(r"\s", "", text[:end]))]
        if flags and sum(flags) >= 0.6 * len(flags):
            letters.add(letter)
    return letters


def _read_pdf_lines(page: Any) -> list[tuple[LineMeta, tuple[float, float] | None]]:
    """Text lines of a page with their bold options and the (x, y) where each line starts."""
    chars: list[tuple[str, bool, float, float]] = []

    def visit(text: str, cm: Any, tm: Any, font: Any, _size: Any) -> None:
        is_bold = bool(_BOLD_FONT_RE.search(str((font or {}).get("/BaseFont", ""))))
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        chars.extend((c, is_bold, x, y) for c in text if not c.isspace())

    page_text = page.extract_text(visitor_text=visit) or ""
    # Both hold the same characters in the same order. If a file ever breaks that, use the text alone.
    aligned = [c for c in page_text if not c.isspace()] == [c[0] for c in chars]
    lines: list[tuple[LineMeta, tuple[float, float] | None]] = []
    pos = 0
    for raw_line in page_text.splitlines():
        clean = re.sub(r"\s+", " ", raw_line).strip()
        if not clean:
            continue
        count = sum(not c.isspace() for c in raw_line)
        run = chars[pos : pos + count] if aligned else []
        pos += count
        marked = _bold_option_letters(clean, [c[1] for c in run])
        text = _MISSING_BOX_RE.sub(lambda m: f"{m.group().rstrip()} ☐ ", _clean_chars(clean))
        meta = LineMeta(text=text, highlighted_letters=marked)
        lines.append((meta, (run[0][2], run[0][3]) if run else None))
    return lines


_Matrix = tuple[float, float, float, float, float, float]


def _matmul(m: _Matrix, n: _Matrix) -> _Matrix:
    return (
        m[0] * n[0] + m[1] * n[2],
        m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2],
        m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4],
        m[4] * n[1] + m[5] * n[3] + n[5],
    )


def _find_pdf_images(page: Any) -> list[tuple[Any, tuple[float, float, float, float]]]:
    """(key into page.images, (x0, y0, x1, y1)) of every picture drawn on the page, in drawing order."""
    from pypdf.generic import ContentStream

    found: list[tuple[Any, tuple[float, float, float, float]]] = []

    def walk(stream: Any, resources: Any, base: _Matrix, path: list[str]) -> None:
        xobjects = (resources.get_object() if resources is not None else {}).get("/XObject")
        xobjects = xobjects.get_object() if xobjects is not None else {}
        ctm, stack = base, []
        for operands, operator in ContentStream(stream, page.pdf).operations:
            if operator == b"q":
                stack.append(ctm)
            elif operator == b"Q":
                ctm = stack.pop() if stack else base
            elif operator == b"cm":
                ctm = _matmul(tuple(float(v) for v in operands), ctm)  # type: ignore[arg-type]
            elif operator == b"Do" and operands and operands[0] in xobjects:
                name = str(operands[0])
                xobj = xobjects[name].get_object()
                if xobj.get("/Subtype") == "/Image":
                    xs = [ctm[4], ctm[4] + ctm[0], ctm[4] + ctm[2], ctm[4] + ctm[0] + ctm[2]]
                    ys = [ctm[5], ctm[5] + ctm[1], ctm[5] + ctm[3], ctm[5] + ctm[1] + ctm[3]]
                    key = [*path, name] if path else name
                    found.append((key, (min(xs), min(ys), max(xs), max(ys))))
                elif xobj.get("/Subtype") == "/Form" and len(path) < 4:
                    matrix = tuple(float(v) for v in xobj.get("/Matrix", (1, 0, 0, 1, 0, 0)))
                    walk(xobj, xobj.get("/Resources", resources), _matmul(matrix, ctm), [*path, name])  # type: ignore[arg-type]

    contents = page.get_contents()
    if contents is not None:
        walk(contents, page.get("/Resources"), (1, 0, 0, 1, 0, 0), [])
    return found


def _reading_order(box: tuple[float, float, float, float] | None, row_bottoms: list[float]) -> tuple[int, float]:
    """Sort key: row by row, left to right. Pictures without a position come last."""
    if box is None:
        return len(row_bottoms) + 1, 0.0
    return sum(bottom > (box[1] + box[3]) / 2 for bottom in row_bottoms), box[0]


def _image_rows(boxes: list[tuple[float, float, float, float]]) -> list[float]:
    """Bottom edge of each row of pictures, from the top of the page down."""
    bottoms: list[float] = []
    for box in sorted(boxes, key=lambda b: -(b[1] + b[3])):
        middle = (box[1] + box[3]) / 2
        if not bottoms or middle < bottoms[-1]:
            bottoms.append(box[1])
    return bottoms


def extract_pdf_content(
    raw_bytes: bytes,
    media_dir: Path,
    page_range: str | None = None,
    max_default_pages: int = 10,
) -> ExtractedDocument:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw_bytes))
    total_pages = len(reader.pages)
    pages_to_read, warnings = _parse_page_range(page_range, total_pages, max_default_pages)
    max_imgs_per_page = 24
    max_imgs_total = 200

    page_lines: dict[int, list[tuple[LineMeta, tuple[float, float] | None]]] = {}
    # (page, picture hash, url, box in page coordinates or None when it could not be located)
    drawn: list[tuple[int, str, str, tuple[float, float, float, float] | None]] = []
    saved_urls: dict[str, str | None] = {}
    text_chars = 0
    missing_pillow = False

    for page_num in pages_to_read:
        page = reader.pages[page_num - 1]
        page_lines[page_num] = []
        try:
            page_lines[page_num] = _read_pdf_lines(page)
            for edge in (0, -1):  # the printed page number
                if page_lines[page_num] and page_lines[page_num][edge][0].text == str(page_num):
                    page_lines[page_num].pop(edge)
        except Exception as exc:
            warnings.append(f"Trang {page_num}: lỗi trích văn bản ({exc}).")
        text_chars += sum(len(lm.text) for lm, _pos in page_lines[page_num])

        try:
            # Positions on a rotated page do not follow the reading order.
            located = _find_pdf_images(page) if not page.rotation else [(k, None) for k in page.images.keys()]
        except Exception as exc:
            logger.warning("PDF page %d: could not locate pictures: %s", page_num, exc)
            try:
                located = [(k, None) for k in page.images.keys()]
            except Exception:
                located = []

        added_on_page = 0
        for key, box in located:
            if missing_pillow or added_on_page >= max_imgs_per_page or len(drawn) >= max_imgs_total:
                break
            try:
                img_file = page.images[key]
                digest = hashlib.sha256(img_file.data).hexdigest()
                if digest not in saved_urls:
                    saved = _save_pdf_image(media_dir, img_file, set())
                    saved_urls[digest] = saved[1] if saved else None
            except ImportError:
                missing_pillow = True
                warnings.append("Máy chủ thiếu thư viện Pillow nên chưa trích được ảnh trong PDF.")
                break
            except Exception as exc:
                logger.warning("PDF page %d: skipped a picture: %s", page_num, exc)
                continue
            url = saved_urls[digest]
            if url:
                drawn.append((page_num, digest, url, box))
                added_on_page += 1

    # The same picture at the same place on several pages is a logo or a header, not part of a question.
    def spot(item: tuple[int, str, str, tuple[float, float, float, float] | None]) -> tuple:
        return item[1], tuple(round(v / 5) for v in item[3]) if item[3] else None

    pages_by_spot: dict[tuple, set[int]] = {}
    for item in drawn:
        pages_by_spot.setdefault(spot(item), set()).add(item[0])
    drawn = [item for item in drawn if item[3] is None or len(pages_by_spot[spot(item)]) < 2]

    images: dict[str, str] = {}
    image_boxes: dict[str, tuple[int, float, float, float, float]] = {}
    lines: list[LineMeta] = []
    unplaced = 0
    for page_num in pages_to_read:
        lines.append(LineMeta(text=f"--- Trang {page_num} ---"))
        left, bottom, right, top = (float(v) for v in reader.pages[page_num - 1].mediabox)
        width, height = max(right - left, 1.0), max(top - bottom, 1.0)
        entries = page_lines[page_num]
        after_line: dict[int, list[str]] = {}
        on_page = [d for d in drawn if d[0] == page_num]
        rows = _image_rows([d[3] for d in on_page if d[3]])
        for _page, _digest, url, box in sorted(on_page, key=lambda d: _reading_order(d[3], rows)):
            ref = f"img_{len(images) + 1}"
            images[ref] = url
            if box is None or (entries and not any(pos for _lm, pos in entries)):
                unplaced += 1
                continue
            x0, y0, x1, y1 = box
            image_boxes[ref] = (
                page_num, (x0 - left) / width, (top - y1) / height, (x1 - left) / width, (top - y0) / height
            )  # fmt: skip
            # Goes after the last line printed above its middle. Lines starting to the right of the
            # picture are skipped: they belong to another column.
            middle = (y0 + y1) / 2
            above = [i for i, (_lm, pos) in enumerate(entries) if pos and pos[1] > middle and pos[0] <= x1]
            after_line.setdefault(above[-1] if above else -1, []).append(ref)
        for i in range(-1, len(entries)):
            if i >= 0:
                lines.append(entries[i][0])
            lines.extend(LineMeta(text=f"[IMAGE:{ref}]") for ref in after_line.get(i, []))

    if unplaced:
        warnings.append(f"Có {unplaced} ảnh không xác định được vị trí nên chưa gắn vào câu nào, hãy chọn ảnh khi duyệt.")
    avg_chars = text_chars / max(1, len(pages_to_read))
    needs_multimodal = avg_chars < 80 or (len(images) >= len(pages_to_read) and avg_chars < 220)
    if needs_multimodal:
        warnings.append("PDF có nhiều hình minh họa hoặc dạng ảnh scan — khuyên dùng chế độ AI Multimodal.")

    return ExtractedDocument(
        source_type="pdf",
        text="\n".join(lm.text for lm in lines),
        lines=lines,
        images=images,
        page_count=total_pages,
        pages_processed=pages_to_read,
        needs_multimodal=needs_multimodal,
        warnings=warnings,
        raw_media_bytes=raw_bytes,
        raw_media_mime="application/pdf",
        media_dir=media_dir,
        image_boxes=image_boxes,
    )


def _question_image_url(extracted: ExtractedDocument, refs: list[str]) -> str | None:
    """One picture for a question. Several pictures of a page are joined, laid out as they were printed."""
    refs = [r for r in dict.fromkeys(refs) if r in extracted.images]
    if not refs:
        return None
    first_box = extracted.image_boxes.get(refs[0])
    if first_box is None:  # Word files do not say where a picture ends up on the page
        return _tiled_image_url(extracted, [(r, "") for r in refs])
    if extracted.media_dir is None:
        return extracted.images[refs[0]]
    group = [r for r in refs if extracted.image_boxes.get(r, (None,))[0] == first_box[0]][:12]
    if len(group) == 1:
        return extracted.images[group[0]]
    joined_ref = "+".join(group)
    if joined_ref not in extracted.images:
        try:
            joined = _join_images(extracted, group)
        except Exception as exc:
            logger.warning("Could not join pictures %s: %s", joined_ref, exc)
            joined = None
        if joined is None:
            return extracted.images[group[0]]
        extracted.images[joined_ref] = joined
    return extracted.images[joined_ref]


def _tiled_image_url(extracted: ExtractedDocument, cells: list[tuple[str, str]]) -> str | None:
    """Pictures side by side in one picture, each with a label under it (empty for none)."""
    cells = [c for c in cells if c[0] in extracted.images][:12]
    if not cells:
        return None
    first_url = extracted.images[cells[0][0]]
    if extracted.media_dir is None or (len(cells) == 1 and not cells[0][1]):
        return first_url
    joined_ref = "+".join(f"{label}:{ref}" if label else ref for ref, label in cells)
    if joined_ref not in extracted.images:
        try:
            data = _tile_images(extracted, cells)
            saved = _save_media_bytes(extracted.media_dir, data, ".jpg")
        except Exception as exc:
            logger.warning("Could not join pictures %s: %s", joined_ref, exc)
            saved = None
        if not saved:
            return first_url
        extracted.images[joined_ref] = saved[1]
    return extracted.images[joined_ref]


def _tile_images(extracted: ExtractedDocument, cells: list[tuple[str, str]], cell_size: tuple[int, int] = (420, 320)) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    assert extracted.media_dir is not None
    pictures = []
    for ref, _label in cells:
        with Image.open(extracted.media_dir / extracted.images[ref].rsplit("/", 1)[-1]) as src:
            img = src.convert("RGBA")
        scale = min(cell_size[0] / img.width, cell_size[1] / img.height, 3.0)
        pictures.append(img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale)))))
    columns = min(4, len(cells)) if len(cells) != 6 else 3
    rows = [list(zip(cells, pictures, strict=True))[i : i + columns] for i in range(0, len(cells), columns)]
    gap, label_h = 24, 48 if any(label for _ref, label in cells) else 0
    width = max(sum(img.width + gap for _c, img in row) for row in rows) + gap
    height = sum(max(img.height for _c, img in row) + label_h + gap for row in rows) + gap
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=34)
    y = gap
    for row in rows:
        row_h = max(img.height for _c, img in row)
        x = gap
        for (_ref, label), img in row:
            canvas.paste(img, (x, y + row_h - img.height), img)
            if label:
                draw.text((x + img.width / 2, y + row_h + 6), label, fill="black", font=font, anchor="ma")
            x += img.width + gap
        y += row_h + label_h + gap
    canvas.thumbnail((2000, 2000))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()


def _join_images(extracted: ExtractedDocument, refs: list[str]) -> str | None:
    from PIL import Image

    assert extracted.media_dir is not None
    boxes = [extracted.image_boxes[r][1:] for r in refs]
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
    # Boxes are fractions of the page; an A4 page is about 1.414 times as high as it is wide.
    page_w = min(1800.0, 1280 / max(right - left, 0.01))
    page_h = page_w * 1.414
    canvas = Image.new(
        "RGB", (max(1, round((right - left) * page_w)), max(1, round((bottom - top) * page_h))), "white"
    )
    for ref, box in zip(refs, boxes, strict=True):
        with Image.open(extracted.media_dir / extracted.images[ref].rsplit("/", 1)[-1]) as src:
            size = (max(1, round((box[2] - box[0]) * page_w)), max(1, round((box[3] - box[1]) * page_h)))
            img = src.convert("RGBA").resize(size)
        canvas.paste(img, (round((box[0] - left) * page_w), round((box[1] - top) * page_h)), img)
    canvas.thumbnail((1280, 1280))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=88, optimize=True)
    saved = _save_media_bytes(extracted.media_dir, buf.getvalue(), ".jpg")
    return saved[1] if saved else None


def extract_image_content(raw_bytes: bytes, filename: str, media_dir: Path) -> ExtractedDocument:
    ext = Path(filename or "upload.jpg").suffix.lower() or ".jpg"
    if ext == ".jpeg":
        ext = ".jpg"
    saved = _save_media_bytes(media_dir, raw_bytes, ext)
    images: dict[str, str] = {}
    text = ""
    if saved:
        _fname, url = saved
        images["img_1"] = url
        text = "[IMAGE:img_1]"
    mime = _MIME_BY_EXT.get(ext, "image/jpeg")
    return ExtractedDocument(
        source_type="image",
        text=text,
        lines=[LineMeta(text=text)] if text else [],
        images=images,
        needs_multimodal=True,
        warnings=["Ảnh chụp đề thi cần dùng chế độ AI Vision để đọc chữ và tạo câu hỏi."],
        raw_media_bytes=raw_bytes,
        raw_media_mime=mime,
    )


def extract_document(
    *,
    filename: str,
    raw_bytes: bytes | None,
    pasted_text: str | None,
    media_dir: Path,
    page_range: str | None = None,
) -> ExtractedDocument:
    ext = Path(filename or "").suffix.lower()
    if raw_bytes is not None and len(raw_bytes) > 0:
        if ext == ".docx":
            return extract_docx_content(raw_bytes, media_dir)
        if ext == ".pdf":
            return extract_pdf_content(raw_bytes, media_dir, page_range=page_range)
        if ext in _ALLOWED_IMG_EXTS:
            return extract_image_content(raw_bytes, filename, media_dir)
        if ext in (".csv", ".json"):
            content = raw_bytes.decode("utf-8-sig")
            return ExtractedDocument(
                source_type="json" if ext == ".json" else "csv",
                text=content,
            )
        # Fallback UTF-8 text
        text = _clean_chars(raw_bytes.decode("utf-8-sig", errors="replace"))
        return ExtractedDocument(
            source_type="text",
            text=text,
            lines=[LineMeta(text=ln.strip()) for ln in text.splitlines() if ln.strip()],
        )

    raw_text = _clean_chars(pasted_text or "").lstrip("\ufeff").strip()
    if not raw_text:
        raise ValueError("Vui lòng chọn tệp đề thi hoặc dán nội dung văn bản.")
    if raw_text.startswith("[") or raw_text.startswith("{"):
        return ExtractedDocument(source_type="json", text=raw_text)
    if "\n" in raw_text and raw_text.splitlines()[0].count(",") >= 5:
        return ExtractedDocument(source_type="csv", text=raw_text)
    return ExtractedDocument(
        source_type="text",
        text=raw_text,
        lines=[LineMeta(text=ln.strip()) for ln in raw_text.splitlines() if ln.strip()],
    )


def _clean_text_and_image_refs(text: str) -> tuple[str, list[str]]:
    refs = _IMG_TOKEN_RE.findall(text)
    cleaned = _IMG_TOKEN_RE.sub("", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, refs


def _option_spans(line: str) -> list[tuple[str, int, int, int]]:
    """(letter, start of the marker, start of the text, end) of each option in 'a. Foo   b. Bar'."""
    matches = list(_OPT_MARKER_RE.finditer(line))
    if not matches:
        return []
    letters = [m.group(1).upper() for m in matches]
    lead = line[: matches[0].start()].strip()
    spans = [
        (letters[i], m.start(), m.end(), matches[i + 1].start() if i + 1 < len(matches) else len(line))
        for i, m in enumerate(matches)
    ]
    if letters == ["B", "C", "D"] and lead:
        # "a 825 b. 582 c. 528 d. 258": the first letter lost its dot, or is missing altogether.
        m_a = re.match(r"\s*[Aa]\s+(?=\S)", line)
        return [("A", 0, m_a.end() if m_a else 0, matches[0].start()), *spans]
    # Only treat as option sequence if first marker starts at beginning of line
    # or the sequence contains consecutive letters (A/B, C/D)
    if matches[0].start() > 2 and len(matches) < 2:
        return []
    if matches[0].start() > 0 and letters[0] not in ("A", "B", "C"):
        return []
    return spans


def _split_inline_options(line: str) -> list[tuple[str, str]]:
    """Split a single line containing one or more options like 'a. Foo   b. Bar'."""
    result: list[tuple[str, str]] = []
    for letter, _start, body, end in _option_spans(line):
        # "10 cm;" ends with a separator, "phím ;" ends with the name of a key.
        result.append((letter, re.sub(r"(?<=\S)[,;]+$", "", line[body:end].strip(" \t|"))))
    return result


def parse_tools_questions(
    extracted: ExtractedDocument,
    *,
    subject_id: str,
    grade_group: str,
    max_questions: int = 60,
) -> tuple[list[dict[str, Any]], list[str]]:
    warnings = list(extracted.warnings)
    if extracted.source_type in ("csv", "json"):
        parsed = parse_questions_payload(extracted.text, fmt=extracted.source_type)
        items = [
            {
                "subject_id": subject_id or p["subject_id"],
                "grade_group": normalize_grade(grade_group or p["grade_group"]),
                "topic": p["topic"] or "Import",
                "prompt": p["prompt"],
                "options": p["options"],
                "answer_index": int(p["answer_index"]),
                "explain": p["explain"],
                "tts_text": p["tts_text"],
                "image_url": None,
                "needs_image": False,
                "needs_answer_review": False,
                "confidence": "high",
            }
            for p in parsed[:max_questions]
        ]
        return items, warnings

    if extracted.source_type == "image":
        return [], warnings

    # Group lines into question blocks
    blocks: list[list[LineMeta]] = []
    current_block: list[LineMeta] | None = None
    seen_explicit = False
    in_essay = False
    skipped_non_mcq = 0

    for lm in extracted.lines:
        txt = lm.text.strip()
        if not txt or txt.startswith("--- Trang ") or _FILL_IN_LINE_RE.match(txt):
            continue
        if _SECTION_HEADING_RE.match(txt):
            if current_block:
                blocks.append(current_block)
            current_block = None
            if not re.match(r"[-–—*=]", txt):
                in_essay = bool(_ESSAY_HEADING_RE.search(txt))
            continue
        m_q = _QUESTION_START_RE.match(txt)
        if m_q:
            seen_explicit = True
            if current_block:
                blocks.append(current_block)
            if in_essay and re.match(r"bài", txt, re.IGNORECASE):
                current_block = None
                skipped_non_mcq += 1
                continue
            body = m_q.group(2).strip()
            current_block = [LineMeta(text=body, highlighted_letters=set(lm.highlighted_letters))] if body else []
            continue
        if not seen_explicit:
            m_n = _NUMBERED_START_RE.match(txt)
            if m_n and not _OPT_MARKER_RE.match(txt):
                if current_block:
                    blocks.append(current_block)
                body = m_n.group(2).strip()
                current_block = [LineMeta(text=body, highlighted_letters=set(lm.highlighted_letters))] if body else []
                continue
        if current_block is not None:
            current_block.append(lm)

    if current_block:
        blocks.append(current_block)

    items: list[dict[str, Any]] = []
    marked_items: list[dict[str, Any]] = []
    found = 0

    for block in blocks:
        prompt_parts: list[str] = []
        # [letter, text, pictures, marked as the answer], in the order they are printed
        options: list[tuple[str, str, list[str], bool]] = []
        img_refs: list[str] = []
        explicit_answer: str | None = None
        in_options = False

        for lm in block:
            txt = lm.text.strip()
            # Pull out any image references anywhere in the block
            img_refs.extend(_IMG_TOKEN_RE.findall(txt))

            m_ans = _ANSWER_KEY_RE.search(txt)
            if m_ans and (len(txt) <= 35 or txt.lower().startswith(("đáp án", "đ/á", "answer", "key"))):
                explicit_answer = m_ans.group(1).upper()
                continue

            inline_opts = _split_inline_options(txt)
            if inline_opts and (len(inline_opts) >= 2 or in_options or inline_opts[0][0] == "A"):
                in_options = True
                for letter, val in inline_opts:
                    clean_val, opt_imgs = _clean_text_and_image_refs(val)
                    options.append((letter, clean_val, opt_imgs, letter in lm.highlighted_letters))
                continue

            if not in_options:
                clean_p, p_imgs = _clean_text_and_image_refs(txt)
                img_refs.extend(p_imgs)
                if clean_p:
                    prompt_parts.append(clean_p)
            elif options and not _IMG_TOKEN_RE.fullmatch(txt):
                clean_cont, _cont_imgs = _clean_text_and_image_refs(txt)
                letter, val, opt_imgs, marked = options[-1]
                if clean_cont and len(val) < 120:
                    options[-1] = (letter, f"{val} {clean_cont}".strip(), opt_imgs, marked)

        letters = "".join(o[0] for o in options)
        ambiguous = len(set(letters)) < len(letters)
        if len(letters) == 4 and ambiguous and sum(a == b for a, b in zip(letters, "ABCD", strict=True)) == 3:
            # One wrong letter, such as "a. b. c. c." or "A. C. C. D.": the order says which one is meant.
            options = [(right, *o[1:]) for right, o in zip("ABCD", options, strict=True)]
            ambiguous = False
        by_letter: dict[str, tuple[str, str, list[str], bool]] = {}
        for option in options:
            by_letter.setdefault(option[0], option)
        choices = [by_letter[k] for k in "ABCD" if k in by_letter]
        highlighted_answer_candidates = {o[0] for o in options if o[3]}
        option_texts = [o[1] for o in choices]
        picture_options = len(choices) == 4 and not any(option_texts) and all(o[2] for o in choices)
        if picture_options:
            option_texts = [f"Hình {o[0]}" for o in choices]

        prompt_txt = " ".join(prompt_parts).strip()
        if (
            not prompt_txt
            or _TRUE_FALSE_RE.search(prompt_txt)
            or (_NOT_CHOICE_RE.search(prompt_txt) and not any(_PAIRING_RE.search(o) for o in option_texts))
            or len(choices) != 4
            or not all(option_texts)
        ):
            skipped_non_mcq += 1
            continue

        found += 1
        if len(items) >= max_questions:
            continue
        if picture_options:
            in_prompt = [r for r in dict.fromkeys(img_refs) if not any(r in o[2] for o in choices)]
            image_url = _tiled_image_url(extracted, [(r, "") for r in in_prompt] + [(o[2][0], o[0]) for o in choices])
        else:
            image_url = _question_image_url(extracted, img_refs)

        needs_image = bool(_VISUAL_CUE_RE.search(prompt_txt)) and image_url is None

        if explicit_answer in _ANSWER_LETTERS:
            answer_index = _ANSWER_LETTERS[explicit_answer]
            needs_answer_review = False
            confidence = "high"
        elif len(highlighted_answer_candidates) == 1 and not ambiguous:
            letter = next(iter(highlighted_answer_candidates))
            answer_index = _ANSWER_LETTERS[letter]
            needs_answer_review = False
            confidence = "medium"
        else:
            answer_index = 0
            needs_answer_review = True
            confidence = "low"

        items.append(
            {
                "subject_id": subject_id,
                "grade_group": normalize_grade(grade_group),
                "topic": "Ôn thi",
                "prompt": prompt_txt,
                "options": option_texts,
                "answer_index": answer_index,
                "explain": "",
                "tts_text": None,
                "image_url": image_url,
                "needs_image": needs_image,
                "needs_answer_review": needs_answer_review,
                "confidence": confidence,
            }
        )
        if confidence == "medium":
            marked_items.append(items[-1])

    if extracted.source_type == "pdf" and marked_items and len(marked_items) * 2 < len(items):
        # Bold in only a few questions is emphasis rather than an answer key: let the parent decide.
        for item in marked_items:
            item["needs_answer_review"] = True
            item["confidence"] = "low"
    if found > len(items):
        warnings.append(
            f"Tìm thấy {found} câu trắc nghiệm nhưng chỉ lấy {len(items)} câu đầu theo giới hạn số câu. "
            "Hãy tăng số câu tối đa, hoặc nhập khoảng trang để lấy phần còn lại."
        )
    if skipped_non_mcq > 0:
        warnings.append(
            f"Đã bỏ qua {skipped_non_mcq} mục không phải trắc nghiệm 4 đáp án (tự luận, đúng/sai, điền khuyết) — có thể dùng chế độ AI để chuyển đổi."
        )
    if not items and not warnings:
        warnings.append("Chưa tách được câu hỏi trắc nghiệm 4 đáp án nào bằng công cụ offline — hãy thử chế độ AI.")
    return items, warnings


def _chunk_text(text: str, max_chars: int = 3500) -> list[str]:
    clean = text.strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    # Split preferentially on page breaks or blank lines / question boundaries
    parts = re.split(r"(?=\n--- Trang \d+ ---|\n(?:Câu|Question|Bài)\s*\d+)", clean)
    chunks: list[str] = []
    buf = ""
    for part in parts:
        if len(buf) + len(part) <= max_chars:
            buf += part
        else:
            if buf.strip():
                chunks.append(buf.strip())
            buf = part
    if buf.strip():
        chunks.append(buf.strip())
    return chunks


def _build_ai_system_prompt(subject_name: str, grade_group: str, tts_enabled: bool) -> str:
    tts_rule = (
        "Nếu câu hỏi là tiếng Anh hoặc từ vựng cần phát âm, đặt tts_text là từ/câu tiếng Anh ngắn gọn; ngược lại null."
        if tts_enabled
        else "Đặt tts_text là null."
    )
    return (
        "Bạn là giáo viên Việt Nam giúp chuyển đổi đề cương/tài liệu ôn thi thành câu hỏi trắc nghiệm 4 đáp án A/B/C/D ngắn gọn để hiển thị trên màn hình TV cho học sinh.\n"
        f"Môn học: {subject_name}. Trình độ: {grade_group}.\n"
        "Quy tắc chuyển đổi:\n"
        "- Giữ nguyên câu hỏi trắc nghiệm 4 đáp án nếu có.\n"
        "- Với câu tự luận có đáp án mẫu, điền khuyết, nối cột, hoặc Đúng/Sai: chuyển thành câu trắc nghiệm 4 đáp án sát nội dung gốc (chỉ 1 đáp án đúng rõ ràng).\n"
        "- Phân số/công thức toán viết dạng text dễ đọc (ví dụ: 3/4, 2^3, √9).\n"
        "- Nếu văn bản chứa token [IMAGE:img_N] gắn liền với câu hỏi, điền image_ref là \"img_N\" (không viết [IMAGE:img_N] vào prompt). Nếu câu hỏi nhắc tới hình ảnh/nhiệt kế/biển báo mà không có ảnh phù hợp, đặt needs_image=true.\n"
        "- Nếu một câu cần nhiều hình (ví dụ cả hàng hình), điền image_ref là mảng, ví dụ [\"img_2\", \"img_3\"].\n"
        "- Nếu có đính kèm PDF hoặc ảnh: PHẢI nhìn hình trong đó để xác định đáp án của câu phụ thuộc vào hình "
        "(Đúng/Sai theo hình, đếm, nhìn hình điền từ), và gắn image_ref của đúng hình đó. Không đoán đáp án chỉ từ phần chữ.\n"
        "- Dòng ghi [ĐÁP ÁN ĐƯỢC ĐÁNH DẤU: X] nghĩa là tài liệu gốc đã đánh dấu X là đáp án đúng; "
        "dùng đáp án đó và không chép ghi chú này vào câu hỏi. "
        "Nếu một câu có từ hai đáp án được đánh dấu, đặt needs_answer_review=true.\n"
        "- Nếu tài liệu không ghi sẵn đáp án và bạn tự suy luận hoặc không chắc, đặt needs_answer_review=true nếu không chắc chắn, ngược lại false.\n"
        f"- {tts_rule}\n"
        "CHỈ trả về mảng JSON hợp lệ (không giải thích ngoài JSON), mỗi phần tử gồm:\n"
        '{"topic": "string", "prompt": "string", "options": ["A","B","C","D"], "answer_index": 0, '
        '"explain": "giải thích ngắn 1 câu", "tts_text": null, "image_ref": "img_1, mảng [\"img_1\", \"img_2\"] hoặc null", '
        '"needs_image": false, "needs_answer_review": false}'
    )


def _normalize_ai_items(
    raw_items: list[dict[str, Any]],
    *,
    subject_id: str,
    grade_group: str,
    extracted: ExtractedDocument,
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in raw_items:
        opts = item.get("options")
        if not isinstance(opts, list) or len(opts) < 4:
            continue
        prompt = _IMG_TOKEN_RE.sub("", str(item.get("prompt") or "")).strip()
        if not prompt:
            continue
        try:
            ans_idx = int(item.get("answer_index"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            ans_idx = -1
        answer_missing = not (0 <= ans_idx <= 3)
        if answer_missing:
            ans_idx = 0
        # "img_1", "[IMAGE:img_1]", "img_1, img_2" or a list of those
        image_url = _question_image_url(extracted, re.findall(r"img_\d+", str(item.get("image_ref") or "")))
        needs_img = bool(item.get("needs_image")) or (
            bool(_VISUAL_CUE_RE.search(prompt)) and image_url is None
        )
        needs_review = bool(item.get("needs_answer_review")) or answer_missing
        normalized.append(
            {
                "subject_id": subject_id,
                "grade_group": normalize_grade(grade_group),
                "topic": str(item.get("topic") or "Ôn thi").strip()[:60],
                "prompt": prompt,
                "options": [str(o).strip() for o in opts[:4]],
                "answer_index": ans_idx,
                "explain": str(item.get("explain") or "").strip(),
                "tts_text": str(item["tts_text"]).strip() if item.get("tts_text") else None,
                "image_url": image_url,
                "needs_image": needs_img,
                "needs_answer_review": needs_review,
                "confidence": "medium" if needs_review else "high",
            }
        )
    return normalized


_AI_MAX_PDF_BYTES = 15 * 1024 * 1024


def _ai_text(lines: list[LineMeta]) -> str:
    """Document text for the AI, with the marked (bold, red...) options spelled out."""
    out: list[str] = []
    for lm in lines:
        letters = lm.highlighted_letters
        note = f" [ĐÁP ÁN ĐƯỢC ĐÁNH DẤU: {', '.join(sorted(letters))}]" if letters else ""
        out.append(lm.text + note)
    return "\n".join(out)


def _pdf_ai_parts(
    extracted: ExtractedDocument, max_pages: int = 4, max_chars: int = 6000
) -> tuple[list[tuple[str, str, bytes | None]], list[str]]:
    """Split a PDF into (page label, text, PDF of those pages when the AI has to see them)."""
    from pypdf import PdfReader, PdfWriter

    warnings: list[str] = []
    page_lines: dict[int, list[LineMeta]] = {n: [] for n in extracted.pages_processed}
    current = 0
    for lm in extracted.lines:
        marker = _PAGE_MARKER_RE.match(lm.text)
        if marker:
            current = int(marker.group(1))
        elif current in page_lines:
            page_lines[current].append(lm)

    groups: list[list[int]] = []
    size = 0
    for page_num, lines in page_lines.items():
        chars = sum(len(lm.text) for lm in lines)
        if not groups or len(groups[-1]) >= max_pages or size + chars > max_chars:
            groups.append([])
            size = 0
        groups[-1].append(page_num)
        size += chars

    pages_with_images = {box[0] for box in extracted.image_boxes.values()}
    # Joined pictures ("img_1+img_2") have no position of their own.
    unplaced = any(ref not in extracted.image_boxes for ref in extracted.images if "+" not in ref)
    reader = PdfReader(io.BytesIO(extracted.raw_media_bytes or b""))
    parts: list[tuple[str, str, bytes | None]] = []
    for group in groups:
        label = f"trang {group[0]}" if len(group) == 1 else f"trang {', '.join(map(str, group))}"
        text = "\n".join(f"--- Trang {n} ---\n{_ai_text(page_lines[n])}" for n in group)
        if not (extracted.needs_multimodal or unplaced or pages_with_images & set(group)):
            parts.append((label, text, None))
            continue
        writer = PdfWriter()
        for n in group:
            writer.add_page(reader.pages[n - 1])
        buf = io.BytesIO()
        writer.write(buf)
        pdf_bytes: bytes | None = buf.getvalue()
        if len(pdf_bytes or b"") > _AI_MAX_PDF_BYTES:
            pdf_bytes = None
            warnings.append(f"Hình ở {label} quá nặng nên AI chỉ đọc được phần chữ, hãy kiểm tra kỹ các câu có hình.")
        else:
            spots = [
                f"{ref}: trang {box[0]}, cách mép trái {box[1]:.0%}–{box[3]:.0%}, cách mép trên {box[2]:.0%}–{box[4]:.0%}"
                for ref, box in extracted.image_boxes.items()
                if box[0] in group
            ]
            if spots:
                text += "\n\nVị trí từng hình trên trang (để chọn đúng image_ref):\n" + "\n".join(spots)
        parts.append((label, text, pdf_bytes))
    return parts, warnings


_AI_IMAGES_PER_PART = 12


def _text_ai_parts(extracted: ExtractedDocument) -> tuple[list[tuple[str, str, bytes | None]], list[str]]:
    """Split a Word file or plain text into (label, text, sheet with the pictures named in that text)."""
    warnings: list[str] = []
    parts: list[tuple[str, str, bytes | None]] = []
    chunks = _chunk_text(_ai_text(extracted.lines) if extracted.lines else extracted.text, max_chars=3500)
    for i, chunk in enumerate(chunks):
        label = f"phần {i + 1}"
        refs = [r for r in dict.fromkeys(_IMG_TOKEN_RE.findall(chunk)) if r in extracted.images]
        sheet: bytes | None = None
        if refs and extracted.media_dir is not None:
            if len(refs) > _AI_IMAGES_PER_PART:
                warnings.append(f"Ở {label}, AI chỉ xem được {_AI_IMAGES_PER_PART}/{len(refs)} hình, hãy kiểm tra kỹ các câu có hình.")
            try:
                sheet = _tile_images(extracted, [(r, r) for r in refs[:_AI_IMAGES_PER_PART]], cell_size=(480, 400))
            except Exception as exc:
                logger.warning("Could not prepare the pictures of part %d for the AI: %s", i + 1, exc)
                warnings.append(f"AI không xem được hình ở {label}, hãy kiểm tra kỹ các câu có hình.")
        parts.append((label, chunk, sheet))
    return parts, warnings


async def analyze_with_ai(
    extracted: ExtractedDocument,
    *,
    connections: list[dict[str, Any]] | None = None,
    thinking_level_override: str | None = None,
    provider: str = "gemini",
    api_key: str = "",
    model: str = "gemini-2.5-flash",
    subject_id: str,
    subject_name: str,
    grade_group: str,
    tts_enabled: bool = False,
    max_questions: int = 25,
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    active_conns = connections if connections is not None else (
        [{"id": "direct", "name": provider, "provider": provider, "api_key": api_key, "model": model, "thinking_level": ""}]
        if api_key
        else []
    )
    if not active_conns:
        raise ValueError(
            "Chưa có kết nối AI nào đang bật trong mục Hệ thống (bạn có thể chuyển sang chế độ Công cụ Offline)."
        )

    limit = min(max(int(max_questions or 25), 1), 60)
    warnings = list(extracted.warnings)
    sys_prompt = _build_ai_system_prompt(subject_name, grade_group, tts_enabled)
    results: list[dict[str, Any]] = []

    total_in = 0
    total_out = 0
    total_usd: float | None = 0.0
    total_vnd: int | None = 0
    used_meta: dict[str, Any] = {}
    fallback_notes: list[str] = []

    def accumulate(res_obj: Any, used_conn: dict[str, Any], skipped: list[str]) -> None:
        nonlocal total_in, total_out, total_usd, total_vnd, used_meta
        total_in += res_obj.input_tokens
        total_out += res_obj.output_tokens
        if res_obj.cost_usd is None:
            total_usd = None
            total_vnd = None
        elif total_usd is not None and total_vnd is not None:
            total_usd = round(total_usd + res_obj.cost_usd, 6)
            total_vnd += int(res_obj.cost_vnd or 0)
        used_meta = used_conn
        fallback_notes.extend(skipped)

    def build_usage() -> dict[str, Any]:
        return {
            **used_meta,
            "input_tokens": total_in,
            "output_tokens": total_out,
            "cost_usd": total_usd,
            "cost_vnd": total_vnd,
            "fallback_notes": fallback_notes,
        }

    # Case 1: Image upload (Vision — supported by Gemini, OpenAI & Claude)
    if extracted.source_type == "image" and extracted.raw_media_bytes:
        user_instr = (
            f"Hãy đọc ảnh đề thi này và tạo tối đa {limit} câu hỏi trắc nghiệm 4 đáp án sát nội dung ảnh. "
            f"Ảnh gốc được lưu với image_ref='img_1'; chỉ gắn image_ref='img_1' nếu câu hỏi cần nhìn hình ảnh gốc."
        )
        res, used_conn, skipped = await call_with_fallback(
            connections=active_conns,
            system_prompt=sys_prompt,
            user_prompt=user_instr,
            thinking_level_override=thinking_level_override,
            media_bytes=extracted.raw_media_bytes,
            media_mime=extracted.raw_media_mime or "image/jpeg",
            temperature=0.3,
            timeout=90.0,
        )
        accumulate(res, used_conn, skipped)
        raw = _extract_json_array(res.text)
        results.extend(
            _normalize_ai_items(raw, subject_id=subject_id, grade_group=grade_group, extracted=extracted)
        )
        return results[:limit], warnings, build_usage()

    # Case 2: PDF with pictures or scanned pages: the AI gets the pages themselves plus their text
    # Case 3: plain text (DOCX, text-only PDF, pasted text)
    parts: list[tuple[str, str, bytes | None]]
    if (
        extracted.source_type == "pdf"
        and extracted.raw_media_bytes
        and (extracted.needs_multimodal or extracted.images)
    ):
        media_mime = "application/pdf"
        parts, part_warnings = await asyncio.to_thread(_pdf_ai_parts, extracted)
    else:
        media_mime = "image/jpeg"
        parts, part_warnings = await asyncio.to_thread(_text_ai_parts, extracted)
    warnings.extend(part_warnings)
    if not parts:
        return [], warnings, build_usage()

    unreadable: Exception | None = None
    for idx, (label, chunk, media) in enumerate(parts):
        remaining = limit - len(results)
        if remaining <= 0:
            warnings.append(
                f"Đã đủ {limit} câu theo giới hạn nên chưa đọc từ {label} trở đi. "
                "Hãy tăng số câu tối đa, hoặc import tiếp phần còn lại."
            )
            break
        if not media:
            media_note = ""
        elif media_mime == "application/pdf":
            media_note = f"Tệp PDF đính kèm chỉ gồm {label} của tài liệu gốc, hãy nhìn cả hình trong đó. "
        else:
            media_note = (
                "Ảnh đính kèm gom các hình của phần này, dưới mỗi hình ghi tên img_N ứng với chỗ [IMAGE:img_N] trong văn bản. "
            )
        user_msg = (
            f"Phần {idx + 1}/{len(parts)} của tài liệu ôn thi ({label}). {media_note}"
            f"Hãy trích xuất hoặc chuyển đổi thành tối đa {remaining} câu hỏi trắc nghiệm 4 đáp án:\n\n{chunk}"
        )
        try:
            res, used_conn, skipped = await call_with_fallback(
                connections=active_conns,
                system_prompt=sys_prompt,
                user_prompt=user_msg,
                thinking_level_override=thinking_level_override,
                media_bytes=media,
                media_mime=media_mime if media else None,
                temperature=0.3,
                timeout=120.0 if media else 90.0,
            )
        except Exception as exc:
            # Every connection was already tried, so the next parts would only fail as slowly.
            if not results:
                raise
            logger.warning("AI import stopped at part %d/%d: %s", idx + 1, len(parts), exc)
            warnings.append(
                f"AI dừng ở phần {idx + 1}/{len(parts)} của tài liệu ({exc}). "
                f"Chỉ có {len(results)} câu của các phần trước, hãy import lại phần còn thiếu."
            )
            break
        accumulate(res, used_conn, skipped)
        try:
            raw = _extract_json_array(res.text)
            # In a thread: joining pictures takes a moment.
            results.extend(
                await asyncio.to_thread(
                    _normalize_ai_items, raw, subject_id=subject_id, grade_group=grade_group, extracted=extracted
                )
            )
        except Exception as exc:
            logger.warning("AI import could not read part %d/%d: %s", idx + 1, len(parts), exc)
            unreadable = exc
            warnings.append(f"Bỏ qua phần {idx + 1}/{len(parts)} vì AI trả về nội dung không đọc được.")

    if not results and unreadable is not None:
        raise ValueError(str(unreadable)) from unreadable
    return results[:limit], warnings, build_usage()
