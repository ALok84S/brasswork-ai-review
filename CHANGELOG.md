# Changelog

## Unreleased

- Added the offline application pipeline, rule checks, duplicate/repeat
  submission handling, and structured output files.
- Added a Streamlit human-review interface with SQLite persistence for current
  review decisions.
- Added labelled-sample drafting evaluation with repeated-run timing,
  agreement metrics, mismatch reporting, and fallback provenance.
- Refined offline review flags and model instructions; added bounded retries
  for transient HTTP 5xx responses and safer fallback diagnostics.
- Added regression tests for pipeline edge cases, evaluation, and review
  persistence.