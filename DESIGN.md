# Brasswork AI Review Design

## How it works

`python -m src.pipeline --input data --output output [--offline]` reads and
validates the application JSONL, rejects unusable records with reasons, removes
exact duplicate records, and keeps the latest distinct submission for a person.
Python code in `src/rules.py` checks each requested area against `areas.json`;
the language model does not perform or alter those checks. The pipeline writes
drafts, rule checks, rejected records, and superseded records to `output/`.

Drafting is handled by `src/llm_service.py` through an OpenAI-compatible chat
completions endpoint configured with `LLM_BASE_URL`, `LLM_MODEL`, and
`LLM_API_KEY`. For a normal pipeline run, the model receives the application
record and the Python rule results so it can write a contextual summary,
suggestions, questions, evidence quotes, tags, and a `needs_review` flag. The
application record includes applicant-provided contact and date-of-birth
fields; the data supplied for this assignment is fictional. The evaluator
builds a reduced application from the labelled sample and does not send its
expected labels to the model.

The service validates the model's response shape and allowed tags. If offline
mode is selected, no request is made. If model configuration is absent or a
request/response fails, the service uses an offline draft and records that
fallback for staff. The Streamlit app reads the generated files, displays the
draft separately from the original application, and stores staff edits in a
separate SQLite database.

## What remains a human decision

Every application requires staff review. The model may flag uncertainty and
suggest areas, but it never approves, declines, books an induction, or decides
eligibility. Staff review the source application, rule results, evidence, and
questions, then make the decision. AI-generated drafts are not edited when
staff save their review.

## Limits

Rule checks are limited to fields and rules represented in the supplied data.
Keyword-based offline tags are approximate, and offline drafting cannot
reliably interpret every language or ambiguous description. Model output may
be malformed or unsupported; validation and offline fallback preserve
pipeline operation, but a fallback is not a successful model result. The
labelled sample is small, so its evaluation is diagnostic rather than proof of
general performance. The review database currently stores the latest review
per application; it does not yet provide a complete change history or
`decisions.csv` export.