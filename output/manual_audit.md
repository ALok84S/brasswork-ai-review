# Manual Audit of Brasswork Pipeline Outputs

Audit date: 2026-12-07

## Scope and method

Read-only comparison of [applications.jsonl](../data/applications.jsonl),
[areas.json](../data/areas.json), and [DATA_DICTIONARY.pdf](../data/DATA_DICTIONARY.pdf)
against [drafts.jsonl](drafts.jsonl), [rule_checks.csv](rule_checks.csv),
[rejected.csv](rejected.csv), and [superseded.csv](superseded.csv). Ten drafts
and ten rule-check application IDs were sampled with Python's seeded random
generator (`20261207`). I also cross-checked evidence, tag membership, rule
results, special-area handling, rejections, and supersession across the full
generated output. After the findings were fixed, the full pipeline was run in
offline mode. Supplied input files were not modified.

## Summary

- **Evidence:** All 20 quotes in the 10-draft sample occur verbatim in the
  corresponding original application fields. The full output check also found
  all 408 evidence quotes in their source fields.
- **Allowed tag membership:** All sampled tags, and every tag in all 205
  drafts, belong to the data dictionary's allowed list.
- **Tag false positives:** The `fabric`/`fabrication` collision is fixed. None
  of the 13 previously identified fabrication-only cases now has a
  `textiles` tag.
- **Summaries:** All 10 sampled summaries state only the source applicant name,
  requested areas, and that this is an offline draft for staff review, not a
  decision. All 205 summaries matched that same source-backed template.
- **Rules:** All checks for the 10 sampled applications matched the original
  application and area rules. An independent result comparison found no
  mismatches across all 962 rule-check rows.
- **Rejected rows:** All three rejected records have a genuine parse or
  validation error.
- **Supersession:** Exact duplicate records are collapsed deterministically
  before repeat-submission matching. No self-supersession rows remain.
- **Updated output counts:** 205 drafts, 962 rule checks, 3 rejected records,
  and 1 genuine superseded record.
- **Verification:** All 28 tests passed; the full offline pipeline completed
  successfully without modifying supplied input files.

## Ten sampled drafts

Selected draft IDs: `APP-66903`, `APP-92448`, `APP-33860`, `APP-91680`,
`APP-70417`, `APP-66664`, `APP-43448`, `APP-40355`, `APP-50106`, and
`APP-62513`.

All 20 sampled evidence quotes are exact substrings of the original `experience`
or `project_idea` field. Tags are allowed. The summaries' names and requested
areas match the original records and do not add applicant-specific claims.
The previously false `textiles` tags on `APP-66664` and `APP-43448` are absent
after regeneration. A full-output scan confirmed the same correction for all
13 previously identified cases.

## Ten sampled rule-check applications

Results below are in the order `area_open / age / induction / availability`;
`P` = pass and `F` = fail. Each result matched the original application and
`areas.json`.

| Application | Requested area(s) | Results |
|---|---|---|
| APP-42171 | WOOD | P / P / F / P |
| APP-45073 | ELEC | P / F / P / P |
| APP-67519 | PRINT3D, TEXT | PRINT3D: P / P / P / P; TEXT: P / P / F / P |
| APP-55149 | TEXT | P / P / F / P |
| APP-59875 | PRINT3D, WOOD | Each: P / P / F / P |
| APP-20679 | ELEC | P / P / F / P |
| APP-24305 | ELEC | P / P / F / P |
| APP-70417 | WOOD | P / P / F / P |
| APP-19292 | METAL | P / P / F / P |
| APP-86459 | METAL | P / P / F / P |

For `APP-45073`, the age failure is supported: the applicant was 15 on
2026-12-01, below ELEC's guardian threshold of 16, and no named guardian was
provided. The induction failures are also consistent with the source records:
no valid induction for the requested area was present.

## Closed and unknown areas

Both non-open cases have only the required `area_open` row:

- `APP-89616`, `LASER` (closed): one `area_open` failure.
- `APP-33641`, `ROBOTICS` (unknown): one `area_open` unclear result.

No age, induction, or availability rows were emitted for either case.

## Rejected records

All three entries point to genuine errors on their stated source lines:

| Source line | Output application ID | Audit |
|---:|---|---|
| 156 | (blank) | Malformed JSON; the line cannot be parsed. |
| 38 | APP-99744 | Applicant has neither email nor phone. |
| 116 | APP-99745 | `requested_areas` is empty. |

## Superseded records and draft exclusion

| Superseded ID | `replaced_by` | Audit |
|---|---|---|
| APP-62677 | APP-92817 | Correct: same normalized email; APP-92817 was submitted later (2026-11-21 vs. 2026-11-13). APP-62677 is absent from drafts. |

The supplied source still contains identical duplicate records with the same
`application_id` and timestamp, contrary to the data dictionary's unique-ID
rule. The pipeline now keeps the first occurrence deterministically before
repeat matching. The regenerated output has no self-link, and the sole
superseded ID (`APP-62677`) is absent from drafts. The duplicate `APP-41327`
records at source lines 32 and 70 are not reported as a superseded pair; one
current draft for `APP-41327` remains.

## Incorrect or ambiguous results

The two identified pipeline issues are resolved in the regenerated outputs:
fabrication-only text no longer triggers `textiles`, and exact duplicate
submissions no longer create self-supersession links. No incorrect rule results
or unsupported applicant-specific claims were found in the sampled review, and
no rule-result mismatches were found in the complete rule-check comparison.
