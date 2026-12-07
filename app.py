import json
import os
import sqlite3
from pathlib import Path

import streamlit as st

from src.reviewer import DECISIONS, get_reviews, load_jsonl_records
from src.reviewer import load_rule_checks, save_review


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
REVIEW_DB = Path(
    os.environ.get(
        "BRASSWORK_REVIEW_DB",
        str(ROOT / "reviews.sqlite3"),
    )
)


def _requested_areas(application, draft):
    areas = application.get("requested_areas")
    if isinstance(areas, list):
        return [area for area in areas if isinstance(area, str)]

    suggested = draft.get("suggested_areas")
    if not isinstance(suggested, list):
        return []
    return [
        item["area_id"]
        for item in suggested
        if isinstance(item, dict) and isinstance(item.get("area_id"), str)
    ]


def _review_status(application_id, reviews):
    review = reviews.get(application_id)
    return review["decision"] if review else "Pending"


def _display_original(application):
    st.markdown("### Original applicant information")
    if not application:
        st.warning("The original application record is unavailable.")
        return

    applicant = application.get("applicant")
    if isinstance(applicant, dict):
        st.markdown("**Applicant**")
        st.json(applicant)
    else:
        st.warning("Applicant details are missing or malformed.")

    for label, key in (
        ("Guardian", "guardian"),
        ("Emergency contact", "emergency_contact"),
    ):
        value = application.get(key)
        if value:
            st.markdown(f"**{label}**")
            st.json(value)

    requested_areas = application.get("requested_areas")
    st.markdown("**Requested areas**")
    st.write(requested_areas if isinstance(requested_areas, list) else [])

    st.markdown("**Experience**")
    experience = application.get("experience")
    st.text(
        experience
        if isinstance(experience, str) and experience
        else "Not provided"
    )

    st.markdown("**Project idea**")
    project_idea = application.get("project_idea")
    st.text(
        project_idea
        if isinstance(project_idea, str) and project_idea
        else "Not provided"
    )

    st.markdown("**Availability**")
    availability = application.get("availability")
    if isinstance(availability, dict):
        st.json(availability)
    else:
        st.write(availability or "Not provided")


def _display_draft(draft):
    st.markdown("### AI-generated draft - suggestions only")
    st.info("AI content is advisory. A staff member must make every decision.")

    st.markdown("**Summary**")
    st.write(draft.get("summary") or "No summary provided.")

    st.markdown("**Suggested areas and reasons**")
    suggested_areas = draft.get("suggested_areas")
    st.json(suggested_areas if isinstance(suggested_areas, list) else [])

    st.markdown("**Evidence quotes**")
    evidence = draft.get("evidence")
    if isinstance(evidence, list) and evidence:
        for item in evidence:
            if not isinstance(item, dict):
                continue
            field = item.get("field", "unknown field")
            quote = item.get("quote", "")
            st.markdown(f"From `{field}`:")
            st.code(quote if isinstance(quote, str) else str(quote))
    else:
        st.write("No evidence quotes provided.")

    st.markdown("**Questions for staff**")
    questions = draft.get("questions_for_staff")
    st.write(questions if isinstance(questions, list) else [])

    st.markdown("**AI review reasons**")
    reasons = draft.get("review_reasons")
    st.write(reasons if isinstance(reasons, list) else [])


