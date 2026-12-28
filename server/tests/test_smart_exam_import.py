from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import quote

from fastapi.testclient import TestClient

from app.quiz.exam_importer import (
    extract_docx_content,
    extract_pdf_content,
    parse_tools_questions,
    suggest_metadata_from_filename,
)

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "docs" / "import-exam-samples"


def test_suggest_metadata_from_filenames() -> None:
    m1 = suggest_metadata_from_filename("ĐỀ CƯƠNG ÔN TẬP TIN HỌC 3 gui Gv co 3 muc.docx")
    assert m1["detected_grade"] == "Lớp 3"
    assert m1["detected_subject_name"] == "Tin học"

    m2 = suggest_metadata_from_filename("NGÂN HÀNG CÔNG NGHỆ.pdf")
    assert m2["detected_subject_name"] == "Công nghệ"

    m3 = suggest_metadata_from_filename("READING AND WRITING REVIEW HK1 NH 26-27.pdf")
    assert m3["detected_subject_name"] == "Tiếng Anh"
    # Must not falsely detect HK1 as Lớp 1 or 26-27 as Lớp 2
    assert m3["detected_grade"] is None


def test_real_detoan_docx_omml_and_images(tmp_path: Path) -> None:
    sample = SAMPLES_DIR / "detoan.docx"
    assert sample.is_file(), f"Missing sample: {sample}"
    extracted = extract_docx_content(sample.read_bytes(), tmp_path / "media")
    assert extracted.source_type == "docx"
    assert len(extracted.images) >= 1
    assert "/" in extracted.text, "Expected OMML fractions decoded with '/'"
    for url in extracted.images.values():
        assert url.startswith("/api/media/imp_")


def test_real_tinhoc_docx_tools_extraction(tmp_path: Path) -> None:
    sample = SAMPLES_DIR / "ĐỀ CƯƠNG ÔN TẬP TIN HỌC 3 gui Gv co 3 muc.docx"
    assert sample.is_file(), f"Missing sample: {sample}"
    extracted = extract_docx_content(sample.read_bytes(), tmp_path / "media")
    assert len(extracted.images) >= 1
    questions, warnings = parse_tools_questions(
        extracted, subject_id="sub_tinhoc", grade_group="Lớp 3", max_questions=60
    )
    assert len(questions) >= 5, f"Expected MCQs from Tin học docx, got {len(questions)} (warnings={warnings})"
    assert all(len(q["options"]) == 4 for q in questions)


def test_real_cong_nghe_pdf_pages_1_to_3(tmp_path: Path) -> None:
    sample = SAMPLES_DIR / "NGÂN HÀNG CÔNG NGHỆ.pdf"
    assert sample.is_file(), f"Missing sample: {sample}"
    extracted = extract_pdf_content(sample.read_bytes(), tmp_path / "media", page_range="1-3")
    assert extracted.page_count == 22
    assert extracted.pages_processed == [1, 2, 3]
    questions, warnings = parse_tools_questions(
        extracted, subject_id="sub_cn", grade_group="Lớp 3", max_questions=40
    )
    assert len(questions) >= 5, f"Expected MCQs from Công nghệ pdf, got {len(questions)} (warnings={warnings})"
    # At least one question asks about "hình ảnh dưới đây" / "quan sát"
    assert any(q["needs_image"] or q["image_url"] for q in questions)


