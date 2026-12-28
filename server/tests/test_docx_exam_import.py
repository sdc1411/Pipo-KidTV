"""Word exams: marked answers, automatic numbering, missing dots, boxes, pictures, and pictures for the AI."""

from __future__ import annotations

import asyncio
import io
import json
import unicodedata
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from app.quiz import exam_importer
from app.quiz.exam_importer import (
    ExtractedDocument,
    extract_document,
    extract_docx_content,
    parse_tools_questions,
)

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "docs" / "import-exam-samples"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _parse(doc: ExtractedDocument) -> list[dict]:
    return parse_tools_questions(doc, subject_id="x", grade_group="Lớp 3", max_questions=200)[0]


def _answers(items: list[dict]) -> str:
    return "".join("?" if q["needs_answer_review"] else "ABCD"[q["answer_index"]] for q in items)


def _sample(name: str, media: Path) -> ExtractedDocument:
    path = SAMPLES_DIR / name
    if not path.is_file():
        pytest.skip("sample missing")
    return extract_docx_content(path.read_bytes(), media)


def _run(text: str, props: str = "") -> str:
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def _p(*runs: str, num: str = "") -> str:
    ppr = f'<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr></w:pPr>' if num else ""
    return f"<w:p>{ppr}{''.join(r if r.startswith('<') else _run(r) for r in runs)}</w:p>"


def _docx(tmp_path: Path, *paragraphs: str, numbering: str = "") -> ExtractedDocument:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body>{"".join(paragraphs)}</w:body></w:document>')
        if numbering:
            zf.writestr("word/numbering.xml", f'<w:numbering xmlns:w="{W}">{numbering}</w:numbering>')
    return extract_docx_content(buf.getvalue(), tmp_path)


def _texts(text: str) -> ExtractedDocument:
    return extract_document(filename="", raw_bytes=None, pasted_text=text, media_dir=Path("."))


BOLD, RED = "<w:b/>", '<w:color w:val="FF0000"/>'


# --- the sample files, checked against the pages Word prints ------------------


def test_informatics_sample(tmp_path: Path) -> None:
    items = _parse(_sample("ĐỀ CƯƠNG ÔN TẬP TIN HỌC 3 gui Gv co 3 muc.docx", tmp_path))
    # "?": the five questions that have two right answers in the exam
    assert _answers(items) == "DA?BBBBD?DDCBDAADDBAAD??BCABA?B"
    assert items[4]["options"][1] == "Trời đang mưa to."  # printed as "A. C. C. D."
    assert items[9]["options"][3] == "Cả A và B"  # the next lesson title is not part of it
    icons = next(q for q in items if "trình duyệt web" in q["prompt"])
    assert icons["options"] == ["Hình A", "Hình B", "Hình C", "Hình D"]
    with Image.open(tmp_path / icons["image_url"].rsplit("/", 1)[-1]) as img:
        assert img.width > 2 * img.height


def test_weekly_maths_sample(tmp_path: Path) -> None:
    items = _parse(_sample("đề ôn tập cuối tuân.docx", tmp_path))
    assert len(items) == 65
    assert not any("tính rồi" in q["prompt"] or "Nối" in q["prompt"] for q in items)
    for q in items:
        assert not any(word in " ".join(q["options"]) for word in ("luận", "LUẬN", "Bài", "Câu", "Đ/á")), q
    by_prompt = {q["prompt"]: q for q in items}

    def find(part: str) -> dict:
        return next(q for prompt, q in by_prompt.items() if part in prompt)

    assert find("5 trăm, 3 chục, 8 đơn vị")["options"] == ["358", "353", "538", "555"]  # "a." printed by Word
    assert find("5 trăm, 2 chục và 8")["options"] == ["825", "582", "528", "258"]  # "a 825"
    assert "42 : ☐ = 7" in find("42 :")["prompt"]
    assert "☐ x 5" in find("x 5 =")["prompt"]
    assert _answers([find("Nhiệt kế trong hình"), find("602 + 19")]) == "CB"
    # Floating pictures go to the question they are drawn next to.
    assert [q["prompt"][8:29] for q in items if q["image_url"]] == [
        "Hình dưới đây có bao ",
        "Quan sát hình và trả ",
        "Đã tô màu một phần mấ",
        "Hình vẽ dưới đây có:(",
        "Hình bên đã tô màu và",
        "Quan sát hình bên và ",
    ]


def test_maths_and_vietnamese_sample(tmp_path: Path) -> None:
    items = _parse(_sample("detoan.docx", tmp_path))
    assert _answers(items) == "??????CAA"  # the maths part has no answers; one Vietnamese question is all red
    assert "☐ + 275 = 640" in items[4]["prompt"] and items[4]["image_url"] is None
    assert items[8]["options"][3] == "Câu khiến"


def test_essay_only_sample_has_no_choices(tmp_path: Path) -> None:
    assert _parse(_sample("ĐỀ CƯƠNG MÔN CÔNG NGHỆ 3.docx", tmp_path)) == []


