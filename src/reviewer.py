import csv
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


DECISIONS = ("Pending", "Approved", "Rejected", "Request changes")
RULE_CHECK_COLUMNS = (
    "application_id",
    "area_id",
    "check",
    "result",
    "detail",
)


def load_jsonl_records(path, label):
    """Load JSON objects, skipping malformed lines and duplicate IDs."""
    records = []
    issues = []
    seen_ids = set()

    try:
        file = Path(path).open("rb")
    except OSError as exc:
        return records, [f"Could not open {label} file {path}: {exc}"]

    with file:
        for line_number, raw_line in enumerate(file, start=1):
            try:
                line = raw_line.decode("utf-8")
            except UnicodeDecodeError as exc:
                issues.append(
                    f"{label} line {line_number} is not valid UTF-8: {exc.reason}"
                )
                continue

            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except (json.JSONDecodeError, RecursionError) as exc:
                issues.append(
                    f"{label} line {line_number} contains invalid JSON: {exc}"
                )
                continue

            if not isinstance(record, dict):
                issues.append(
                    f"{label} line {line_number} is not a JSON object."
                )
                continue

            application_id = record.get("application_id")
            if not isinstance(application_id, str) or not application_id.strip():
                issues.append(
                    f"{label} line {line_number} has no valid application_id."
                )
                continue

            if application_id in seen_ids:
                issues.append(
                    f"{label} line {line_number} duplicates "
                    f"application_id {application_id}; kept its first record."
                )
                continue

            seen_ids.add(application_id)
            records.append(record)

    return records, issues


def load_rule_checks(path):
    """Load rule checks if their required CSV columns are available."""
    issues = []
    checks = []

    try:
        file = Path(path).open(encoding="utf-8-sig", newline="")
    except OSError as exc:
        return checks, [f"Could not open rule checks file {path}: {exc}"]

    with file:
        try:
            reader = csv.DictReader(file)
            fields = reader.fieldnames or []
            missing = set(RULE_CHECK_COLUMNS) - set(fields)
            if missing:
                return checks, [
                    "Rule checks file is missing required columns: "
                    + ", ".join(sorted(missing))
                ]

            for line_number, row in enumerate(reader, start=2):
                if not row.get("application_id") or not row.get("area_id"):
                    issues.append(
                        f"Rule checks line {line_number} is missing an "
                        "application or area ID."
                    )
                    continue
                checks.append(row)
        except (csv.Error, UnicodeDecodeError) as exc:
            issues.append(f"Could not parse rule checks file: {exc}")

    return checks, issues


def initialize_review_db(db_path):
    """Create the human-review table without changing pipeline data."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(path)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS application_reviews (
                    application_id TEXT PRIMARY KEY NOT NULL,
                    decision TEXT NOT NULL CHECK (
                        decision IN (
                            'Pending',
                            'Approved',
                            'Rejected',
                            'Request changes'
                        )
                    ),
                    edited_summary TEXT NOT NULL,
                    edited_suggested_areas TEXT NOT NULL,
                    reviewer_notes TEXT NOT NULL,
                    reviewed_at TEXT NOT NULL
                )
                """
            )


def _validate_review(
    application_id,
    decision,
    edited_summary,
    edited_suggested_areas,
    reviewer_notes,
):
    if not isinstance(application_id, str) or not application_id.strip():
        raise ValueError("A valid application_id is required.")
    if decision not in DECISIONS:
        raise ValueError("Decision must be one of the supported review statuses.")
    if not isinstance(edited_summary, str):
        raise ValueError("Edited summary must be text.")
    if not isinstance(reviewer_notes, str):
        raise ValueError("Reviewer notes must be text.")
    if not isinstance(edited_suggested_areas, list):
        raise ValueError("Suggested areas must be a list.")

    normalized_areas = []
    seen_area_ids = set()
    for item in edited_suggested_areas:
        if not isinstance(item, dict):
            raise ValueError("Each suggested area must be an object.")

        area_id = item.get("area_id")
        reason = item.get("reason")
        if not isinstance(area_id, str) or not area_id.strip():
            raise ValueError("Each suggested area needs a valid area_id.")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Each suggested area needs a reason.")
        if area_id.strip() in seen_area_ids:
            raise ValueError("Suggested area IDs must be unique.")

        normalized_areas.append({
            "area_id": area_id.strip(),
            "reason": reason.strip(),
        })
        seen_area_ids.add(area_id.strip())

    return normalized_areas


def save_review(
    db_path,
    application_id,
    decision,
    edited_summary,
    edited_suggested_areas,
    reviewer_notes,
):
    """Insert or update one human review for an application."""
    suggested_areas = _validate_review(
        application_id,
        decision,
        edited_summary,
        edited_suggested_areas,
        reviewer_notes,
    )
    reviewed_at = datetime.now(timezone.utc).isoformat()

    initialize_review_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        with connection:
            connection.execute(
                """
                INSERT INTO application_reviews (
                    application_id,
                    decision,
                    edited_summary,
                    edited_suggested_areas,
                    reviewer_notes,
                    reviewed_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(application_id) DO UPDATE SET
                    decision = excluded.decision,
                    edited_summary = excluded.edited_summary,
                    edited_suggested_areas = excluded.edited_suggested_areas,
                    reviewer_notes = excluded.reviewer_notes,
                    reviewed_at = excluded.reviewed_at
                """,
                (
                    application_id,
                    decision,
                    edited_summary,
                    json.dumps(suggested_areas, ensure_ascii=False),
                    reviewer_notes,
                    reviewed_at,
                ),
            )

    return get_review(db_path, application_id)


def get_reviews(db_path):
    """Return all saved reviews keyed by application ID."""
    initialize_review_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        rows = connection.execute(
            """
            SELECT application_id, decision, edited_summary,
                   edited_suggested_areas, reviewer_notes, reviewed_at
            FROM application_reviews
            """
        ).fetchall()

    reviews = {}
    for application_id, decision, summary, areas_json, notes, reviewed_at in rows:
        try:
            suggested_areas = json.loads(areas_json)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Stored suggested areas are invalid for {application_id}."
            ) from exc

        reviews[application_id] = {
            "application_id": application_id,
            "decision": decision,
            "edited_summary": summary,
            "edited_suggested_areas": suggested_areas,
            "reviewer_notes": notes,
            "reviewed_at": reviewed_at,
        }

    return reviews


def get_review(db_path, application_id):
    """Return one saved review, or None when no review exists yet."""
    return get_reviews(db_path).get(application_id)