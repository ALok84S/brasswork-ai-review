
import argparse
import csv
import json
import sys
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

from src.rules import run_rule_checks
from src.llm_service import generate_draft


REJECTED_COLUMNS = [
    "line_number", "application_id", "reason"
]

SUPERSEDED_COLUMNS = [
    "application_id", "replaced_by"
]

RULE_COLUMNS = [
    "application_id", "area_id", "check", "result", "detail"
]


def read_jsonl(path):
    """Read valid JSON objects while retaining invalid line details."""
    records = []
    rejected = []

    with open(path, "rb") as file:
        for line_number, raw_line in enumerate(file, start=1):
            try:
                line = raw_line.decode("utf-8")
            except UnicodeDecodeError as exc:
                rejected.append({
                    "line_number": line_number,
                    "application_id": "",
                    "reason": f"Invalid UTF-8: {exc.reason}"
                })
                continue

            if not line.strip():
                rejected.append({
                    "line_number": line_number,
                    "application_id": "",
                    "reason": "Empty line"
                })
                continue

            try:
                record = json.loads(line)

                if not isinstance(record, dict):
                    raise ValueError("Line must contain a JSON object")

                records.append((line_number, record))

            except RecursionError:
                rejected.append({
                    "line_number": line_number,
                    "application_id": "",
                    "reason": "JSON nesting exceeds parser limit"
                })
            except (json.JSONDecodeError, ValueError) as exc:
                rejected.append({
                    "line_number": line_number,
                    "application_id": "",
                    "reason": str(exc)
                })

    return records, rejected


def validate_application(app):
    """Validate the required application fields."""
    application_id = app.get("application_id")
    if not isinstance(application_id, str) or not application_id.strip():
        return "Missing application_id"

    applicant = app.get("applicant")

    if not isinstance(applicant, dict):
        return "Missing or invalid applicant object"

    name = applicant.get("name")
    if not isinstance(name, str) or not name.strip():
        return "Missing applicant name"

    email = applicant.get("email")
    phone = applicant.get("phone")

    if not any(
        isinstance(value, str) and value.strip()
        for value in (email, phone)
    ):
        return "Applicant must provide email or phone"

    requested = app.get("requested_areas")

    if not isinstance(requested, list) or not requested:
        return "At least one requested area is required"

    if not all(isinstance(area, str) and area.strip()
               for area in requested):
        return "Invalid requested_areas"

    try:
        submission_time(app)
    except (ValueError, KeyError, TypeError):
        return "Missing or invalid submitted_at"

    return None


def identity_keys(app):
    """Use normalized email and phone to link repeat applications."""
    applicant = app.get("applicant") or {}

    email = str(applicant.get("email") or "").strip().lower()
    phone = "".join(
        ch for ch in str(applicant.get("phone") or "")
        if ch.isdigit()
    )

    keys = []

    if email:
        keys.append("email:" + email)

    if phone:
        keys.append("phone:" + phone)

    return keys


def submission_time(app):
    value = app["submitted_at"]
    if not isinstance(value, str):
        raise ValueError("submitted_at must be a string")

    if value.endswith("Z"):
        value = value[:-1] + "+00:00"

    submitted_at = datetime.fromisoformat(value)
    if submitted_at.tzinfo is None or submitted_at.utcoffset() is None:
        raise ValueError("submitted_at must include a timezone offset")
    return submitted_at


def find_current_applications(records):
    """
    Group applications sharing email or phone.
    Keep the latest submission in each group.
    """
    unique_records = []
    seen_records = set()

    for item in records:
        signature = json.dumps(item[1], sort_keys=True)
        if signature in seen_records:
            continue
        seen_records.add(signature)
        unique_records.append(item)

    records = unique_records
    parent = list(range(len(records)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    seen = {}

    for i, (_, app) in enumerate(records):
        for key in identity_keys(app):
            if key in seen:
                union(i, seen[key])
            else:
                seen[key] = i

    groups = {}

    for i, item in enumerate(records):
        root = find(i)
        groups.setdefault(root, []).append(item)

    current = []
    superseded = []

    for group in groups.values():
        latest = max(
            group,
            key=lambda item: submission_time(item[1])
        )

        current.append(latest)

        for item in group:
            if item is not latest:
                if (
                    item[1]["application_id"]
                    == latest[1]["application_id"]
                ):
                    continue
                superseded.append({
                    "application_id": item[1]["application_id"],
                    "replaced_by": latest[1]["application_id"]
                })

    current.sort(key=lambda item: item[0])

    return current, superseded


def write_csv(path, columns, rows):
    """Always create CSV, even when rows is empty."""
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=columns,
            extrasaction="ignore"
        )

        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as file:
        for row in rows:
            file.write(
                json.dumps(row, ensure_ascii=False) + "\n"
            )


def run_pipeline(input_dir, output_dir, offline=False):
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)

    applications_file = input_dir / "applications.jsonl"
    areas_file = input_dir / "areas.json"

    if not applications_file.exists():
        raise FileNotFoundError(applications_file)

    if not areas_file.exists():
        raise FileNotFoundError(areas_file)

    with open(areas_file, encoding="utf-8") as file:
        areas_data = json.load(file)

    records, rejected = read_jsonl(applications_file)

    valid_records = []

    for line_number, app in records:
        reason = validate_application(app)

        if reason:
            rejected.append({
                "line_number": line_number,
                "application_id": app.get("application_id", ""),
                "reason": reason
            })
        else:
            valid_records.append((line_number, app))

    current, superseded = find_current_applications(
        valid_records
    )

    all_rule_checks = []
    all_drafts = []

    for _, application in current:
        rule_checks = run_rule_checks(application, areas_data)

        all_rule_checks.extend(rule_checks)

        draft = generate_draft(
            application,
            rule_checks,
            offline=offline
        )

        all_drafts.append(draft)

        print(
            f"Processed {application['application_id']} "
            f"({draft['drafted_by']})"
        )

    # Write all required output files.
    write_csv(
        output_dir / "rejected.csv",
        REJECTED_COLUMNS,
        rejected
    )

    write_csv(
        output_dir / "superseded.csv",
        SUPERSEDED_COLUMNS,
        superseded
    )

    write_csv(
        output_dir / "rule_checks.csv",
        RULE_COLUMNS,
        all_rule_checks
    )

    write_jsonl(
        output_dir / "drafts.jsonl",
        all_drafts
    )

    print("\nPipeline completed successfully.")
    print(f"Valid submissions: {len(valid_records)}")
    print(f"Current applications: {len(current)}")
    print(f"Superseded applications: {len(superseded)}")
    print(f"Rejected applications: {len(rejected)}")
    print(f"Rule checks: {len(all_rule_checks)}")
    print(f"Drafts generated: {len(all_drafts)}")
    print(f"Output directory: {output_dir.resolve()}")


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Brasswork application processing pipeline"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Input data folder"
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Output folder"
    )

    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run without any network calls"
    )

    args = parser.parse_args()

    try:
        run_pipeline(
            args.input,
            args.output,
            offline=args.offline
        )
    except Exception as exc:
        print(f"Pipeline failed: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