# --- single rules -------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ([_run("A. ", BOLD) + _run("1"), _run("B. 2", BOLD), _run("C. ", BOLD) + _run("3"), _run("D. ", BOLD) + _run("4")], "B"),
        ([_run("A. 1"), _run("B", RED) + _run(". 2"), _run("C. 3"), _run("D. 4")], "B"),
        ([_run("A. 1", RED), _run("B. 2", RED), _run("C. 3", RED + BOLD), _run("D. 4", RED)], "C"),
        ([_run("A. 1", BOLD), _run("B. 2"), _run("C. 3", BOLD), _run("D. 4")], "?"),
        ([_run("A. 1", BOLD), _run("B. 2", RED), _run("C. 3"), _run("D. 4")], "?"),
        ([_run("A. 1"), _run("B. 2"), _run("C. 3"), _run("D. 4")], "?"),
    ],
)
def test_marked_option(tmp_path: Path, options: list[str], expected: str) -> None:
    doc = _docx(tmp_path, _p(_run("Câu 1: Chọn số?", BOLD)), *(f"<w:p>{o}</w:p>" for o in options))
    assert _answers(_parse(doc)) == expected


def test_numbers_printed_by_word(tmp_path: Path) -> None:
    def level(abstract: int, fmt: str, text: str) -> str:
        return (
            f'<w:abstractNum w:abstractNumId="{abstract}"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
            f'<w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/></w:lvl></w:abstractNum>'
        )

    restart = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>'
    numbering = (
        level(0, "decimal", "Câu %1:")
        + level(1, "upperLetter", "%1.")
        + '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
        + f'<w:num w:numId="3"><w:abstractNumId w:val="1"/>{restart}</w:num>'
    )
    doc = _docx(
        tmp_path,
        _p("Một?", num="1"),
        *(_p(o, num="2") for o in "wxyz"),
        _p("Hai?", num="1"),
        *(_p(o, num="3") for o in "stuv"),
        numbering=numbering,
    )
    assert [(q["prompt"], "".join(q["options"])) for q in _parse(doc)] == [("Một?", "wxyz"), ("Hai?", "stuv")]


def test_ordinary_text_is_not_mistaken_for_markers() -> None:
    items = _parse(
        _texts(
            "Câu 1: Lan dậy lúc 6 a.m. rồi làm\nCâu 2 trong vở. Đó là mấy giờ?\n"
            "A. Sáng\nB. Trưa\nC. Lớp học có phần\nthực hành ở sân\nD. Tối"
        )
    )
    assert len(items) == 1
    assert items[0]["prompt"].endswith("Câu 2 trong vở. Đó là mấy giờ?")
    assert items[0]["options"][2] == "Lớp học có phần thực hành ở sân"


def test_matching_with_real_choices_is_kept() -> None:
    items = _parse(_texts("Câu 1: Nối cột A với cột B?\nA. 1-a, 2-b\nB. 1-b, 2-a\nC. 1-a, 2-a\nD. 1-b, 2-b"))
    assert len(items) == 1


def test_blank_box_picture() -> None:
    def picture(fill: str | None) -> bytes:
        img = Image.new("RGB", (60, 40), "white")
        ImageDraw.Draw(img).rectangle((1, 1, 58, 38), outline="black", width=2, fill=fill)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    assert exam_importer._is_blank_box(picture(None)) is True
    assert exam_importer._is_blank_box(picture("orange")) is False


# --- AI -----------------------------------------------------------------------


def test_ai_sees_word_pictures(monkeypatch, tmp_path: Path) -> None:
    doc = _sample("ĐỀ CƯƠNG ÔN TẬP TIN HỌC 3 gui Gv co 3 muc.docx", tmp_path)
    calls: list[dict] = []

    async def fake_call(**kwargs):
        calls.append(kwargs)
        reply = [{"prompt": f"Câu {len(calls)}", "options": list("wxyz"), "answer_index": 1, "image_ref": ["img_1", "img_2"]}]
        return (
            SimpleNamespace(text=json.dumps(reply), input_tokens=1, output_tokens=1, cost_usd=0.0, cost_vnd=0),
            {"id": "c"},
            [],
        )

    monkeypatch.setattr(exam_importer, "call_with_fallback", fake_call)
    items, _, _ = asyncio.run(
        exam_importer.analyze_with_ai(
            doc, connections=[{"id": "c"}], subject_id="x", subject_name="X", grade_group="Lớp 3", max_questions=60
        )
    )
    for call in calls:
        has_picture = "[IMAGE:img_" in call["user_prompt"]
        assert bool(call["media_bytes"]) is has_picture
        assert call["media_mime"] == ("image/jpeg" if has_picture else None)
    assert any(c["media_bytes"] for c in calls) and not all(c["media_bytes"] for c in calls)
    with Image.open(io.BytesIO(next(c["media_bytes"] for c in calls if c["media_bytes"]))) as sheet:
        assert sheet.format == "JPEG"
    sent = "\n".join(c["user_prompt"] for c in calls)
    assert "B. Mai có mưa. [ĐÁP ÁN ĐƯỢC ĐÁNH DẤU: B]" in sent
    assert items[0]["image_url"] == doc.images["img_1+img_2"]


def test_split_accents_are_read(tmp_path: Path) -> None:
    text = unicodedata.normalize("NFD", "Câu 1: Đúng ghi Đ, sai ghi S\nA. 1\nB. 2\nC. 3\nD. 4")
    assert _parse(_docx(tmp_path, *(_p(line) for line in text.splitlines()))) == []
    assert _parse(_texts(text)) == []


def test_cropped_picture() -> None:
    img = Image.new("RGB", (100, 40), "red")
    img.paste("blue", (50, 0, 100, 40))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data, suffix = exam_importer._crop_picture(buf.getvalue(), (0.5, 0, 0, 0), ".png")
    with Image.open(io.BytesIO(data)) as out:
        assert suffix == ".png" and out.size == (50, 40) and out.convert("RGB").getpixel((0, 0)) == (0, 0, 255)
