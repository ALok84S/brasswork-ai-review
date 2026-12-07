# Drafting evaluation

- Labelled samples: 30
- Repeated runs: 2
- Expected labels are used only for scoring, not sent to the drafter.
- In model mode, agreement metrics include only drafts returned by the LLM.

## Agreement with staff labels

| Run | Scored samples | Tag exact match | Micro precision | Micro recall | Micro F1 | Needs-review accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 28/30 | 78.6% | 87.8% | 94.7% | 91.1% | 100.0% |
| 2 | 27/30 | 74.1% | 85.4% | 94.6% | 89.7% | 100.0% |

## Drafting time and provenance

| Run | Total seconds | Mean seconds/draft | Median seconds/draft | Draft source counts | Model names |
| --- | ---: | ---: | ---: | --- | --- |
| 1 | 132.674076 | 4.422469 | 3.614840 | llm: 28, offline: 2 | gemini-3.5-flash-lite |
| 2 | 138.562216 | 4.618741 | 2.471919 | llm: 27, offline: 3 | gemini-3.5-flash-lite |

## Incorrect cases

### Run 1

| Sample | Expected tags | Predicted tags | Expected needs_review | Predicted needs_review |
| --- | --- | --- | --- | --- |
| S03 | repair | electronics, repair | False | False |
| S06 | software | electronics, software | False | False |
| S12 | electronics, metalwork | electronics, repair | False | False |
| S14 | software, textiles | electronics, software, textiles | False | False |
| S17 | repair | electronics, repair | False | False |
| S29 | 3d_printing | (none) | True | True |

### Run 2

| Sample | Expected tags | Predicted tags | Expected needs_review | Predicted needs_review |
| --- | --- | --- | --- | --- |
| S03 | repair | electronics, repair | False | False |
| S06 | software | electronics, software | False | False |
| S08 | repair | electronics, repair | False | False |
| S12 | electronics, metalwork | electronics, repair | False | False |
| S14 | software, textiles | electronics, software, textiles | False | False |
| S17 | repair | electronics, repair | False | False |
| S29 | 3d_printing | (none) | True | True |

## LLM fallbacks

### Run 1

| Sample | Reason |
| --- | --- |
| S16 | LLM unavailable; offline fallback used (ValueError: LLM returned invalid evidence) |
| S30 | LLM unavailable; offline fallback used (ValueError: LLM returned invalid evidence) |

### Run 2

| Sample | Reason |
| --- | --- |
| S15 | LLM unavailable; offline fallback used (ValueError: LLM returned invalid evidence) |
| S16 | LLM unavailable; offline fallback used (ValueError: LLM returned invalid evidence) |
| S26 | LLM unavailable; offline fallback used (HTTPError: HTTP status 429) |

## Run-to-run variation

### Runs 1 and 2

- Samples with any compared draft field changed: 22/26 (84.6%)
- Samples with tags changed: 1/26 (3.8%)
- Samples with needs_review changed: 0/26 (0.0%)
- Samples with summary changed: 22/26 (84.6%)
