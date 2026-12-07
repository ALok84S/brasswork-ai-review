import csv
import json

import pytest
import requests

from src.llm_service import ALLOWED_TAGS, generate_draft, infer_tags
from src.pipeline import (
    find_current_applications,
    read_jsonl,
    run_pipeline,
    validate_application,
)


def application(application_id="APP-1", **overrides):
    record = {
        "application_id": application_id,
        "submitted_at": "2026-11-01T10:00:00+05:30",
        "applicant": {
            "name": "Alex Example",
            "email": "alex@example.test",
            "phone": "",
            "date_of_birth": "1990-01-01",
        },
        "requested_areas": ["OPEN"],
        "availability": {
            "timezone": "Asia/Kolkata",
            "windows": [{"day": "Wed", "from": "17:00", "to": "19:00"}],
        },
        "experience": "I make things.",
        "project_idea": "A small project.",
        "inductions": [],
    }
    record.update(overrides)
    return record


def test_read_jsonl_rejects_bad_json_non_objects_and_blank_lines(tmp_path):
    path = tmp_path / "applications.jsonl"
    path.write_text(
        '{"application_id":"APP-1"}\n'
        '{"application_id":\n'
        '[]\n'
        '\n',
        encoding="utf-8",
    )

    records, rejected = read_jsonl(path)

    assert records == [(1, {"application_id": "APP-1"})]
    assert [row["line_number"] for row in rejected] == [2, 3, 4]
    assert "Expecting value" in rejected[0]["reason"]
    assert [row["reason"] for row in rejected[1:]] == [
        "Line must contain a JSON object",
        "Empty line",
    ]


def test_read_jsonl_rejects_invalid_utf8_without_stopping(tmp_path):
    path = tmp_path / "applications.jsonl"
    path.write_bytes(b'{"application_id":"APP-1"}\n\xff\n{"application_id":"APP-2"}\n')

    records, rejected = read_jsonl(path)

    assert [line for line, _ in records] == [1, 3]
    assert rejected[0]["line_number"] == 2
    assert "UTF-8" in rejected[0]["reason"]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"application_id": ""}, "Missing application_id"),
        ({"application_id": 12}, "Missing application_id"),
        ({"applicant": None}, "Missing or invalid applicant object"),
        (
            {"applicant": {"name": " ", "email": "a@b.test"}},
            "Missing applicant name",
        ),
        (
            {"applicant": {"name": "Alex", "email": "", "phone": ""}},
            "Applicant must provide email or phone",
        ),
        ({"requested_areas": []}, "At least one requested area is required"),
        ({"requested_areas": [" "]}, "Invalid requested_areas"),
        ({"submitted_at": "not-a-date"}, "Missing or invalid submitted_at"),
        (
            {"submitted_at": "2026-11-01T10:00:00"},
            "Missing or invalid submitted_at",
        ),
    ],
)
def test_validate_application_reports_required_field_errors(overrides, reason):
    assert validate_application(application(**overrides)) == reason


def test_latest_submission_replaces_earlier_using_offset_aware_timestamps():
    earlier = application(
        "APP-OLD",
        submitted_at="2026-03-01T10:00:00+05:30",
    )
    later = application(
        "APP-NEW",
        submitted_at="2026-03-01T06:00:00Z",
        applicant={
            "name": "Alex Example",
            "email": "ALEX@example.test",
            "phone": "+91 123",
        },
    )

    current, superseded = find_current_applications([(1, earlier), (2, later)])

    assert [record["application_id"] for _, record in current] == ["APP-NEW"]
    assert superseded == [{"application_id": "APP-OLD", "replaced_by": "APP-NEW"}]


def test_latest_submission_can_be_linked_by_normalized_phone():
    earlier = application(
        "APP-OLD",
        submitted_at="2026-03-01T10:00:00+05:30",
        applicant={
            "name": "Alex Example",
            "email": "old@example.test",
            "phone": "+91 123",
        },
    )
    later = application(
        "APP-NEW",
        submitted_at="2026-03-02T10:00:00+05:30",
        applicant={
            "name": "Alex Example",
            "email": "new@example.test",
            "phone": "91-123",
        },
    )

    current, superseded = find_current_applications([(1, earlier), (2, later)])

    assert [record["application_id"] for _, record in current] == ["APP-NEW"]
    assert superseded == [{"application_id": "APP-OLD", "replaced_by": "APP-NEW"}]


def test_exact_duplicate_records_are_collapsed_before_repeat_matching():
    original = application("APP-DUP")
    duplicate = dict(reversed(list(original.items())))

    current, superseded = find_current_applications(
        [(32, original), (70, duplicate)]
    )

    assert current == [(32, original)]
    assert superseded == []


def test_application_is_never_superseded_by_its_own_id():
    earlier = application(
        "APP-SAME",
        submitted_at="2026-03-01T10:00:00+05:30",
    )
    later = application(
        "APP-SAME",
        submitted_at="2026-03-02T10:00:00+05:30",
        experience="Updated experience.",
    )

    current, superseded = find_current_applications([(1, earlier), (2, later)])

    assert current == [(2, later)]
    assert all(
        row["application_id"] != row["replaced_by"]
        for row in superseded
    )


