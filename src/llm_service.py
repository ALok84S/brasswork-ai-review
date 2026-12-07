
import json
import os
import re
import requests


ALLOWED_TAGS = {
    "woodworking",
    "electronics",
    "3d_printing",
    "laser_cutting",
    "textiles",
    "metalwork",
    "software",
    "repair",
}

LLM_DRAFT_FIELDS = (
    "application_id",
    "tags",
    "summary",
    "suggested_areas",
    "evidence",
    "questions_for_staff",
    "needs_review",
    "review_reasons",
)

AREA_TAGS = {
    "WOOD": "woodworking",
    "ELEC": "electronics",
    "PRINT3D": "3d_printing",
    "LASER": "laser_cutting",
    "TEXT": "textiles",
    "METAL": "metalwork",
}

KEYWORDS = {
    "woodworking": ["wood", "woodwork", "carpentry", "furniture"],
    "electronics": ["electronics", "circuit", "arduino", "solder"],
    "3d_printing": ["3d print", "3d printer", "filament"],
    "laser_cutting": ["laser cutter", "laser cutting"],
    "textiles": ["textile", "sewing", "fabric", "stitch"],
    "metalwork": ["metal", "welding", "metalwork"],
    "software": ["software", "programming", "python", "coding"],
    "repair": ["repair", "fix", "appliance", "restore"],
}


def infer_tags(application):
    """Infer allowed tags from requested areas and text."""
    tags = set()

    for area in application.get("requested_areas", []):
        tag = AREA_TAGS.get(area)
        if tag:
            tags.add(tag)

    text = " ".join([
        str(application.get("experience", "")),
        str(application.get("project_idea", ""))
    ]).lower()

    for tag, keywords in KEYWORDS.items():
        if any(
            (
                re.search(r"\bfabric\b", text) is not None
                if tag == "textiles" and word == "fabric"
                else word in text
            )
            for word in keywords
        ):
            tags.add(tag)

    return sorted(tags & ALLOWED_TAGS)


def offline_draft(application, rule_checks):
    """Generate a basic draft without any network calls."""
    tags = infer_tags(application)

    suggested_areas = [
        {
            "area_id": area,
            "reason": "Requested by the applicant; staff should verify suitability."
        }
        for area in application.get("requested_areas", [])
    ]

    evidence = []

    for field in ("experience", "project_idea"):
        value = application.get(field)

        if isinstance(value, str) and value.strip():
            evidence.append({
                "field": field,
                "quote": value.strip()
            })

    failed = [
        check for check in rule_checks
        if check["result"] == "fail"
    ]

    unclear = [
        check for check in rule_checks
        if check["result"] == "unclear"
    ]

    reasons = [
        f'{item["area_id"]}: {item["check"]} - {item["detail"]}'
        for item in failed + unclear
    ]

    questions = []

    if any(c["check"] == "age" and c["result"] == "unclear"
           for c in rule_checks):
        questions.append("Please confirm the applicant's date of birth.")

    if any(c["check"] == "induction" and c["result"] != "pass"
           for c in rule_checks):
        questions.append("Please verify the required safety induction.")

    if any(c["check"] == "availability" and c["result"] != "pass"
           for c in rule_checks):
        questions.append("Please confirm availability with the applicant.")

    if any(c["check"] == "area_open" and c["result"] != "pass"
           for c in rule_checks):
        questions.append("Please discuss the requested area with the applicant.")

    if not evidence:
        questions.append("Please ask for more information about experience or project plans.")

    applicant = application.get("applicant") or {}
    name = applicant.get("name", "Applicant")

    summary = (
        f"{name} has applied for "
        f"{', '.join(application.get('requested_areas', [])) or 'workshop access'}. "
        "This is an offline draft for staff review, not a decision."
    )

    return {
        "application_id": application["application_id"],
        "tags": tags,
        "summary": summary,
        "suggested_areas": suggested_areas,
        "evidence": evidence,
        "questions_for_staff": questions,
        "needs_review": True,
        "review_reasons": reasons,
        "drafted_by": "offline",
        "model": ""
    }


