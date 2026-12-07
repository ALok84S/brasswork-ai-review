import json
from datetime import date
from pathlib import Path

from src.rules import (
    check_age_and_guardian,
    check_availability,
    check_induction,
    run_rule_checks,
)


ROOT = Path(__file__).resolve().parents[1]
AREAS = json.loads((ROOT / "data" / "areas.json").read_text(encoding="utf-8"))
AS_OF = date.fromisoformat(AREAS["as_of"])


def test_all_requested_areas_get_the_defined_checks():
    requested = [area["area_id"] for area in AREAS["areas"]] + ["UNKNOWN"]
    application = {
        "application_id": "APP-1",
        "requested_areas": requested,
        "applicant": {"date_of_birth": "1990-01-01"},
        "availability": {
            "timezone": "Asia/Kolkata",
            "windows": [{"day": "Wed", "from": "17:00", "to": "20:00"}],
        },
        "inductions": [],
    }

    checks = run_rule_checks(application, AREAS)
    by_area = {}
    for row in checks:
        by_area.setdefault(row["area_id"], []).append(row)

    for area in AREAS["areas"]:
        expected = (
            ["area_open"]
            if area["status"] == "closed"
            else ["area_open", "age", "induction", "availability"]
        )
        assert [row["check"] for row in by_area[area["area_id"]]] == expected

    assert by_area["LASER"][0]["result"] == "fail"
    assert by_area["UNKNOWN"] == [
        {
            "application_id": "APP-1",
            "area_id": "UNKNOWN",
            "check": "area_open",
            "result": "unclear",
            "detail": "Unknown area ID",
        }
    ]


def test_age_is_calculated_on_the_configured_reference_date():
    area = {"min_age": 16, "guardian_below": 18}
    application = {"applicant": {"date_of_birth": "2010-12-02"}}

    result, detail = check_age_and_guardian(application, area, AS_OF)

    assert result == "fail"
    assert detail == "Applicant is 15; minimum age is 16"


def test_induction_is_valid_on_the_twelve_month_boundary_only():
    area = {"induction": "IND-TEST"}

    valid, _ = check_induction(
        {"inductions": [{"induction": "IND-TEST", "completed_on": "2025-12-01"}]},
        area,
        AS_OF,
    )
    expired, _ = check_induction(
        {"inductions": [{"induction": "IND-TEST", "completed_on": "2025-11-30"}]},
        area,
        AS_OF,
    )
    future, _ = check_induction(
        {"inductions": [{"induction": "IND-TEST", "completed_on": "2026-12-02"}]},
        area,
        AS_OF,
    )

    assert valid == "pass"
    assert expired == "fail"
    assert future == "fail"


def test_availability_overlap_uses_both_timezones_and_sixty_minute_threshold():
    area = {"open_slots": [["Wed", "17:00", "20:00"]]}

    def result(start, end):
        return check_availability(
            {
                "availability": {
                    "timezone": "Europe/London",
                    "windows": [{"day": "Wed", "from": start, "to": end}],
                }
            },
            area,
            AS_OF,
            "Asia/Kolkata",
        )[0]

    assert result("11:30", "12:30") == "pass"
    assert result("11:31", "12:30") == "fail"


def test_availability_overlap_handles_different_local_weekdays():
    result, _ = check_availability(
        {
            "availability": {
                "timezone": "America/Los_Angeles",
                "windows": [{"day": "Tue", "from": "21:30", "to": "22:30"}],
            }
        },
        {"open_slots": [["Wed", "10:00", "12:00"]]},
        AS_OF,
        "Asia/Kolkata",
    )

    assert result == "pass"


def test_invalid_availability_shape_is_unclear_not_a_pipeline_error():
    result, _ = check_availability(
        {"availability": ["invalid"]},
        {"open_slots": []},
        AS_OF,
        "Asia/Kolkata",
    )

    assert result == "unclear"