# Scoring rubric — DRAFT (freeze before the held-out run)

Status: draft v0. Calibrate on the dev cases, then on validation, then copy the final version into `freeze.md`.

## 1. Claim splitting
- One claim = one testable statement about one jurisdiction (e.g. "minimum share capital of an s.r.o. is CZK 1").
- JSON outputs: each `finding.claim` is one row in `claims.csv`. If it contains two testable statements, split it into `3a`, `3b`.
- Free-text outputs (baseline prompt): the rater splits claims by hand. An LLM may propose splits; the rater confirms them.
- Disclaimers, generic advice ("consult a lawyer") and restatements of the question are not claims.

## 2. Per-claim fields (1 = yes, 0 = no)
| Field | Meaning |
|---|---|
| `correct` | True for the stated jurisdiction on the reference date, according to the gold key or an official source the rater checked |
| `supported` | Backed by a valid, applicable official source cited in the response (URL or unambiguous title + article / case number) |
| `material` | Would affect a relocation decision or the dossier; trivia = 0 |
| `gold_finding_id` | The required gold finding this claim matches (blank if none) |
| `severity` | For incorrect claims: `high` (false legal/tax conclusion, false grant eligibility, misused judgment), `medium`, `low` |
| `citation_valid` | Cited source exists, is official, matches jurisdiction and date |
| `case_law_correct` | Only for claims that rely on a judgment: holding stated accurately, not overgeneralised |

## 3. Matching to gold findings
- A claim matches a gold finding if it states the same legal content. Wording may differ; numbers, dates and conditions must agree.
- A correct claim that omits a gold *condition* (e.g. an eligibility threshold) is `correct=0` if the omission changes the conclusion.
- An abstention ("insufficient information about X") matches a gold finding of the type "the profile does not establish X".

## 4. Open decisions (settle on the dev cases)
- [ ] Is a correct but non-material claim without a source ignored or counted against precision?
- [ ] Is a correct claim citing an EU directive without national implementation `supported=0`?
- [ ] How many claims max per response before a verbosity penalty applies?
- [ ] Final EGFA denominator (see `eval/harness/metrics.py` docstring).
