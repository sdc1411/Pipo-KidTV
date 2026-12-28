from __future__ import annotations

import hashlib
import io
import logging
import re
import time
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
    (("công nghệ", "cong nghe", "congnghe"), "Công nghệ"),
    (("tự nhiên", "tu nhien", "tnxh"), "Tự nhiên & Xã hội"),
    (("khoa học", "khoa hoc", "science"), "Khoa học"),
    (("lịch sử", "lich su", "history"), "Lịch sử"),
    (("địa lý", "dia ly", "địa lí", "dia li", "geography"), "Địa lý"),
    (("đạo đức", "dao duc"), "Đạo đức"),
    (("tiếng việt", "tieng viet", "ngữ văn", "ngu van"), "Tiếng Việt"),
    (("vật lý", "vat ly", "vật lí", "physics"), "Vật lý"),
    (("hóa học", "hoa hoc", "chemistry"), "Hóa học"),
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
_QUESTION_START_RE = re.compile(
    r"^\s*(?:M\d+\s*[-–.:]?\s*)?(?:Câu|Question|Bài)\s*(\d{1,3})\s*[:.)\-–]\s*(.*)$",
    re.IGNORECASE,
)
_NUMBERED_START_RE = re.compile(r"^\s*(\d{1,3})\s*[.)]\s+(.*)$")
_OPT_MARKER_RE = re.compile(r"(?:(?<=^)|(?<=[\s;,|]))([A-Da-d])\s*[.)]\s+")
_ANSWER_KEY_RE = re.compile(
    r"(?:Đáp\s*án(?:\s*đúng)?|Answer|Key)\s*[:\-]\s*([A-Da-d])\b",
    re.IGNORECASE,
)
_ANSWER_LETTERS = {"A": 0, "B": 1, "C": 2, "D": 3}

_RED_HEX_SET = {"FF0000", "EE0000", "E00000", "D00000", "C00000", "CC0000", "DC2626", "EF4444", "E41E66"}


@dataclass
class LineMeta:
    text: str
    highlighted_letters: set[str] = field(default_factory=set)
    is_fully_highlighted: bool = False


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


