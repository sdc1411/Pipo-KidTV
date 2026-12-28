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
    assert done.json()["stars_earned"] == 5
    assert done.json()["streak"] == 1

    summary = auth_client.get("/api/analytics/summary?days=7").json()
    assert summary["total_attempts"] == 3
    assert summary["total_correct"] == 1
    assert summary["weakest_topics"][0]["topic"] == "Thứ tự phép tính"
    assert summary["weakest_topics"][0]["wrong"] == 2
