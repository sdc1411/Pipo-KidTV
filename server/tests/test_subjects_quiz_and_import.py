from __future__ import annotations

import random

from fastapi.testclient import TestClient

from app.quiz.grades import ALL_GRADES
from app.quiz.math_generator import generate_math_question


def test_math_generator_validity_all_9_grades() -> None:
    rng = random.Random(42)
    for grade in ALL_GRADES:
        for _ in range(15):
            q = generate_math_question(grade, rng)
            assert q["subject_id"] == "math"
            assert q["grade_group"] == grade
            assert len(q["options"]) == 4
            assert len(set(q["options"])) == 4, f"Duplicate options in {q}"
            assert 0 <= q["answer_index"] <= 3
            assert q["prompt"]
            assert q["explain"]


def test_multi_grade_assignment_for_profile(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    # Default Bé Na is Lớp 4 -> quiz pack only contains Lớp 4 questions
    auth_client.patch("/api/profiles/na", json={"grade": "Lớp 3", "quiz_grades": ["Lớp 3"]})
    pack_only_3 = auth_client.post("/api/tv/quiz/start", headers=tv_headers, json={"child_id": "na", "count": 5})
    assert pack_only_3.status_code == 200
    assert {q["grade_group"] for q in pack_only_3.json()["questions"]} == {"Lớp 3"}

    # Assign additional lower/higher grades (Lớp 2, Lớp 3, Lớp 4)
    upd = auth_client.patch("/api/profiles/na", json={"quiz_grades": ["Lớp 2", "Lớp 3", "Lớp 4"]})
    assert upd.status_code == 200
    assert upd.json()["quiz_grades"] == ["Lớp 2", "Lớp 3", "Lớp 4"]

    pack_multi = auth_client.post("/api/tv/quiz/start", headers=tv_headers, json={"child_id": "na", "count": 10})
    assert pack_multi.status_code == 200
    returned_grades = {q["grade_group"] for q in pack_multi.json()["questions"]}
    assert returned_grades.issubset({"Lớp 2", "Lớp 3", "Lớp 4"})


def test_dynamic_subject_weights_and_quiz_pack(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    assert auth_client.delete("/api/subjects/math").status_code == 400

    sub = auth_client.post(
        "/api/subjects",
        json={"name": "Khoa học", "icon": "🔬", "color": "#8B5CF6", "bg": "#EDE9FE", "tts_enabled": False},
    )
    assert sub.status_code == 201
    sci_id = sub.json()["id"]

    q = auth_client.post(
        "/api/questions",
        json={
            "subject_id": sci_id,
            "grade_group": "Lớp 4",
            "topic": "Nước & Không khí",
            "prompt": "Nước sôi ở nhiệt độ bao nhiêu độ C ở điều kiện thường?",
            "options": ["100°C", "90°C", "80°C", "120°C"],
            "answer_index": 0,
            "explain": "Nước sôi ở 100°C.",
        },
    )
    assert q.status_code == 201

    auth_client.patch("/api/profiles/na", json={"subject_weights": {sci_id: 100}})
    pack = auth_client.post("/api/tv/quiz/start", headers=tv_headers, json={"child_id": "na", "count": 1})
    assert pack.status_code == 200
    assert pack.json()["questions"][0]["subject_id"] == sci_id

    assert auth_client.delete(f"/api/subjects/{sci_id}").status_code == 200


def test_import_csv_json_and_analytics(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    csv_data = "\ufeffMonHoc,Lop,ChuDe,CauHoi,A,B,C,D,DapAnDung,GiaiThich\n"
    csv_data += "geo,Lớp 4,Biển đảo,Tỉnh nào có đảo Phú Quốc?,Kiên Giang,Khánh Hòa,Đà Nẵng,Cà Mau,A,Phú Quốc thuộc Kiên Giang.\n"
    res_csv = auth_client.post("/api/questions/import", json={"content": csv_data, "format": "csv"})
    assert res_csv.status_code == 200
    assert res_csv.json()["inserted"] == 1

    json_data = """[
      {"subject_id": "hist", "grade_group": "Lớp 8", "topic": "Nhà Trần", "prompt": "Hội nghị Diên Hồng diễn ra dưới thời nhà nào?", "options": ["Nhà Lý", "Nhà Trần", "Nhà Lê", "Nhà Nguyễn"], "answer_index": 1, "explain": "Thời nhà Trần."}
    ]"""
    res_json = auth_client.post("/api/questions/import", json={"content": json_data, "format": "json"})
    assert res_json.status_code == 200
    assert res_json.json()["inserted"] == 1

    done = auth_client.post(
        "/api/tv/quiz/complete",
        headers=tv_headers,
        json={
            "child_id": "na",
            "results": [
                {"question_id": "q1", "subject_id": "math", "topic": "Thứ tự phép tính", "is_correct": False},
                {"question_id": "q2", "subject_id": "math", "topic": "Thứ tự phép tính", "is_correct": False},
                {"question_id": "q3", "subject_id": "eng", "topic": "Từ vựng", "is_correct": True},
            ],
        },
    )
    assert done.status_code == 200
    assert done.json()["stars_earned"] == 3
    assert done.json()["streak"] == 1

    summary = auth_client.get("/api/analytics/summary?days=7").json()
    assert summary["total_attempts"] == 3
    assert summary["total_correct"] == 1
    assert summary["weakest_topics"][0]["topic"] == "Thứ tự phép tính"
    assert summary["weakest_topics"][0]["wrong"] == 2


def test_questions_bulk_actions_and_export(auth_client: TestClient) -> None:
    # Empty ids rejected by schema validation
    assert auth_client.post("/api/questions/bulk", json={"ids": [], "action": "delete"}).status_code == 422

    created_ids = []
    for i in range(3):
        r = auth_client.post(
            "/api/questions",
            json={
                "subject_id": "geo",
                "grade_group": "Lớp 4",
                "topic": "Xuất nhập thử",
                "prompt": f"Câu hỏi kiểm thử xuất CSV số {i}?",
                "options": ["Đáp án 1", "Đáp án 2", "Đáp án 3", "Đáp án 4"],
                "answer_index": i % 4,
                "explain": f"Giải thích số {i}",
                "exam_pack": "Gói xuất thử",
            },
        )
        assert r.status_code == 201
        created_ids.append(r.json()["id"])

    # Bulk disable -> enable
    dis = auth_client.post(
        "/api/questions/bulk", json={"ids": created_ids[:2], "action": "disable"}
    )
    assert dis.status_code == 200
    assert dis.json() == {"ok": True, "action": "disable", "affected": 2}
    disabled_list = auth_client.get(
        "/api/questions", params={"exam_pack": "Gói xuất thử", "enabled": "false"}
    ).json()
    assert disabled_list["total"] == 2

    ena = auth_client.post(
        "/api/questions/bulk", json={"ids": created_ids[:2], "action": "enable"}
    )
    assert ena.status_code == 200
    assert ena.json()["affected"] == 2

    # Export CSV (UTF-8 BOM, filtered, re-importable)
    exp_csv = auth_client.get(
        "/api/questions/export",
        params={"format": "csv", "subject_id": "geo", "grade_group": "Lớp 4", "exam_pack": "Gói xuất thử"},
    )
    assert exp_csv.status_code == 200
    assert "attachment;" in exp_csv.headers.get("content-disposition", "")
    assert exp_csv.content.startswith(b"\xef\xbb\xbf")
    csv_text = exp_csv.content.decode("utf-8")
    assert "Câu hỏi kiểm thử xuất CSV số 0?" in csv_text
    assert ",A,Giải thích số 0" in csv_text
    assert ",B,Giải thích số 1" in csv_text

    # Re-import CSV cleanly
    reimp = auth_client.post("/api/questions/import", json={"content": csv_text, "format": "csv"})
    assert reimp.status_code == 200
    assert reimp.json()["inserted"] == 3

    # Export JSON
    exp_json = auth_client.get(
        "/api/questions/export",
        params={"format": "json", "exam_pack": "Gói xuất thử"},
    )
    assert exp_json.status_code == 200
    jdata = exp_json.json()
    assert jdata["count"] == 3
    assert len(jdata["questions"]) == 3

    # Bulk delete original 3
    dele = auth_client.post(
        "/api/questions/bulk", json={"ids": created_ids, "action": "delete"}
    )
    assert dele.status_code == 200
    assert dele.json() == {"ok": True, "action": "delete", "affected": 3}
    assert auth_client.get("/api/questions", params={"exam_pack": "Gói xuất thử"}).json()["total"] == 0


def test_reclassify_exam_pack_and_bulk_questions(auth_client: TestClient) -> None:
    q1 = auth_client.post(
        "/api/questions",
        json={
            "subject_id": "math",
            "grade_group": "Lớp 4",
            "topic": "Hình học",
            "prompt": "Câu đề lớp 3 bị xếp nhầm lớp 4 số 1?",
            "options": ["A1", "B1", "C1", "D1"],
            "answer_index": 0,
            "explain": "Giải thích",
            "exam_pack": "Đề toán lớp 3 nhầm",
        },
    ).json()
    q2 = auth_client.post(
        "/api/questions",
        json={
            "subject_id": "math",
            "grade_group": "Lớp 4",
            "topic": "Hình học",
            "prompt": "Câu đề lớp 3 bị xếp nhầm lớp 4 số 2?",
            "options": ["A2", "B2", "C2", "D2"],
            "answer_index": 1,
            "explain": "Giải thích",
            "exam_pack": "Đề toán lớp 3 nhầm",
        },
    ).json()

    # Pin the pack on Bé Na to ensure rename keeps pin updated
    auth_client.patch("/api/profiles/na", json={"pinned_exam_packs": ["Đề toán lớp 3 nhầm"]})

    # Reclassify single question answer & trim options
    p_single = auth_client.patch(
        f"/api/questions/{q1['id']}",
        json={"answer_index": 2, "options": [" A1 ", "B1", "C1", "D1"]},
    )
    assert p_single.status_code == 200
    assert p_single.json()["answer_index"] == 2
    assert p_single.json()["options"][0] == "A1"

    # Rename + reclassify whole exam pack to Lớp 3 & subject geo
    p_pack = auth_client.patch(
        "/api/questions/exam-packs/Đề toán lớp 3 nhầm",
        json={"grade_group": "Lớp 3", "subject_id": "geo", "new_name": "Đề đã sửa lớp 3"},
    )
    assert p_pack.status_code == 200
    assert p_pack.json() == {"ok": True, "exam_pack": "Đề đã sửa lớp 3", "updated": 2}
    moved = auth_client.get(
        "/api/questions", params={"exam_pack": "Đề đã sửa lớp 3", "grade_group": "Lớp 3", "subject_id": "geo"}
    ).json()
    assert moved["total"] == 2
    na_pins = auth_client.get("/api/profiles").json()["profiles"][0]["pinned_exam_packs"]
    assert "Đề đã sửa lớp 3" in na_pins
    assert "Đề toán lớp 3 nhầm" not in na_pins

    # Bulk reclassify back to Lớp 5 & math
    b_reclass = auth_client.post(
        "/api/questions/bulk",
        json={"ids": [q1["id"], q2["id"]], "action": "reclassify", "grade_group": "Lớp 5", "subject_id": "math"},
    )
    assert b_reclass.status_code == 200
    assert b_reclass.json() == {"ok": True, "action": "reclassify", "affected": 2}
    assert (
        auth_client.get(
            "/api/questions", params={"exam_pack": "Đề đã sửa lớp 3", "grade_group": "Lớp 5", "subject_id": "math"}
        ).json()["total"]
        == 2
    )


def test_quiz_start_excludes_recent_ids_even_with_pinned_exam_pack(
    auth_client: TestClient, tv_headers: dict[str, str]
) -> None:
    for i in range(6):
        auth_client.post(
            "/api/questions",
            json={
                "subject_id": "math",
                "grade_group": "Lớp 4",
                "topic": "Ghim test",
                "prompt": f"Câu ghim chống lặp số {i}?",
                "options": ["1", "2", "3", "4"],
                "answer_index": 0,
                "explain": "OK",
                "exam_pack": "Bộ đề ghim 6 câu",
            },
        )
    auth_client.patch("/api/profiles/na", json={"pinned_exam_packs": ["Bộ đề ghim 6 câu"]})

    first = auth_client.post(
        "/api/tv/quiz/start", headers=tv_headers, json={"child_id": "na", "count": 3}
    ).json()["questions"]
    first_ids = [q["id"] for q in first]

    second = auth_client.post(
        "/api/tv/quiz/start",
        headers=tv_headers,
        json={"child_id": "na", "count": 3, "exclude_ids": first_ids},
    ).json()["questions"]
    second_ids = [q["id"] for q in second]
    assert set(first_ids).isdisjoint(set(second_ids))