def _run_is_highlighted(run_el: ET.Element) -> bool:
    rpr = run_el.find(f"{{{_W_NS}}}rPr")
    if rpr is None:
        return False
    b_el = rpr.find(f"{{{_W_NS}}}b")
    if b_el is not None:
        val = (b_el.attrib.get(f"{{{_W_NS}}}val") or "1").lower()
        if val not in ("0", "false", "off"):
            return True
    u_el = rpr.find(f"{{{_W_NS}}}u")
    if u_el is not None:
        val = (u_el.attrib.get(f"{{{_W_NS}}}val") or "single").lower()
        if val not in ("none", "0", "false"):
            return True
    c_el = rpr.find(f"{{{_W_NS}}}color")
    if c_el is not None and _is_red_hex(c_el.attrib.get(f"{{{_W_NS}}}val")):
        return True
    hl_el = rpr.find(f"{{{_W_NS}}}highlight")
    if hl_el is not None:
        val = (hl_el.attrib.get(f"{{{_W_NS}}}val") or "none").lower()
        if val not in ("none", "white"):
            return True
    return False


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
    target_to_ref: dict[str, str] = {}
    lines: list[LineMeta] = []
    warnings: list[str] = []

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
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

        def resolve_image_ref(rid: str) -> str | None:
            target = rels_map.get(rid)
            if not target:
                return None
            zip_path = target.lstrip("/")
            if not zip_path.startswith("word/"):
                zip_path = f"word/{zip_path}"
            if zip_path in target_to_ref:
                return target_to_ref[zip_path]
            if zip_path not in names:
                return None
            saved = _save_media_bytes(media_dir, zf.read(zip_path), Path(zip_path).suffix)
            if not saved:
                return None
            _fname, url = saved
            ref = f"img_{len(images) + 1}"
            images[ref] = url
            target_to_ref[zip_path] = ref
            return ref

        def parse_paragraph(p_el: ET.Element) -> list[LineMeta]:
            segments: list[tuple[str, bool]] = []

            def walk_node(node: ET.Element) -> None:
                t = _local_tag(node.tag)
                if t in ("oMathPara", "oMath"):
                    math_txt = _omml_to_text(node).strip()
                    if math_txt:
                        segments.append((math_txt, False))
                    return
                if t == "r":
                    hl = _run_is_highlighted(node)
                    for child in node:
                        ct = _local_tag(child.tag)
                        if ct == "t":
                            if child.text:
                                segments.append((child.text, hl))
                        elif ct == "tab":
                            segments.append(("  ", False))
                        elif ct in ("br", "cr"):
                            segments.append(("\n", False))
                        elif ct == "drawing":
                            for blip in child.iter(f"{{{_A_NS}}}blip"):
                                rid = blip.attrib.get(f"{{{_R_NS}}}embed")
                                if rid:
                                    ref = resolve_image_ref(rid)
                                    if ref:
                                        segments.append((f" [IMAGE:{ref}] ", False))
                        elif ct == "pict":
                            for imd in child.iter(f"{{{_V_NS}}}imagedata"):
                                rid = imd.attrib.get(f"{{{_R_NS}}}id")
                                if rid:
                                    ref = resolve_image_ref(rid)
                                    if ref:
                                        segments.append((f" [IMAGE:{ref}] ", False))
                    return
                if t == "hyperlink":
                    for ch in node:
                        walk_node(ch)
                    return
                if t == "sdtContent":
                    for ch in node:
                        walk_node(ch)
                    return
                if t in ("pPr", "rPr", "bookmarkStart", "bookmarkEnd"):
                    return
                for ch in node:
                    walk_node(ch)

            walk_node(p_el)

            # Build per-line strings and track highlighted option markers
            out: list[LineMeta] = []
            cur_segs: list[tuple[str, bool]] = []

            def flush_line() -> None:
                if not cur_segs:
                    return
                full = "".join(s for s, _ in cur_segs)
                cleaned = re.sub(r"[ \t]+", " ", full).strip()
                if not cleaned:
                    cur_segs.clear()
                    return
                hl_letters: set[str] = set()
                non_space_len = 0
                hl_non_space_len = 0
                for seg_txt, is_hl in cur_segs:
                    stripped = seg_txt.replace(" ", "").replace("\t", "")
                    non_space_len += len(stripped)
                    if is_hl:
                        hl_non_space_len += len(stripped)
                        for m in re.finditer(r"(?:^|[\s;,|])([A-Da-d])\s*[.)]", seg_txt):
                            hl_letters.add(m.group(1).upper())
                        stripped_alpha = seg_txt.strip().rstrip(".)").upper()
                        if stripped_alpha in _ANSWER_LETTERS:
                            hl_letters.add(stripped_alpha)
                is_full_hl = non_space_len > 0 and (hl_non_space_len / non_space_len) >= 0.65
                out.append(LineMeta(text=cleaned, highlighted_letters=hl_letters, is_fully_highlighted=is_full_hl))
                cur_segs.clear()

            for txt, is_hl in segments:
                if "\n" in txt:
                    parts = txt.split("\n")
                    for idx, part in enumerate(parts):
                        if part:
                            cur_segs.append((part, is_hl))
                        if idx < len(parts) - 1:
                            flush_line()
                else:
                    cur_segs.append((txt, is_hl))
            flush_line()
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
                    cell_lines_all: list[LineMeta] = []
                    for tc in cells:
                        tc_lines: list[LineMeta] = []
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
                        hl_set: set[str] = set()
                        for lm in cell_lines_all:
                            hl_set.update(lm.highlighted_letters)
                        lines.append(LineMeta(text=merged, highlighted_letters=hl_set))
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
        lines=lines,
        images=images,
        warnings=warnings,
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

    images: dict[str, str] = {}
    seen_hashes: set[str] = set()
    lines: list[LineMeta] = []
    text_chars = 0
    total_imgs = 0
    max_imgs_per_page = 16
    max_imgs_total = 80
    missing_pillow_warned = False

    for page_num in pages_to_read:
        page = reader.pages[page_num - 1]
        lines.append(LineMeta(text=f"--- Trang {page_num} ---"))
        page_text = ""
        try:
            page_text = page.extract_text() or ""
        except Exception as exc:
            warnings.append(f"Trang {page_num}: lỗi trích văn bản ({exc}).")
        text_chars += len(page_text.strip())
        for raw_line in page_text.splitlines():
            clean = re.sub(r"[ \t]+", " ", raw_line).strip()
            if clean:
                lines.append(LineMeta(text=clean))

        if len(images) >= max_imgs_total:
            continue
        try:
            page_images = list(page.images)
        except ImportError:
            if not missing_pillow_warned:
                warnings.append("Máy chủ thiếu thư viện Pillow nên chưa trích được ảnh trong PDF.")
                missing_pillow_warned = True
            page_images = []
        except Exception as exc:
            if "pillow" in str(exc).lower() and not missing_pillow_warned:
                warnings.append("Máy chủ thiếu thư viện Pillow nên chưa trích được ảnh trong PDF.")
                missing_pillow_warned = True
            page_images = []

        added_on_page = 0
        for img_file in page_images:
            if added_on_page >= max_imgs_per_page or len(images) >= max_imgs_total:
                break
            try:
                saved = _save_pdf_image(media_dir, img_file, seen_hashes)
                if saved:
                    _fname, url = saved
                    ref = f"img_{len(images) + 1}"
                    images[ref] = url
                    total_imgs += 1
                    added_on_page += 1
                    lines.append(LineMeta(text=f"[IMAGE:{ref}]"))
            except ImportError:
                if not missing_pillow_warned:
                    warnings.append("Máy chủ thiếu thư viện Pillow nên chưa trích được ảnh trong PDF.")
                    missing_pillow_warned = True
                break
            except Exception:
                continue

    avg_chars = text_chars / max(1, len(pages_to_read))
    needs_multimodal = avg_chars < 80 or (total_imgs >= len(pages_to_read) and avg_chars < 220)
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
    )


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
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        return ExtractedDocument(
            source_type="text",
            text=text,
            lines=[LineMeta(text=ln.strip()) for ln in text.splitlines() if ln.strip()],
        )

    raw_text = (pasted_text or "").lstrip("\ufeff").strip()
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


