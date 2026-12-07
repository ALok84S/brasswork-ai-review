import json
import sqlite3
from datetime import datetime

import pytest

from src.reviewer import (
    get_review,
    load_jsonl_records,
    load_rule_checks,
    save_review,
)


def test_saving_and_retrieving_a_review(tmp_path):
    database = tmp_path / "reviews.sqlite3"
    suggestions = [{"area_id": "WOOD", "reason": "Matches the project."}]

    saved = save_review(
        database,
        "APP-1",
        "Pending",
        "Reviewer-edited summary.",
        suggestions,
        "Check induction before booking.",
    )

    assert get_review(database, "APP-1") == saved
    assert saved["decision"] == "Pending"
    assert saved["edited_summary"] == "Reviewer-edited summary."
    assert saved["edited_suggested_areas"] == suggestions
    assert saved["reviewer_notes"] == "Check induction before booking."
    assert datetime.fromisoformat(saved["reviewed_at"]).utcoffset() is not None


def test_saving_again_updates_the_existing_application_review(tmp_path):
    database = tmp_path / "reviews.sqlite3"
    save_review(database, "APP-1", "Pending", "First summary.", [], "First note.")

    updated = save_review(
        database,
        "APP-1",
        "Request changes",
        "Updated summary.",
        [{"area_id": "ELEC", "reason": "Please confirm fit."}],
        "Ask for a revised project description.",
    )

    assert updated["decision"] == "Request changes"
    assert updated["edited_summary"] == "Updated summary."
    assert updated["reviewer_notes"] == "Ask for a revised project description."
    with sqlite3.connect(database) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM application_reviews"
        ).fetchone()[0]
    assert count == 1


def test_invalid_decisions_and_suggested_areas_are_rejected(tmp_path):
    database = tmp_path / "reviews.sqlite3"

    with pytest.raises(ValueError, match="Decision"):
        save_review(database, "APP-1", "Auto-approved", "", [], "")

    with pytest.raises(ValueError, match="area_id"):
        save_review(
            database,
            "APP-1",
            "Pending",
            "",
            [{"area_id": "", "reason": "Missing area ID."}],
            "",
        )

    assert get_review(database, "APP-1") is None


def test_jsonl_loader_skips_malformed_and_duplicate_records(tmp_path):
    path = tmp_path / "drafts.jsonl"
    first = {"application_id": "APP-1", "summary": "First record"}
    duplicate = {"application_id": "APP-1", "summary": "Duplicate"}
    path.write_text(
        json.dumps(first)
        + "\n"
        + "{malformed\n"
        + "[]\n"
        + json.dumps(duplicate)
        + "\n",
        encoding="utf-8",
    )

    records, issues = load_jsonl_records(path, "Drafts")

    assert records == [first]
    assert len(issues) == 3
    assert any("invalid JSON" in issue for issue in issues)
    assert any("not a JSON object" in issue for issue in issues)
    assert any("duplicates application_id" in issue for issue in issues)


def test_jsonl_loader_reports_a_missing_file(tmp_path):
    records, issues = load_jsonl_records(tmp_path / "missing.jsonl", "Drafts")

    assert records == []
    assert len(issues) == 1
    assert "Could not open Drafts file" in issues[0]


def test_rule_loader_reports_missing_files_and_columns(tmp_path):
    checks, issues = load_rule_checks(tmp_path / "missing.csv")
    assert checks == []
    assert "Could not open rule checks file" in issues[0]

    malformed = tmp_path / "rule_checks.csv"
    malformed.write_text("application_id,area_id\nAPP-1,WOOD\n", encoding="utf-8")
    checks, issues = load_rule_checks(malformed)

    assert checks == []
    assert "missing required columns" in issues[0]