def extract_json(content):
    """Extract JSON even if the model wraps it in markdown."""
    content = content.strip()

    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)

    return json.loads(content)


def generate_draft(application, rule_checks, offline=False):
    """Generate and validate a draft using offline or online mode."""

    if offline:
        return offline_draft(application, rule_checks)

    base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
    model = os.getenv("LLM_MODEL", "")
    api_key = os.getenv("LLM_API_KEY", "")

    if not base_url or not model or not api_key:
        return offline_draft(application, rule_checks)

    system_prompt = """
You assist staff reviewing community workshop applications.

You ONLY draft notes for human reviewers.
You MUST NEVER approve, reject, or decide an application.

Return valid JSON with exactly these fields:
application_id, tags, summary, suggested_areas, evidence,
questions_for_staff, needs_review, review_reasons.

Allowed tags:
woodworking, electronics, 3d_printing, laser_cutting,
textiles, metalwork, software, repair.

Evidence quotes must be copied exactly from applicant text.
Do not invent experience, qualifications, or facts.
Use the provided Python rule results as context.
Flag uncertainty for human review.
"""

    payload = {
        "application": application,
        "rule_checks": rule_checks,
        "instruction": "Draft a concise note for a human reviewer."
    }

    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii=False)
                    }
                ]
            },
            timeout=45
        )

        response.raise_for_status()

        content = response.json()["choices"][0]["message"]["content"]
        draft = extract_json(content)

        if not isinstance(draft, dict) or not set(LLM_DRAFT_FIELDS).issubset(draft):
            raise ValueError("LLM returned incomplete JSON")

        if draft["application_id"] != application["application_id"]:
            raise ValueError("LLM returned an incorrect application ID")

        if not isinstance(draft["tags"], list) or not all(
            isinstance(tag, str) and tag in ALLOWED_TAGS
            for tag in draft["tags"]
        ):
            raise ValueError("LLM returned invalid tags")
        if not isinstance(draft["summary"], str):
            raise ValueError("LLM returned an invalid summary")
        if not isinstance(draft["needs_review"], bool):
            raise ValueError("Invalid needs_review value")
        if not isinstance(draft["questions_for_staff"], list) or not all(
            isinstance(question, str)
            for question in draft["questions_for_staff"]
        ):
            raise ValueError("LLM returned invalid staff questions")
        if not isinstance(draft["review_reasons"], list) or not all(
            isinstance(reason, str) for reason in draft["review_reasons"]
        ):
            raise ValueError("LLM returned invalid review reasons")

        suggested_areas = draft["suggested_areas"]
        if not isinstance(suggested_areas, list) or not all(
            isinstance(item, dict)
            and isinstance(item.get("area_id"), str)
            and isinstance(item.get("reason"), str)
            for item in suggested_areas
        ):
            raise ValueError("LLM returned invalid suggested areas")

        evidence = draft["evidence"]
        if not isinstance(evidence, list) or not all(
            isinstance(item, dict)
            and isinstance(item.get("field"), str)
            and isinstance(item.get("quote"), str)
            for item in evidence
        ):
            raise ValueError("LLM returned invalid evidence")

        return {
            "application_id": draft["application_id"],
            "tags": draft["tags"],
            "summary": draft["summary"],
            "suggested_areas": [
                {"area_id": item["area_id"], "reason": item["reason"]}
                for item in suggested_areas
            ],
            "evidence": [
                {"field": item["field"], "quote": item["quote"]}
                for item in evidence
            ],
            "questions_for_staff": draft["questions_for_staff"],
            "needs_review": draft["needs_review"],
            "review_reasons": draft["review_reasons"],
            "drafted_by": "llm",
            "model": model,
        }

    except (requests.RequestException, ValueError, KeyError,
            TypeError, IndexError) as exc:
        # Preserve offline functionality if the API is unavailable.
        fallback = offline_draft(application, rule_checks)
        fallback["review_reasons"].append(
            f"LLM unavailable; offline fallback used ({type(exc).__name__})"
        )
        return fallback
