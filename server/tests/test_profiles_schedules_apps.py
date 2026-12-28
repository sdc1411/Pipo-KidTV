from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from app.timeutil import get_tz, is_in_blocked_schedule


def test_overnight_blocked_schedule_logic() -> None:
    tz = get_tz("Asia/Ho_Chi_Minh")
    # Monday 22:30 -> inside 21:00..07:00
    mon_night = datetime(2026, 12, 28, 22, 30, tzinfo=tz)
    assert mon_night.weekday() == 0
    assert is_in_blocked_schedule(mon_night, "21:00", "07:00", days_mask=1) is True
    # Tuesday 06:15 -> still inside Monday's overnight window
    tue_early = datetime(2026, 12, 29, 6, 15, tzinfo=tz)
    assert is_in_blocked_schedule(tue_early, "21:00", "07:00", days_mask=1) is True
    assert is_in_blocked_schedule(tue_early, "21:00", "07:00", days_mask=2) is False
    # Tuesday 07:00 -> outside
    tue_wake = datetime(2026, 12, 29, 7, 0, tzinfo=tz)
    assert is_in_blocked_schedule(tue_wake, "21:00", "07:00", days_mask=127) is False
    # Daytime window 19:00..20:30
    mon_study = datetime(2026, 12, 28, 19, 45, tzinfo=tz)
    assert is_in_blocked_schedule(mon_study, "19:00", "20:30", days_mask=31) is True
    assert is_in_blocked_schedule(mon_study, "19:00", "20:30", days_mask=96) is False


def test_profiles_crud_schedules_and_apps(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    profs = auth_client.get("/api/profiles").json()["profiles"]
    assert len(profs) == 2
    assert {p["id"] for p in profs} == {"na", "minh"}

    # Create new child profile
    created = auth_client.post(
        "/api/profiles",
        json={"name": "Bé Bông", "grade": "Lớp 1", "unlock_mode": "session", "questions_to_unlock": 3},
    )
    assert created.status_code == 201
    kid_id = created.json()["id"]
    assert created.json()["grade_group"] == "Lớp 1"
    assert created.json()["quiz_grades"] == ["Lớp 1"]

    # Update profile parameters
    patched = auth_client.patch(
        f"/api/profiles/{kid_id}",
        json={
            "weekday_limit_min": 45,
            "weekend_limit_min": 90,
            "child_pin_enabled": True,
            "child_pin": "2468",
            "subject_weights": {"math": 60, "eng": 40},
        },
    )
    assert patched.status_code == 200
    assert patched.json()["weekday_limit_min"] == 45
    assert patched.json()["subject_weights"]["math"] == 60

    # Verify child PIN
    assert auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "0000", "child_id": kid_id}).json()["ok"] is False
    assert auth_client.post("/api/tv/verify-pin", headers=tv_headers, json={"pin": "2468", "child_id": kid_id}).json()["ok"] is True

    # Add & toggle blocked schedule
    sched = auth_client.post(
        f"/api/profiles/{kid_id}/schedules",
        json={"label": "Ngủ trưa", "start_hhmm": "12:30", "end_hhmm": "13:45", "days_mask": 127},
    )
    assert sched.status_code == 201
    sid = sched.json()["id"]
    toggled = auth_client.patch(f"/api/profiles/schedules/{sid}", json={"enabled": False})
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False
    assert auth_client.delete(f"/api/profiles/schedules/{sid}").status_code == 200

    # Sync TV apps and ensure locked system apps cannot be enabled
    sync = auth_client.post(
        "/api/tv/apps/sync",
        headers=tv_headers,
        json={"apps": [{"package_name": "com.example.kidsapp", "label": "Kids App"}]},
    )
    assert sync.status_code == 200
    assert auth_client.put(f"/api/profiles/{kid_id}/apps/com.android.settings", json={"allowed": True}).status_code == 400
    assert auth_client.put(f"/api/profiles/{kid_id}/apps/com.example.kidsapp", json={"allowed": False}).status_code == 200

    # Delete created profile
    assert auth_client.delete(f"/api/profiles/{kid_id}").status_code == 200


def test_redeem_stars_reward(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    # Complete enough correct answers to earn >= 50 stars (10 correct * 5 = 50)
    results = [{"question_id": f"q{i}", "subject_id": "math", "topic": "Tìm x", "is_correct": True} for i in range(10)]
    done = auth_client.post("/api/tv/quiz/complete", headers=tv_headers, json={"child_id": "na", "results": results})
    assert done.status_code == 200
    assert done.json()["total_stars"] == 50

    redeem = auth_client.post("/api/profiles/na/redeem-stars")
    assert redeem.status_code == 200
    assert redeem.json()["remaining_stars"] == 0
    assert redeem.json()["bonus_minutes_granted"] == 15

    # Redeem again should fail due to insufficient stars
    assert auth_client.post("/api/profiles/na/redeem-stars").status_code == 400


def test_require_quiz_to_unlock_toggle(auth_client: TestClient, tv_headers: dict[str, str]) -> None:
    profs = auth_client.get("/api/profiles").json()["profiles"]
    na = next(p for p in profs if p["id"] == "na")
    assert na["require_quiz_to_unlock"] is True

    # While quiz is required, direct unlock is rejected
    denied = auth_client.post("/api/tv/unlock-direct", headers=tv_headers, json={"child_id": "na"})
    assert denied.status_code == 400

    # Turn off quiz requirement for Bé Na
    upd = auth_client.patch("/api/profiles/na", json={"require_quiz_to_unlock": False})
    assert upd.status_code == 200
    assert upd.json()["require_quiz_to_unlock"] is False

    # Direct unlock now succeeds and grants session time
    ok = auth_client.post("/api/tv/unlock-direct", headers=tv_headers, json={"child_id": "na"})
    assert ok.status_code == 200
    assert ok.json()["granted_seconds"] > 0
    assert ok.json()["out_of_quota"] is False