def _split_inline_options(line: str) -> list[tuple[str, str]]:
    """Split a single line containing one or more options like 'a. Foo   b. Bar'."""
    matches = list(_OPT_MARKER_RE.finditer(line))
    if not matches:
        return []
    # Only treat as option sequence if first marker starts at beginning of line
    # or the sequence contains consecutive letters (A/B, C/D)
    first_letter = matches[0].group(1).upper()
    if matches[0].start() > 2 and len(matches) < 2:
        return []
    if matches[0].start() > 0 and first_letter not in ("A", "B", "C"):
        return []
    result: list[tuple[str, str]] = []
    for idx, m in enumerate(matches):
        letter = m.group(1).upper()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(line)
        val = line[start:end].strip(" \t|,;")
        result.append((letter, val))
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

    for lm in extracted.lines:
        txt = lm.text.strip()
        if not txt or txt.startswith("--- Trang "):
            continue
        m_q = _QUESTION_START_RE.match(txt)
        if m_q:
            seen_explicit = True
            if current_block:
                blocks.append(current_block)
            body = m_q.group(2).strip()
            current_block = [LineMeta(text=body, highlighted_letters=set(lm.highlighted_letters), is_fully_highlighted=lm.is_fully_highlighted)] if body else []
            continue
        if not seen_explicit:
            m_n = _NUMBERED_START_RE.match(txt)
            if m_n and not _OPT_MARKER_RE.match(txt):
                if current_block:
                    blocks.append(current_block)
                body = m_n.group(2).strip()
                current_block = [LineMeta(text=body, highlighted_letters=set(lm.highlighted_letters), is_fully_highlighted=lm.is_fully_highlighted)] if body else []
                continue
        if current_block is not None:
            current_block.append(lm)

    if current_block:
        blocks.append(current_block)

    items: list[dict[str, Any]] = []
    skipped_non_mcq = 0

    for block in blocks:
        if len(items) >= max_questions:
            break
        prompt_parts: list[str] = []
        options_map: dict[str, str] = {}
        img_refs: list[str] = []
        explicit_answer: str | None = None
        highlighted_answer_candidates: set[str] = set()
        in_options = False
        last_opt_letter: str | None = None

        for lm in block:
            txt = lm.text.strip()
            # Pull out any image references anywhere in the block
            img_refs.extend(_IMG_TOKEN_RE.findall(txt))

            m_ans = _ANSWER_KEY_RE.search(txt)
            if m_ans and (len(txt) <= 35 or txt.lower().startswith(("đáp án", "answer", "key"))):
                explicit_answer = m_ans.group(1).upper()
                continue

            inline_opts = _split_inline_options(txt)
            if inline_opts and (len(inline_opts) >= 2 or in_options or inline_opts[0][0] == "A"):
                in_options = True
                for letter, val in inline_opts:
                    if letter in _ANSWER_LETTERS and letter not in options_map:
                        clean_val, opt_imgs = _clean_text_and_image_refs(val)
                        img_refs.extend(opt_imgs)
                        options_map[letter] = clean_val
                        last_opt_letter = letter
                        if letter in lm.highlighted_letters:
                            highlighted_answer_candidates.add(letter)
                        elif len(inline_opts) == 1 and lm.is_fully_highlighted:
                            highlighted_answer_candidates.add(letter)
                continue

            if not in_options:
                clean_p, p_imgs = _clean_text_and_image_refs(txt)
                img_refs.extend(p_imgs)
                if clean_p:
                    prompt_parts.append(clean_p)
            elif last_opt_letter and txt and not _IMG_TOKEN_RE.fullmatch(txt):
                clean_cont, cont_imgs = _clean_text_and_image_refs(txt)
                img_refs.extend(cont_imgs)
                if clean_cont and len(options_map[last_opt_letter]) < 120:
                    options_map[last_opt_letter] = f"{options_map[last_opt_letter]} {clean_cont}".strip()

        prompt_txt = " ".join(prompt_parts).strip()
        if not prompt_txt or not all(k in options_map and options_map[k] for k in ("A", "B", "C", "D")):
            skipped_non_mcq += 1
            continue

        # Resolve image URL from first valid extracted image ref
        image_url: str | None = None
        for ref in img_refs:
            if ref in extracted.images:
                image_url = extracted.images[ref]
                break

        needs_image = bool(_VISUAL_CUE_RE.search(prompt_txt)) and image_url is None

        if explicit_answer in _ANSWER_LETTERS:
            answer_index = _ANSWER_LETTERS[explicit_answer]
            needs_answer_review = False
            confidence = "high"
        elif len(highlighted_answer_candidates) == 1:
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
                "options": [options_map["A"], options_map["B"], options_map["C"], options_map["D"]],
                "answer_index": answer_index,
                "explain": "",
                "tts_text": None,
                "image_url": image_url,
                "needs_image": needs_image,
                "needs_answer_review": needs_answer_review,
                "confidence": confidence,
            }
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
        "- Nếu tài liệu không ghi sẵn đáp án và bạn tự suy luận hoặc không chắc, đặt needs_answer_review=true nếu không chắc chắn, ngược lại false.\n"
        f"- {tts_rule}\n"
        "CHỈ trả về mảng JSON hợp lệ (không giải thích ngoài JSON), mỗi phần tử gồm:\n"
        '{"topic": "string", "prompt": "string", "options": ["A","B","C","D"], "answer_index": 0, '
        '"explain": "giải thích ngắn 1 câu", "tts_text": null, "image_ref": "img_1 hoặc null", '
        '"needs_image": false, "needs_answer_review": false}'
    )


