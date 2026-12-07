# AI Assistance Log

## Tools used

GitHub Copilot in VS Code was used as a coding assistant to inspect the
assignment, draft and revise Python code and tests, and review generated
pipeline outputs. The code was checked with automated tests and by comparing
outputs with the supplied fictional data. No model was allowed to make a
human review decision.

## Mistakes found and corrections

1. **False textiles classification:** An early keyword check treated the word
   “fabrication” as evidence for textiles. The manual output audit found
   metal/general fabrication descriptions receiving the textiles tag. The
   matching was narrowed to textile-related signals and regression tests were
   added for both ambiguous fabrication and explicit textile descriptions.
2. **Duplicate application superseded itself:** Two identical `APP-41327`
   records caused the earlier repeat-submission logic to treat a duplicate as
   a separate submission. The output audit exposed the self-reference.
   Exact records are now collapsed deterministically before matching distinct
   repeat applications, with tests for both cases.
3. **Offline drafts over-flagged review:** The first offline draft
   implementation set `needs_review` to true for every application. Running
   the labelled evaluation showed 13.3% agreement for that flag. Offline
   flags are now based on missing information, failed/unclear rules, and
   explicit safety/access or instruction-like concerns; tests cover ordinary
   and escalation cases.
4. **Model response assumptions were too vague:** The model prompt did not
   define the nested shapes of evidence and suggested areas. The evaluation
   report showed frequent invalid response shapes and offline fallbacks.
   The prompt now specifies those shapes, and transient HTTP 5xx responses
   receive bounded retries. Fallback diagnostics report validation details or
   HTTP status without including credentials or response bodies.

The latest model-backed evaluation still contains many fallbacks. Those
fallbacks are reported separately and are not counted as model predictions;
the model endpoint and prompt require further verification before claiming
reliable model performance.