@pytest.mark.parametrize(
    ("description", "has_textile_signal"),
    [
        ("I work in a general fabrication shop.", False),
        ("I do metal fabrication.", False),
        ("I sew garments from fabric.", True),
        ("I am learning textile crafts.", True),
        ("I enjoy hand stitching.", True),
    ],
)
def test_textile_tag_uses_textile_specific_signals(description, has_textile_signal):
    tags = infer_tags({
        "requested_areas": [],
        "experience": description,
        "project_idea": "",
    })

    assert ("textiles" in tags) is has_textile_signal
    assert set(tags) <= ALLOWED_TAGS


def test_offline_pipeline_makes_no_network_calls_and_writes_exact_schemas(
    tmp_path, monkeypatch
):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    (input_dir / "areas.json").write_text(
        json.dumps(
            {
                "as_of": "2026-12-01",
                "slot_timezone": "Asia/Kolkata",
                "areas": [
                    {
                        "area_id": "OPEN",
                        "status": "open",
                        "min_age": 16,
                        "guardian_below": 18,
                        "induction": "IND-OPEN",
                        "open_slots": [["Wed", "17:00", "20:00"]],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    old = application(
        "APP-OLD",
        submitted_at="2026-10-01T10:00:00+05:30",
    )
    latest = application(
        "APP-NEW",
        submitted_at="2026-11-01T10:00:00+05:30",
    )
    (input_dir / "applications.jsonl").write_bytes(
        json.dumps(old).encode("utf-8")
        + b"\n\xff\n"
        + b"{broken json\n"
        + json.dumps(latest).encode("utf-8")
        + b"\n"
        + json.dumps({"application_id": "APP-BAD"}).encode("utf-8")
        + b"\n"
    )

    def fail_if_network(*_args, **_kwargs):
        raise AssertionError(
            f"offline mode attempted a network request: {_args!r} {_kwargs!r}"
        )

    monkeypatch.setattr(requests.sessions.Session, "request", fail_if_network)

    run_pipeline(input_dir, output_dir, offline=True)

    expected_files = {
        "rejected.csv",
        "superseded.csv",
        "rule_checks.csv",
        "drafts.jsonl",
    }
    assert {path.name for path in output_dir.iterdir()} == expected_files

    expected_headers = {
        "rejected.csv": ["line_number", "application_id", "reason"],
        "superseded.csv": ["application_id", "replaced_by"],
        "rule_checks.csv": [
            "application_id",
            "area_id",
            "check",
            "result",
            "detail",
        ],
    }
    for filename, headers in expected_headers.items():
        with (output_dir / filename).open(
            encoding="utf-8-sig", newline=""
        ) as file:
            assert next(csv.reader(file)) == headers

    with (output_dir / "superseded.csv").open(
        encoding="utf-8-sig", newline=""
    ) as file:
        assert list(csv.DictReader(file)) == [
            {"application_id": "APP-OLD", "replaced_by": "APP-NEW"}
        ]

    with (output_dir / "rejected.csv").open(
        encoding="utf-8-sig", newline=""
    ) as file:
        assert [
            int(row["line_number"]) for row in csv.DictReader(file)
        ] == [2, 3, 5]

    with (output_dir / "drafts.jsonl").open(encoding="utf-8") as file:
        drafts = [json.loads(line) for line in file]
    assert len(drafts) == 1
    assert list(drafts[0]) == [
        "application_id",
        "tags",
        "summary",
        "suggested_areas",
        "evidence",
        "questions_for_staff",
        "needs_review",
        "review_reasons",
        "drafted_by",
        "model",
    ]
    assert drafts[0]["application_id"] == "APP-NEW"
    assert drafts[0]["drafted_by"] == "offline"


def test_llm_draft_is_reduced_to_the_exact_output_schema(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "application_id": "APP-1",
                                    "tags": ["electronics"],
                                    "summary": "A concise draft.",
                                    "suggested_areas": [
                                        {
                                            "area_id": "OPEN",
                                            "reason": "Staff should verify.",
                                            "extra": "must not be written",
                                        }
                                    ],
                                    "evidence": [
                                        {
                                            "field": "experience",
                                            "quote": "I make things.",
                                            "extra": "must not be written",
                                        }
                                    ],
                                    "questions_for_staff": [],
                                    "needs_review": True,
                                    "review_reasons": [],
                                    "unexpected": "must not be written",
                                }
                            )
                        }
                    }
                ]
            }

    monkeypatch.setenv("LLM_BASE_URL", "https://example.test")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")

    def fake_post(url, **kwargs):
        assert url == "https://example.test/chat/completions"
        assert kwargs["timeout"] == 45
        return FakeResponse()

    monkeypatch.setattr("src.llm_service.requests.post", fake_post)

    draft = generate_draft(application(), [], offline=False)

    assert list(draft) == [
        "application_id",
        "tags",
        "summary",
        "suggested_areas",
        "evidence",
        "questions_for_staff",
        "needs_review",
        "review_reasons",
        "drafted_by",
        "model",
    ]
    assert draft["suggested_areas"] == [
        {"area_id": "OPEN", "reason": "Staff should verify."}
    ]
    assert draft["evidence"] == [
        {"field": "experience", "quote": "I make things."}
    ]