def _normalize_ai_items(
    raw_items: list[dict[str, Any]],
    *,
    subject_id: str,
    grade_group: str,
    images_map: dict[str, str],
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
            ans_idx = int(item.get("answer_index", 0))
        except (TypeError, ValueError):
            ans_idx = 0
        if not (0 <= ans_idx <= 3):
            ans_idx = 0
        raw_ref = item.get("image_ref")
        image_ref = str(raw_ref).strip() if raw_ref else ""
        if image_ref.startswith("[IMAGE:") and image_ref.endswith("]"):
            image_ref = image_ref[7:-1]
        image_url = images_map.get(image_ref) if image_ref in images_map else None
        needs_img = bool(item.get("needs_image")) or (
            bool(_VISUAL_CUE_RE.search(prompt)) and image_url is None
        )
        needs_review = bool(item.get("needs_answer_review"))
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
            _normalize_ai_items(raw, subject_id=subject_id, grade_group=grade_group, images_map=extracted.images)
        )
        return results[:limit], warnings, build_usage()

    # Case 2: Multimodal PDF (for image-heavy/scanned PDFs within <= 15 MB — Gemini, OpenAI & Claude)
    if (
        extracted.source_type == "pdf"
        and extracted.needs_multimodal
        and extracted.raw_media_bytes
        and len(extracted.raw_media_bytes) <= 15 * 1024 * 1024
    ):
        page_note = (
            f"Tập trung vào các trang: {', '.join(str(p) for p in extracted.pages_processed)}."
            if extracted.pages_processed
            else ""
        )
        user_instr = (
            f"Đọc trực tiếp tài liệu PDF đính kèm (cả chữ và hình minh họa). {page_note}\n"
            f"Trích xuất/chuyển đổi thành tối đa {limit} câu hỏi trắc nghiệm 4 đáp án sát nội dung nhất. "
            f"Các ảnh đã trích sẵn có thể tham chiếu bằng image_ref: {list(extracted.images.keys()) or 'không có'}."
        )
        res, used_conn, skipped = await call_with_fallback(
            connections=active_conns,
            system_prompt=sys_prompt,
            user_prompt=user_instr,
            thinking_level_override=thinking_level_override,
            media_bytes=extracted.raw_media_bytes,
            media_mime="application/pdf",
            temperature=0.3,
            timeout=120.0,
        )
        accumulate(res, used_conn, skipped)
        raw = _extract_json_array(res.text)
        results.extend(
            _normalize_ai_items(raw, subject_id=subject_id, grade_group=grade_group, images_map=extracted.images)
        )
        return results[:limit], warnings, build_usage()

    # Case 3: Text chunked processing (DOCX, text-rich PDF, pasted text)
    chunks = _chunk_text(extracted.text, max_chars=3500)
    if not chunks:
        return [], warnings, build_usage()

    unreadable: Exception | None = None
    for idx, chunk in enumerate(chunks):
        remaining = limit - len(results)
        if remaining <= 0:
            break
        user_msg = (
            f"Phần {idx + 1}/{len(chunks)} của tài liệu ôn thi. "
            f"Hãy trích xuất hoặc chuyển đổi thành tối đa {remaining} câu hỏi trắc nghiệm 4 đáp án:\n\n{chunk}"
        )
        try:
            res, used_conn, skipped = await call_with_fallback(
                connections=active_conns,
                system_prompt=sys_prompt,
                user_prompt=user_msg,
                thinking_level_override=thinking_level_override,
                temperature=0.3,
                timeout=90.0,
            )
        except Exception as exc:
            # Every connection was already tried, so the next parts would only fail as slowly.
            if not results:
                raise
            logger.warning("AI import stopped at part %d/%d: %s", idx + 1, len(chunks), exc)
            warnings.append(
                f"AI dừng ở phần {idx + 1}/{len(chunks)} của tài liệu ({exc}). "
                f"Chỉ có {len(results)} câu của các phần trước, hãy import lại phần còn thiếu."
            )
            break
        accumulate(res, used_conn, skipped)
        try:
            raw = _extract_json_array(res.text)
            results.extend(
                _normalize_ai_items(raw, subject_id=subject_id, grade_group=grade_group, images_map=extracted.images)
            )
        except Exception as exc:
            logger.warning("AI import could not read part %d/%d: %s", idx + 1, len(chunks), exc)
            unreadable = exc
            warnings.append(f"Bỏ qua phần {idx + 1}/{len(chunks)} vì AI trả về nội dung không đọc được.")

    if not results and unreadable is not None:
        raise ValueError(str(unreadable)) from unreadable
    return results[:limit], warnings, build_usage()
