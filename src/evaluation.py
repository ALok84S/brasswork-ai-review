import argparse
import json
import statistics
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from src.llm_service import ALLOWED_TAGS, generate_draft


ROOT = Path(__file__).resolve().parents[1]
LABEL_FIELDS = {
    "sample_id",
    "experience",
    "project_idea",
    "expected_tags",
    "expected_needs_review",
}
COMPARE_FIELDS = (
    "tags",
    "summary",
    "suggested_areas",
    "evidence",
    "questions_for_staff",
    "needs_review",
    "review_reasons",
)


def read_labelled_sample(path):
    """Load and validate the labelled JSONL records."""
    samples = []
    seen_ids = set()

    with open(path, encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                raise ValueError(f"Empty sample at line {line_number}")

            try:
                sample = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at line {line_number}: {exc}"
                ) from exc

            if not isinstance(sample, dict):
                raise ValueError(
                    f"Sample at line {line_number} must be a JSON object"
                )

            missing = LABEL_FIELDS - sample.keys()
            if missing:
                raise ValueError(
                    f"Sample at line {line_number} is missing: "
                    f"{', '.join(sorted(missing))}"
                )

            sample_id = sample["sample_id"]
            if not isinstance(sample_id, str) or not sample_id.strip():
                raise ValueError(
                    f"Sample at line {line_number} has an invalid sample_id"
                )
            if sample_id in seen_ids:
                raise ValueError(f"Duplicate sample_id: {sample_id}")
            seen_ids.add(sample_id)

            for field in ("experience", "project_idea"):
                if not isinstance(sample[field], str):
                    raise ValueError(
                        f"{field} at line {line_number} must be a string"
                    )

            expected_tags = sample["expected_tags"]
            if not isinstance(expected_tags, list) or not all(
                isinstance(tag, str) and tag in ALLOWED_TAGS
                for tag in expected_tags
            ):
                raise ValueError(
                    f"expected_tags at line {line_number} contains "
                    "invalid tags"
                )

            if not isinstance(sample["expected_needs_review"], bool):
                raise ValueError(
                    "expected_needs_review at line "
                    f"{line_number} must be a boolean"
                )

            samples.append(sample)

    if not samples:
        raise ValueError("The labelled sample contains no records")

    return samples


def calculate_metrics(samples, predictions):
    """Compare tag sets and reviewer flags with the human labels."""
    true_positive = 0
    false_positive = 0
    false_negative = 0
    exact_tag_matches = 0
    review_matches = 0
    mismatches = []

    for sample in samples:
        sample_id = sample["sample_id"]
        expected_tags = set(sample["expected_tags"])
        prediction = predictions[sample_id]
        predicted_tags = set(prediction["tags"])

        true_positive += len(expected_tags & predicted_tags)
        false_positive += len(predicted_tags - expected_tags)
        false_negative += len(expected_tags - predicted_tags)
        tags_match = expected_tags == predicted_tags
        review_match = (
            sample["expected_needs_review"] == prediction["needs_review"]
        )

        exact_tag_matches += tags_match
        review_matches += review_match

        if not tags_match or not review_match:
            mismatches.append({
                "sample_id": sample_id,
                "expected_tags": sorted(expected_tags),
                "predicted_tags": sorted(predicted_tags),
                "expected_needs_review": sample["expected_needs_review"],
                "predicted_needs_review": prediction["needs_review"],
            })

    denominator = len(samples)
    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive
        else 0.0
    )
    recall = (
        true_positive / (true_positive + false_negative)
        if true_positive + false_negative
        else 0.0
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )

    return {
        "tag_exact_match": exact_tag_matches / denominator,
        "tag_precision_micro": precision,
        "tag_recall_micro": recall,
        "tag_f1_micro": f1,
        "needs_review_accuracy": review_matches / denominator,
        "mismatches": mismatches,
    }


def _application_from_sample(sample):
    """Build only the applicant text needed by the drafting service."""
    return {
        "application_id": sample["sample_id"],
        "applicant": {"name": sample["sample_id"]},
        "requested_areas": [],
        "experience": sample["experience"],
        "project_idea": sample["project_idea"],
    }