def test_smart_import_api_commit_media_and_pinned_quiz(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    sample = SAMPLES_DIR / "ĐỀ CƯƠNG ÔN TẬP TIN HỌC 3 gui Gv co 3 muc.docx"
    before_q = auth_client.get("/api/questions").json()["questions"]

    # Step 1: Analyze (preview only, must not insert into DB)
    resp = auth_client.post(
        "/api/questions/smart-import/analyze",
        files={"file": (sample.name, sample.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"mode": "tools", "max_questions": "10"},
    )
    assert resp.status_code == 200, resp.text
    analysis = resp.json()
    assert analysis["detected_grade"] == "Lớp 3"
    assert analysis["detected_subject_name"] == "Tin học"
    assert len(analysis["questions"]) >= 1
    assert len(auth_client.get("/api/questions").json()["questions"]) == len(before_q)

    # Check serving an extracted media file
    if analysis["extracted_images"]:
        sample_url = next(iter(analysis["extracted_images"].values()))
        m_resp = auth_client.get(sample_url)
        assert m_resp.status_code == 200
        assert "max-age=86400" in m_resp.headers.get("cache-control", "")

    # Path traversal blocked
    assert auth_client.get("/api/media/..%2Ftest_kidtv.db").status_code in (400, 404)

    # Step 2: Commit with quick-create subject, assign & pin for 'na'
    pack_name = "Ôn HK1 Tin học 3"
    to_save = analysis["questions"][:3]
    commit = auth_client.post(
        "/api/questions/smart-import/commit",
        json={
            "new_subject": {"name": "Tin học", "icon": "💻", "color": "#0284C7", "bg": "#E0F2FE"},
            "grade_group": "Lớp 3",
            "exam_pack": pack_name,
            "source": "import",
            "assign_child_ids": ["na"],
            "pin_exam_pack": True,
            "questions": [
                {
                    "topic": q["topic"],
                    "prompt": q["prompt"],
                    "options": q["options"],
                    "answer_index": q["answer_index"],
                    "explain": q["explain"],
                    "image_url": q["image_url"],
                }
                for q in to_save
            ],
        },
    )
    assert commit.status_code == 201, commit.text
    c_data = commit.json()
    assert c_data["saved_count"] == len(to_save)
    assert c_data["created_subject"]["name"] == "Tin học"
    assert c_data["pinned"] is True

    # Exam packs list reflects new pack
    packs_resp = auth_client.get("/api/questions/exam-packs")
    assert packs_resp.status_code == 200
    packs = packs_resp.json()["exam_packs"]
    assert any(p["exam_pack"] == pack_name and p["question_count"] == len(to_save) for p in packs)

    # TV quiz for 'na' prioritizes pinned exam pack questions
    quiz_resp = auth_client.post(
        "/api/tv/quiz/start", json={"child_id": "na", "count": 5}, headers=tv_headers
    )
    assert quiz_resp.status_code == 200, quiz_resp.text
    qs = quiz_resp.json()["questions"]
    pinned_in_quiz = [q for q in qs if q.get("exam_pack") == pack_name]
    assert len(pinned_in_quiz) == len(to_save)

    # Profile shows pin & Lớp 3 added to quiz_grades
    na_prof = next(p for p in auth_client.get("/api/profiles").json()["profiles"] if p["id"] == "na")
    assert pack_name in na_prof["pinned_exam_packs"]
    assert "Lớp 3" in na_prof["quiz_grades"]

    # Unpin works cleanly
    unpin = auth_client.patch("/api/profiles/na", json={"pinned_exam_packs": []})
    assert unpin.status_code == 200
    assert unpin.json()["pinned_exam_packs"] == []

    # Delete exam pack removes questions
    del_resp = auth_client.delete(f"/api/questions/exam-packs/{quote(pack_name)}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] == len(to_save)


def test_smart_import_ai_mode_mocked(auth_client: TestClient) -> None:
    import json

    from app.quiz.ai_providers import AiCallResult

    # Configure dummy AI key so analyze_with_ai runs via legacy fallback
    auth_client.patch(
        "/api/system/settings",
        json={"ai_provider": "gemini", "ai_model": "gemini-2.5-flash", "ai_api_key": "fake-key-123456"},
    )
    sample = SAMPLES_DIR / "ĐỀ CƯƠNG MÔN CÔNG NGHỆ 3.docx"
    fake_ai_output = [
        {
            "topic": "Công nghệ",
            "prompt": "Em hãy quan sát hình bên, thiết bị nào là đèn học?",
            "options": ["Đèn học", "Quạt điện", "Nồi cơm", "Bàn là"],
            "answer_index": 0,
            "explain": "Đèn học dùng để chiếu sáng khi học bài.",
            "tts_text": None,
            "image_ref": None,
            "needs_image": False,
            "needs_answer_review": False,
        }
    ]
    fake_res = AiCallResult(
        text=json.dumps(fake_ai_output, ensure_ascii=False),
        model_used="gemini-2.5-flash",
        input_tokens=1000,
        output_tokens=500,
        cost_usd=0.00155,
        cost_vnd=40,
    )
    with patch("app.quiz.ai_generator.call_provider_json", new=AsyncMock(return_value=fake_res)):
        resp = auth_client.post(
            "/api/questions/smart-import/analyze",
            files={"file": (sample.name, sample.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"mode": "ai", "subject_name": "Công nghệ", "grade_group": "Lớp 3", "max_questions": "5", "thinking_level": "high"},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    qs = body["questions"]
    assert len(qs) == 1
    assert qs[0]["needs_image"] is True  # "quan sát hình bên" with no image_url
    assert body["ai_usage"]["thinking_level"] == "high"
    assert body["ai_usage"]["input_tokens"] == 1000
    assert body["ai_usage"]["output_tokens"] == 500


def test_quiz_start_excludes_recent_correct_and_exclude_ids(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    pack_name = "Bộ đề chống lặp"
    questions_payload = [
        {
            "topic": "Chủ đề",
            "prompt": f"Câu hỏi chống lặp số {i}?",
            "options": ["A", "B", "C", "D"],
            "answer_index": 0,
            "explain": "",
        }
        for i in range(1, 7)
    ]
    c_resp = auth_client.post(
        "/api/questions/smart-import/commit",
        json={
            "subject_id": "geo",
            "grade_group": "Lớp 4",
            "exam_pack": pack_name,
            "source": "import",
            "assign_child_ids": ["na"],
            "pin_exam_pack": True,
            "questions": questions_payload,
        },
    )
    assert c_resp.status_code == 201, c_resp.text

    # First batch of 3 questions
    r1 = auth_client.post(
        "/api/tv/quiz/start",
        json={"child_id": "na", "count": 3},
        headers=tv_headers,
    )
    assert r1.status_code == 200
    q1 = r1.json()["questions"]
    assert len(q1) == 3
    ids_1 = [q["id"] for q in q1]
    assert len({q["prompt"] for q in q1}) == 3

    # Record first 3 as answered correctly
    auth_client.post(
        "/api/tv/quiz/complete",
        json={
            "child_id": "na",
            "grant_session": False,
            "results": [
                {"question_id": q["id"], "subject_id": q["subject_id"], "topic": q["topic"], "is_correct": True}
                for q in q1
            ],
        },
        headers=tv_headers,
    )

    # Next batch of 3 should return the OTHER 3 unseen questions first
    r2 = auth_client.post(
        "/api/tv/quiz/start",
        json={"child_id": "na", "count": 3},
        headers=tv_headers,
    )
    assert r2.status_code == 200
    q2 = r2.json()["questions"]
    ids_2 = [q["id"] for q in q2]
    assert set(ids_1).isdisjoint(set(ids_2)), f"Expected unseen questions, got overlap: {ids_1} vs {ids_2}"

    # Explicit exclude_ids skips those IDs first too
    r3 = auth_client.post(
        "/api/tv/quiz/start",
        json={"child_id": "na", "count": 3, "exclude_ids": ids_2},
        headers=tv_headers,
    )
    assert r3.status_code == 200
    ids_3 = [q["id"] for q in r3.json()["questions"]]
    assert set(ids_2).isdisjoint(set(ids_3))


def test_save_pdf_image_filters_and_normalizes(tmp_path: Path) -> None:
    import io
    from types import SimpleNamespace

    from PIL import Image, ImageDraw

    from app.quiz.exam_importer import _save_pdf_image

    media_dir = tmp_path / "media"
    seen: set[str] = set()

    def make_fake(img: Image.Image, fmt: str = "PNG"):
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        return SimpleNamespace(name=f"test.{fmt.lower()}", data=buf.getvalue(), image=img)

    # 1. Tiny icon (< 40x40) rejected
    tiny = Image.new("RGB", (24, 24), (20, 120, 220))
    ImageDraw.Draw(tiny).rectangle((4, 4, 18, 18), fill=(250, 50, 50))
    assert _save_pdf_image(media_dir, make_fake(tiny), seen) is None

    # 2. Solid-color blank rectangle rejected
    solid = Image.new("RGB", (200, 120), (255, 255, 255))
    assert _save_pdf_image(media_dir, make_fake(solid), seen) is None

    # 3. Valid CMYK image normalized to PNG/JPG
    cmyk = Image.new("CMYK", (180, 140), (0, 200, 200, 0))
    ImageDraw.Draw(cmyk).ellipse((20, 20, 160, 120), fill=(220, 40, 20, 0))
    res_cmyk = _save_pdf_image(media_dir, make_fake(cmyk, fmt="TIFF"), seen)
    assert res_cmyk is not None
    fname_cmyk, url_cmyk = res_cmyk
    assert fname_cmyk.endswith(".png")
    assert url_cmyk.startswith("/api/media/imp_")

    # 4. Duplicate of same image skipped
    assert _save_pdf_image(media_dir, make_fake(cmyk, fmt="TIFF"), seen) is None

    # 5. Valid large RGBA image downscaled & kept PNG
    big_rgba = Image.new("RGBA", (1600, 1200), (255, 255, 255, 0))
    ImageDraw.Draw(big_rgba).rectangle((100, 100, 1500, 1100), fill=(20, 140, 220, 255))
    res_big = _save_pdf_image(media_dir, make_fake(big_rgba), seen)
    assert res_big is not None
    fname_big, _ = res_big
    with Image.open(media_dir / fname_big) as saved_img:
        assert max(saved_img.size) <= 1280
        assert saved_img.mode == "RGBA"


def test_real_pdf_samples_extract_images(tmp_path: Path) -> None:
    import pytest

    if not SAMPLES_DIR.is_dir():
        pytest.skip("Sample exam directory not present")

    cn_pdf = SAMPLES_DIR / "NGÂN HÀNG CÔNG NGHỆ.pdf"
    if cn_pdf.is_file():
        extracted_cn = extract_pdf_content(cn_pdf.read_bytes(), tmp_path / "cn_media", page_range="1-10")
        assert len(extracted_cn.images) >= 1, f"Expected images from Công nghệ PDF, warnings={extracted_cn.warnings}"
        assert all("[IMAGE:img_" in extracted_cn.text for _ in [1])

    eng_pdf = SAMPLES_DIR / "READING AND WRITING REVIEW HK1 NH 26-27.pdf"
    if eng_pdf.is_file():
        extracted_eng = extract_pdf_content(eng_pdf.read_bytes(), tmp_path / "eng_media", page_range="1-10")
        assert len(extracted_eng.images) >= 1, f"Expected images from Tiếng Anh PDF, warnings={extracted_eng.warnings}"
        for url in extracted_eng.images.values():
            assert url.startswith("/api/media/imp_")
