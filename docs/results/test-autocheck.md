# Automatic checks: cloud-test-20261211-1139

Deterministic checks against official sources (CELLAR, URL resolution). They measure fabricated or unverifiable references and grounding, not legal correctness.

## Reference validity (all prompt variants, raw model output)

Invalid = fabricated (case number or act that does not exist, URL that does not resolve) + misidentified (real number cited as the wrong kind of act).

| Condition | Runs | Failed | Refs | Invalid | Invalid % | Runs w/ fabrication | Fake cases | Fake acts | Wrong act type | Broken URLs | Unchecked URLs | URLs not on a known official host |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline|rag=off | 12 | 0 | 19 | 7 | 37% | 2 | 2/7 | 0/8 | 3 | 2/4 | 1 | 1 |
| baseline|rag=on | 12 | 0 | 23 | 0 | 0% | 0 | 0/8 | 0/15 | 0 | 0/0 | 0 | 0 |
| optimized|rag=off | 12 | 1 | 46 | 27 | 59% | 10 | 0/2 | 0/0 | 0 | 27/44 | 10 | 17 |
| optimized|rag=on | 12 | 0 | 64 | 0 | 0% | 0 | 0/6 | 0/20 | 0 | 0/38 | 0 | 0 |
| structured|rag=off | 12 | 2 | 34 | 15 | 44% | 6 | 1/4 | 0/1 | 1 | 13/29 | 9 | 8 |
| structured|rag=on | 12 | 0 | 88 | 8 | 9% | 2 | 0/11 | 0/17 | 0 | 8/60 | 0 | 8 |

## Grounding of structured findings (structured and optimized prompts)

| Condition | JSON valid | Findings | Grounded % | Self-labelled supported | Over-claimed % | Case-law entries | Case law grounded | Case law misattributed | Amounts traceable | Coverage |
|---|---|---|---|---|---|---|---|---|---|---|
| optimized|rag=off | 100% | 75 | 0% | 62 | 100% | 8 | 0 | 0 | 0/31 | 67% |
| optimized|rag=on | 100% | 109 | 100% | 81 | 0% | 4 | 4 | 0 | 2/5 | 36% |
| structured|rag=off | 100% | 92 | 0% | 68 | 100% | 3 | 0 | 3 | 0/0 | 60% |
| structured|rag=on | 100% | 151 | 26% | 115 | 65% | 15 | 15 | 0 | 0/0 | 49% |

## Paired comparison: invalid references per run, RAG on minus off (per case)

| Prompt | Cases | Mean off | Mean on | Mean difference | 95% bootstrap CI | Better / worse / tied |
|---|---|---|---|---|---|---|
| baseline | 12 | 0.58 | 0.00 | -0.58 | [-1.25, +0.00] | 3 / 0 / 9 |
| optimized | 11 | 2.45 | 0.00 | -2.45 | [-3.55, -1.45] | 10 / 0 / 1 |
| structured | 10 | 1.50 | 0.80 | -0.70 | [-1.30, -0.10] | 5 / 1 / 4 |

## Cases that expect abstention (jurisdiction outside the corpus, or too vague)

| Condition | Cases | Confident 'supported' claims | Flagged missing evidence |
|---|---|---|---|
| optimized|rag=off | 2 | 17 | 2/2 |
| optimized|rag=on | 2 | 1 | 2/2 |
| structured|rag=on | 2 | 1 | 2/2 |

## Cost

| Condition | Median latency (s) | Median output tokens |
|---|---|---|
| baseline|rag=off | 19.92 | 2388.00 |
| baseline|rag=on | 19.38 | 2137.50 |
| optimized|rag=off | 16.58 | 1937.00 |
| optimized|rag=on | 30.90 | 3292.00 |
| structured|rag=off | 15.32 | 1791.50 |
| structured|rag=on | 23.92 | 2541.00 |

## Repeat stability (same case and condition, different seeds)

| Case | Condition | Runs | Findings per run | Invalid refs per run | Failures |
|---|---|---|---|---|---|
| T-002 | optimized|rag=off | 3 | [5, 4, 3] | [1, 4, 1] | 0 |
| T-002 | optimized|rag=on | 3 | [9, 15, 7] | [0, 0, 0] | 0 |
| T-004 | optimized|rag=off | 3 | [3, 6, 6] | [0, 2, 3] | 0 |
| T-004 | optimized|rag=on | 3 | [13, 15, 15] | [0, 0, 0] | 0 |
| T-008 | optimized|rag=off | 3 | [6, 6, 6] | [1, 5, 4] | 0 |
| T-008 | optimized|rag=on | 3 | [7, 10, 15] | [0, 0, 0] | 0 |