def _validate_draft(sample_id, draft):
    if not isinstance(draft, dict):
        raise ValueError(f"Draft for {sample_id} must be a JSON object")

    tags = draft.get("tags")
    if not isinstance(tags, list) or not all(
        isinstance(tag, str) and tag in ALLOWED_TAGS
        for tag in tags
    ):
        raise ValueError(f"Draft for {sample_id} contains invalid tags")

    needs_review = draft.get("needs_review")
    if not isinstance(needs_review, bool):
        raise ValueError(
            f"Draft for {sample_id} has an invalid needs_review value"
        )
    if not isinstance(draft.get("summary"), str):
        raise ValueError(f"Draft for {sample_id} has an invalid summary")

    prediction = {
        field: draft.get(field)
        for field in COMPARE_FIELDS
    }
    prediction["tags"] = sorted(set(tags))
    prediction["drafted_by"] = draft.get("drafted_by", "unknown")
    prediction["model"] = draft.get("model", "")
    return prediction


def _run_summary(samples, predictions, timings, offline):
    sources = Counter(
        prediction["drafted_by"]
        for prediction in predictions.values()
    )
    models = sorted({
        prediction["model"]
        for prediction in predictions.values()
        if prediction["model"]
    })
    scored_samples = [
        sample for sample in samples
        if offline or predictions[sample["sample_id"]]["drafted_by"] == "llm"
    ]
    fallbacks = []

    if not offline:
        for sample in samples:
            prediction = predictions[sample["sample_id"]]
            if prediction["drafted_by"] == "llm":
                continue
            reasons = [
                reason for reason in prediction["review_reasons"] or []
                if isinstance(reason, str)
                and reason.startswith("LLM unavailable;")
            ]
            fallbacks.append({
                "sample_id": sample["sample_id"],
                "reason": (
                    reasons[0] if reasons
                    else "No model draft was returned; offline draft used."
                ),
            })

    return {
        "metrics": (
            calculate_metrics(scored_samples, predictions)
            if scored_samples else None
        ),
        "scored_sample_count": len(scored_samples),
        "scored_sample_ids": [
            sample["sample_id"] for sample in scored_samples
        ],
        "fallbacks": fallbacks,
        "predictions": predictions,
        "timings": timings,
        "total_seconds": sum(timings.values()),
        "mean_seconds": statistics.mean(timings.values()),
        "median_seconds": statistics.median(timings.values()),
        "sources": sources,
        "models": models,
    }


def _changed_between(first, second, field):
    first_value = first[field]
    second_value = second[field]
    if field == "tags":
        return set(first_value) != set(second_value)
    return first_value != second_value


def _format_tags(tags):
    return ", ".join(tags) if tags else "(none)"


