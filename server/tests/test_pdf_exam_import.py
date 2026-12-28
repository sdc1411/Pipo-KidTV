"""PDF exams: answers printed in bold, pictures next to their question, pictures shown to the AI."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pypdf import PdfReader

from app.quiz import exam_importer
from app.quiz.exam_importer import (
    ExtractedDocument,
    LineMeta,
    extract_pdf_content,
    parse_tools_questions,
)

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "docs" / "import-exam-samples"
TECH_PDF = SAMPLES_DIR / "NGÂN HÀNG CÔNG NGHỆ.pdf"
ENGLISH_PDF = SAMPLES_DIR / "READING AND WRITING REVIEW HK1 NH 26-27.pdf"

# The options printed in bold, read off the rendered pages of TECH_PDF: levels 1, 2 and 3.
TECH_ANSWERS = "ABBACACCAACBCCCABBBBCBCAABACBAA" + "CCADDDDCABBBDADABBBCCAAABA" + "BBBBCBBDCCDAACBDBCDAAC"


def _parse(doc: ExtractedDocument, limit: int = 200) -> tuple[list[dict], list[str]]:
    return parse_tools_questions(doc, subject_id="x", grade_group="Lớp 3", max_questions=limit)


def _text_doc(text: str, bold: dict[int, str] | None = None, source: str = "pdf") -> ExtractedDocument:
    lines = [
        LineMeta(text=ln, highlighted_letters=set((bold or {}).get(i, ""))) for i, ln in enumerate(text.splitlines())
    ]
    return ExtractedDocument(source_type=source, text=text, lines=lines)


@pytest.fixture(scope="module")
def tech(tmp_path_factory) -> ExtractedDocument:
    if not TECH_PDF.is_file():
        pytest.skip("sample missing")
    return extract_pdf_content(TECH_PDF.read_bytes(), tmp_path_factory.mktemp("tech"), page_range="1-22")


def test_bold_answers_are_read(tech: ExtractedDocument) -> None:
    items, _ = _parse(tech)
    assert "".join("ABCD"[q["answer_index"]] for q in items) == TECH_ANSWERS
    assert not any(q["needs_answer_review"] for q in items)
    # "a. b. c. c." in the exam, "TỰ LUẬN" right after the last option, and a "ghi Đ / ghi S" exercise
    lampshade = next(q for q in items if q["prompt"] == "Chụp đèn có tác dụng gì?")
    assert lampshade["options"][3].startswith("Bảo vệ bóng đèn")
    assert items[-1]["options"][3] == "Tự sửa dây điện."
    assert not any("ghi Đ" in q["prompt"] for q in items)


def test_pictures_go_to_their_own_question(tech: ExtractedDocument) -> None:
    items, _ = _parse(tech)
    with_picture = {q["prompt"]: q["image_url"] for q in items if q["image_url"]}
    assert [p[:24] for p in with_picture] == [
        "Đối tượng tự nhiên trong",
        "Em hãy quan sát và cho b",
        "Bạn nhỏ dùng máy thu tha",
        "Quan sát hình ảnh cho bi",
        "Em hãy quan sát tranh và",
        "Quan sát hình ảnh dưới đ",
    ]
    # The four pictures of question 2 form one wide strip.
    first = next(iter(with_picture.values()))
    with Image.open(tech.media_dir / first.rsplit("/", 1)[-1]) as img:
        assert img.width > 3 * img.height


def test_question_limit_is_reported(tech: ExtractedDocument) -> None:
    items, warnings = _parse(tech, limit=60)
    assert len(items) == 60
    assert any("79 câu" in w and "60 câu đầu" in w for w in warnings)


def test_occasional_bold_is_not_an_answer_key() -> None:
    block = "Câu {n}: Chọn số?\nA. 1\nB. 2\nC. 3\nD. 4"
    text = "\n".join(block.format(n=n) for n in range(1, 6))
    items, _ = _parse(_text_doc(text, bold={2: "B"}))
    assert items[0]["answer_index"] == 1
    assert all(q["needs_answer_review"] for q in items)


def test_two_marked_options_need_a_review() -> None:
    items, _ = _parse(_text_doc("Câu 1: Chọn số?\nA. 1\nB. 2\nC. 3\nD. 4", bold={1: "A", 2: "B"}))
    assert items[0]["needs_answer_review"] is True


# --- AI -----------------------------------------------------------------------


def _run_ai(monkeypatch, doc: ExtractedDocument, reply, limit: int = 60) -> tuple[list[dict], list[str], list[dict]]:
    calls: list[dict] = []

    async def fake_call(**kwargs):
        calls.append(kwargs)
        text = json.dumps(reply(len(calls), kwargs))
        return SimpleNamespace(text=text, input_tokens=1, output_tokens=1, cost_usd=0.0, cost_vnd=0), {"id": "c"}, []

    monkeypatch.setattr(exam_importer, "call_with_fallback", fake_call)
    items, warnings, _ = asyncio.run(
        exam_importer.analyze_with_ai(
            doc, connections=[{"id": "c"}], subject_id="x", subject_name="X", grade_group="Lớp 3", max_questions=limit
        )
    )
    return items, warnings, calls


def _item(prompt: str, **extra) -> dict:
    return {"prompt": prompt, "options": list("wxyz"), "answer_index": 1, **extra}


def test_ai_sees_the_pages_with_pictures(monkeypatch, tmp_path: Path) -> None:
    if not ENGLISH_PDF.is_file():
        pytest.skip("sample missing")
    doc = extract_pdf_content(ENGLISH_PDF.read_bytes(), tmp_path, page_range="1-11")
    # Pictures of a row are numbered from left to right.
    row = [doc.image_boxes[f"img_{i}"] for i in range(1, 5)]
    assert [b[1] for b in row] == sorted(b[1] for b in row)
    assert {b[0] for b in row} == {1}

    items, _, calls = _run_ai(
        monkeypatch, doc, lambda n, _kw: [_item(f"Câu {n}", image_ref=["img_1", "img_2"] if n == 1 else None)]
    )
    page_total = 0
    for call in calls:
        if call["media_bytes"]:
            assert call["media_mime"] == "application/pdf"
            page_total += len(PdfReader(io.BytesIO(call["media_bytes"])).pages)
    assert page_total >= 7  # pages 1-4 and 9-11 hold every picture
    assert calls[0]["media_bytes"]
    assert "img_1: trang 1" in calls[0]["user_prompt"]
    assert items[0]["image_url"] == doc.images["img_1+img_2"]


def test_ai_is_told_the_marked_answers_and_text_pages_stay_text(monkeypatch, tech: ExtractedDocument) -> None:
    _, _, calls = _run_ai(monkeypatch, tech, lambda n, _kw: [_item(f"Câu {n}")])
    sent = "\n".join(c["user_prompt"] for c in calls)
    assert "b. Cá heo [ĐÁP ÁN ĐƯỢC ĐÁNH DẤU: B]" in sent
    assert all(f"--- Trang {n} ---" in sent for n in range(1, 23))
    assert any(c["media_bytes"] for c in calls) and not all(c["media_bytes"] for c in calls)


def test_ai_reports_unread_pages_and_missing_answers(monkeypatch, tech: ExtractedDocument) -> None:
    items, warnings, calls = _run_ai(
        monkeypatch, tech, lambda _n, _kw: [_item("Một"), _item("Hai", answer_index=None)], limit=2
    )
    assert len(calls) == 1
    assert [q["needs_answer_review"] for q in items] == [False, True]
    assert any("chưa đọc từ trang" in w for w in warnings)
