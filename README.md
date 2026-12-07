# brasswork-ai-review
AI-assisted application review system with rule-based validation and human-in-the-loop decisions.

## Setup

Use Python 3.10 or newer. From the repository root, install the dependencies:

```powershell
python -m pip install -r requirements.txt
```

## Run the offline pipeline

```powershell
python -m src.pipeline --input data --output output --offline
```

The pipeline writes drafts and rule results to `output/`. Offline mode does not
call a language model or any external service.

The configured model for LLM-backed drafting is `gemini-3.5-flash-lite` via
the OpenAI-compatible Gemini endpoint. The latest labelled evaluation is in
`output/eval.md`; most attempts in that run fell back to offline drafting, so
the report does not yet establish reliable model performance. Set
`LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` in a local `.env` file to
configure the endpoint. Do not commit the key.

## Run the human review interface

```powershell
python -m streamlit run app.py
```

The Streamlit app reads `output/drafts.jsonl` and `output/rule_checks.csv` and
displays original applications from `data/applications.jsonl`. It does not run
the pipeline or call an LLM. Human decisions and edits are stored separately
in the root-level `reviews.sqlite3` database; the AI-generated files are not
changed by review activity.

For a separate local review database, set `BRASSWORK_REVIEW_DB` to its path
before starting Streamlit. The default database is ignored by Git.

## Run tests

```powershell
python -m pytest -q
```

## Evaluate drafting

Run two offline drafts per labelled sample and write the measured results to
`output/eval.md`:

```powershell
python -m src.evaluation --offline
```

To evaluate the configured language model instead, omit `--offline`. The
evaluator uses `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY`, compares two
runs by default, and reports the source and model recorded for each draft.
Only successful LLM drafts contribute to model-agreement scores; offline
fallbacks and their recorded reasons are listed separately. Use `--runs 3` to
compare more runs.