def _render_report(samples, runs):
    lines = [
        "# Drafting evaluation",
        "",
        f"- Labelled samples: {len(samples)}",
        f"- Repeated runs: {len(runs)}",
        "- Expected labels are used only for scoring, not sent to the drafter.",
        "- In model mode, agreement metrics include only drafts returned by the LLM.",
        "",
        "## Agreement with staff labels",
        "",
        "| Run | Scored samples | Tag exact match | Micro precision | "
        "Micro recall | Micro F1 | Needs-review accuracy |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for index, run in enumerate(runs, start=1):
        metrics = run["metrics"]
        if metrics is None:
            scores = ["N/A"] * 5
        else:
            scores = [
                f"{metrics['tag_exact_match']:.1%}",
                f"{metrics['tag_precision_micro']:.1%}",
                f"{metrics['tag_recall_micro']:.1%}",
                f"{metrics['tag_f1_micro']:.1%}",
                f"{metrics['needs_review_accuracy']:.1%}",
            ]
        lines.append("| {} | {}/{} | {} |".format(
            index,
            run["scored_sample_count"],
            len(samples),
            " | ".join(scores),
        ))

    lines.extend(["", "## Drafting time and provenance", ""])
    lines.extend([
        "| Run | Total seconds | Mean seconds/draft | "
        "Median seconds/draft | Draft source counts | Model names |",
        "| --- | ---: | ---: | ---: | --- | --- |",
    ])

    for index, run in enumerate(runs, start=1):
        sources = ", ".join(
            f"{name}: {count}"
            for name, count in sorted(run["sources"].items())
        )
        models = ", ".join(run["models"]) or "(none reported)"
        lines.append(
            f"| {index} | {run['total_seconds']:.6f} | "
            f"{run['mean_seconds']:.6f} | "
            f"{run['median_seconds']:.6f} | {sources} | {models} |"
        )

    lines.extend(["", "## Incorrect cases", ""])
    for index, run in enumerate(runs, start=1):
        lines.append(f"### Run {index}")
        lines.append("")
        metrics = run["metrics"]
        if metrics is None:
            lines.append("No model-generated drafts were available to score.")
            lines.append("")
            continue

        mismatches = metrics["mismatches"]
        if not mismatches:
            lines.append("No tag or needs-review mismatches in scored drafts.")
            lines.append("")
            continue

        lines.extend([
            "| Sample | Expected tags | Predicted tags | "
            "Expected needs_review | Predicted needs_review |",
            "| --- | --- | --- | --- | --- |",
        ])
        for mismatch in mismatches:
            lines.append(
                f"| {mismatch['sample_id']} | "
                f"{_format_tags(mismatch['expected_tags'])} | "
                f"{_format_tags(mismatch['predicted_tags'])} | "
                f"{mismatch['expected_needs_review']} | "
                f"{mismatch['predicted_needs_review']} |"
            )
        lines.append("")

    lines.extend(["## LLM fallbacks", ""])
    has_fallbacks = False
    for index, run in enumerate(runs, start=1):
        if not run["fallbacks"]:
            continue
        has_fallbacks = True
        lines.extend([
            f"### Run {index}",
            "",
            "| Sample | Reason |",
            "| --- | --- |",
        ])
        for fallback in run["fallbacks"]:
            lines.append(
                f"| {fallback['sample_id']} | {fallback['reason']} |"
            )
        lines.append("")
    if not has_fallbacks:
        lines.extend(["No offline fallbacks occurred.", ""])

    lines.extend(["## Run-to-run variation", ""])
    for index in range(1, len(runs)):
        first = runs[index - 1]["predictions"]
        second = runs[index]["predictions"]
        common_scored_ids = (
            set(runs[index - 1]["scored_sample_ids"])
            & set(runs[index]["scored_sample_ids"])
        )
        comparable_samples = [
            sample for sample in samples
            if sample["sample_id"] in common_scored_ids
        ]
        if not comparable_samples:
            lines.extend([
                f"### Runs {index} and {index + 1}",
                "",
                "No common model-generated drafts were available to compare.",
                "",
            ])
            continue

        changed = {
            field: sum(
                _changed_between(first[sample["sample_id"]],
                                 second[sample["sample_id"]], field)
                for sample in comparable_samples
            )
            for field in COMPARE_FIELDS
        }
        any_changed = sum(
            any(
                _changed_between(first[sample["sample_id"]],
                                 second[sample["sample_id"]], field)
                for field in COMPARE_FIELDS
            )
            for sample in comparable_samples
        )
        lines.extend([
            f"### Runs {index} and {index + 1}",
            "",
            f"- Samples with any compared draft field changed: "
            f"{any_changed}/{len(comparable_samples)} "
            f"({any_changed / len(comparable_samples):.1%})",
            f"- Samples with tags changed: {changed['tags']}/"
            f"{len(comparable_samples)} "
            f"({changed['tags'] / len(comparable_samples):.1%})",
            f"- Samples with needs_review changed: "
            f"{changed['needs_review']}/{len(comparable_samples)} "
            f"({changed['needs_review'] / len(comparable_samples):.1%})",
            f"- Samples with summary changed: {changed['summary']}/"
            f"{len(comparable_samples)} "
            f"({changed['summary'] / len(comparable_samples):.1%})",
            "",
        ])

    return "\n".join(lines)


def run_evaluation(input_path, output_path, runs=2, offline=False):
    """Run repeated drafts, score them, and write the evaluation report."""
    if runs < 2:
        raise ValueError("At least two runs are required to measure variation")

    samples = read_labelled_sample(input_path)
    run_results = []

    for _ in range(runs):
        predictions = {}
        timings = {}

        for sample in samples:
            sample_id = sample["sample_id"]
            application = _application_from_sample(sample)
            started = time.perf_counter()
            draft = generate_draft(
                application,
                rule_checks=[],
                offline=offline,
            )
            timings[sample_id] = time.perf_counter() - started
            predictions[sample_id] = _validate_draft(sample_id, draft)

        run_results.append(
            _run_summary(samples, predictions, timings, offline=offline)
        )

    report_path = Path(output_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        _render_report(samples, run_results).rstrip() + "\n",
        encoding="utf-8",
    )
    return run_results


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate drafts against the labelled sample"
    )
    parser.add_argument(
        "--input",
        default=ROOT / "data" / "labelled_sample.jsonl",
        help="Path to labelled_sample.jsonl",
    )
    parser.add_argument(
        "--output",
        default=ROOT / "output" / "eval.md",
        help="Path for the generated Markdown report",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=2,
        help="Number of drafting runs to compare (minimum 2)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Force offline drafting and make no network calls",
    )
    args = parser.parse_args()

    load_dotenv()
    try:
        results = run_evaluation(
            args.input,
            args.output,
            runs=args.runs,
            offline=args.offline,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    print(f"Evaluation report written to {Path(args.output).resolve()}")
    print(f"Samples: {len(results[0]['predictions'])}; runs: {len(results)}")


if __name__ == "__main__":
    main()