def main():
    st.set_page_config(
        page_title="Brasswork Human Review",
        layout="wide",
    )
    st.title("Brasswork application review")
    st.caption(
        "Offline human-review workspace. No model or external API is called."
    )

    drafts, draft_issues = load_jsonl_records(
        OUTPUT_DIR / "drafts.jsonl",
        "Drafts",
    )
    applications, application_issues = load_jsonl_records(
        DATA_DIR / "applications.jsonl",
        "Applications",
    )
    rule_checks, rule_issues = load_rule_checks(
        OUTPUT_DIR / "rule_checks.csv"
    )

    for issue in draft_issues + application_issues + rule_issues:
        st.warning(issue)

    database_ready = True
    try:
        reviews = get_reviews(REVIEW_DB)
    except (OSError, sqlite3.Error, ValueError) as exc:
        st.error(f"Could not load the review database: {exc}")
        reviews = {}
        database_ready = False

    saved_message = st.session_state.pop("review_saved_message", None)
    if saved_message:
        st.success(saved_message)

    applications_by_id = {
        record["application_id"]: record for record in applications
    }
    drafts_by_id = {
        record["application_id"]: record for record in drafts
    }

    statuses = {
        application_id: _review_status(application_id, reviews)
        for application_id in drafts_by_id
    }

    pending_count = sum(status == "Pending" for status in statuses.values())
    approved_count = sum(status == "Approved" for status in statuses.values())
    rejected_count = sum(status == "Rejected" for status in statuses.values())
    needs_review_count = sum(
        draft.get("needs_review") is True for draft in drafts
    )

    metrics = st.columns(5)
    metrics[0].metric("Total applications / drafts", len(drafts))
    metrics[1].metric("Pending reviews", pending_count)
    metrics[2].metric("Approved", approved_count)
    metrics[3].metric("Rejected", rejected_count)
    metrics[4].metric("AI flagged for review", needs_review_count)

    st.markdown("## Applications")
    available_areas = sorted({
        area
        for draft in drafts
        for area in _requested_areas(
            applications_by_id.get(draft["application_id"], {}),
            draft,
        )
    })
    filters = st.columns(3)
    search_id = filters[0].text_input("Application ID")
    area_filter = filters[1].selectbox(
        "Requested area",
        ["All areas", *available_areas],
    )
    status_filter = filters[2].selectbox(
        "Review status",
        ["All statuses", *DECISIONS],
    )

    rows = []
    filtered_drafts = []
    for draft in drafts:
        application_id = draft["application_id"]
        application = applications_by_id.get(application_id, {})
        requested_areas = _requested_areas(application, draft)
        status = statuses[application_id]

        if search_id and search_id.casefold() not in application_id.casefold():
            continue
        if area_filter != "All areas" and area_filter not in requested_areas:
            continue
        if status_filter != "All statuses" and status != status_filter:
            continue

        filtered_drafts.append(draft)
        rows.append({
            "Application ID": application_id,
            "Requested areas": ", ".join(requested_areas),
            "Review status": status,
            "Needs review": draft.get("needs_review") is True,
        })

    st.dataframe(rows, hide_index=True, use_container_width=True)
    if not filtered_drafts:
        st.info("No applications match these filters.")
        return

    selected_id = st.selectbox(
        "Open application",
        [draft["application_id"] for draft in filtered_drafts],
        format_func=lambda application_id: (
            f"{application_id} - {statuses[application_id]}"
        ),
    )
    draft = drafts_by_id[selected_id]
    application = applications_by_id.get(selected_id, {})

    st.markdown("---")
    st.header(f"Application {selected_id}")
    original_column, draft_column = st.columns(2)
    with original_column:
        _display_original(application)
    with draft_column:
        _display_draft(draft)

    st.markdown("### Rule-check results")
    application_checks = [
        row for row in rule_checks
        if row.get("application_id") == selected_id
    ]
    if application_checks:
        st.dataframe(
            application_checks,
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.info("No rule-check results are available for this application.")

    st.markdown("### Human review")
    st.caption(
        "Edits and decisions are stored separately from the AI-generated draft."
    )
    saved_review = reviews.get(selected_id, {})
    existing_suggestions = saved_review.get(
        "edited_suggested_areas",
        draft.get("suggested_areas", []),
    )
    if not isinstance(existing_suggestions, list):
        existing_suggestions = []

    current_decision = saved_review.get("decision", "Pending")
    decision_index = (
        DECISIONS.index(current_decision)
        if current_decision in DECISIONS
        else 0
    )

    with st.form(f"review_form_{selected_id}"):
        decision = st.selectbox(
            "Human decision",
            DECISIONS,
            index=decision_index,
        )
        edited_summary = st.text_area(
            "Edited summary",
            value=saved_review.get("edited_summary", draft.get("summary", "")),
            height=120,
        )
        suggested_areas_text = st.text_area(
            "Edited suggested areas (JSON list)",
            value=json.dumps(
                existing_suggestions,
                ensure_ascii=False,
                indent=2,
            ),
            height=180,
            help='Each item needs an "area_id" and a "reason".',
        )
        reviewer_notes = st.text_area(
            "Reviewer notes",
            value=saved_review.get("reviewer_notes", ""),
            height=120,
        )
        save_clicked = st.form_submit_button(
            "Save human review",
            disabled=not database_ready,
        )

    if saved_review.get("reviewed_at"):
        st.caption(f"Last saved: {saved_review['reviewed_at']}")

    if save_clicked:
        try:
            edited_suggested_areas = json.loads(suggested_areas_text)
        except json.JSONDecodeError as exc:
            st.error(f"Suggested areas must be valid JSON: {exc}")
        else:
            try:
                save_review(
                    REVIEW_DB,
                    selected_id,
                    decision,
                    edited_summary,
                    edited_suggested_areas,
                    reviewer_notes,
                )
            except (OSError, sqlite3.Error, ValueError) as exc:
                st.error(f"Could not save this review: {exc}")
            else:
                st.session_state["review_saved_message"] = (
                    f"Review saved for {selected_id}."
                )
                st.rerun()


if __name__ == "__main__":
    main()