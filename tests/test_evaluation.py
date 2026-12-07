import json

import pytest

from src.evaluation import read_labelled_sample, run_evaluation


def sample(sample_id, tags, needs_review):
    return {
        "sample_id": sample_id,
        "experience": "Applicant experience.",
        "project_idea": "Applicant project.",
        "expected_tags": tags,
        "expected_needs_review": needs_review,
    }


def test_evaluation_reports_metrics_mismatches_and_run_variation(
    tmp_path, monkeypatch
):
    input_path = tmp_path / "labelled_sample.jsonl"
    output_path = tmp_path / "eval.md"
    samples = [
        sample("S01", ["repair"], False),
        sample("S02", [], True),
    ]
    input_path.write_text(
        "".join(json.dumps(row) + "\n" for row in samples),
        encoding="utf-8",
    )
    call_index = 0

    def fake_generate_draft(application, rule_checks, offline):
        nonlocal call_index
        assert rule_checks == []
        assert "expected_tags" not in application
        assert "expected_needs_review" not in application
        call_index += 1
        run_number = (call_index - 1) // len(samples)
        sample_id = application["application_id"]

        if sample_id == "S01":
            tags, needs_review = (
                (["repair"], False)
                if run_number == 0
                else (["textiles"], False)
            )
        else:
            tags, needs_review = (
                ([], False)
                if run_number == 0
                else ([], True)
            )

        return {
            "tags": tags,
            "summary": f"Draft {run_number}",
            "suggested_areas": [],
            "evidence": [],
            "questions_for_staff": [],
            "needs_review": needs_review,
            "review_reasons": [],
            "drafted_by": "offline",
            "model": "",
        }

    monkeypatch.setattr(
        "src.evaluation.generate_draft",
        fake_generate_draft,
    )

    results = run_evaluation(
        input_path,
        output_path,
        runs=2,
        offline=True,
    )

    assert results[0]["metrics"]["tag_exact_match"] == 1.0
    assert results[0]["metrics"]["needs_review_accuracy"] == 0.5
    assert results[1]["metrics"]["tag_exact_match"] == 0.5
    assert results[1]["metrics"]["needs_review_accuracy"] == 1.0

    report = output_path.read_text(encoding="utf-8")
    assert "Incorrect cases" in report
    assert "S02" in report
    assert "S01" in report
    assert "Samples with tags changed: 1/2 (50.0%)" in report
    assert "Samples with needs_review changed: 1/2 (50.0%)" in report
    assert "Mean seconds/draft" in report


def test_read_labelled_sample_rejects_unknown_tags(tmp_path):
    path = tmp_path / "labels.jsonl"
    path.write_text(
        json.dumps(sample("S01", ["unknown"], False)) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="invalid tags"):
        read_labelled_sample(path)


def test_model_evaluation_scores_only_llm_drafts_and_reports_fallbacks(
    tmp_path, monkeypatch
):
    input_path = tmp_path / "labelled_sample.jsonl"
    output_path = tmp_path / "eval.md"
    samples = [
        sample("S01", ["repair"], False),
        sample("S02", [], True),
    ]
    input_path.write_text(
        "".join(json.dumps(row) + "\n" for row in samples),
        encoding="utf-8",
    )

    def fake_generate_draft(application, rule_checks, offline):
        assert offline is False
        if application["application_id"] == "S01":
            return {
                "tags": ["repair"],
                "summary": "A concise draft.",
                "suggested_areas": [],
                "evidence": [],
                "questions_for_staff": [],
                "needs_review": False,
                "review_reasons": [],
                "drafted_by": "llm",
                "model": "test-model",
            }
        return {
            "tags": [],
            "summary": "Offline fallback.",
            "suggested_areas": [],
            "evidence": [],
            "questions_for_staff": [],
            "needs_review": True,
            "review_reasons": [
                "LLM unavailable; offline fallback used (ValueError)"
            ],
            "drafted_by": "offline",
            "model": "",
        }

    monkeypatch.setattr(
        "src.evaluation.generate_draft",
        fake_generate_draft,
    )

    results = run_evaluation(
        input_path,
        output_path,
        runs=2,
        offline=False,
    )

    assert results[0]["scored_sample_count"] == 1
    assert results[0]["metrics"]["tag_exact_match"] == 1.0
    assert len(results[0]["fallbacks"]) == 1
    assert results[0]["fallbacks"][0]["sample_id"] == "S02"

    report = output_path.read_text(encoding="utf-8")
    assert "1/2" in report
    assert "No model-generated drafts" not in report
    assert "LLM unavailable; offline fallback used (ValueError)" in report
    assert "Samples with tags changed: 0/1 (0.0%)" in report


def test_evaluation_requires_multiple_runs(tmp_path):
    path = tmp_path / "labels.jsonl"
    path.write_text(
        json.dumps(sample("S01", [], False)) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="At least two runs"):
        run_evaluation(path, tmp_path / "eval.md", runs=1, offline=True)
