# Benchmark freeze record

STATUS: FROZEN

The test run refuses to start until this file contains the line `STATUS: FROZEN`.
Any change to prompts, model, options, corpus or checks after this point is post-hoc exploratory.

| Item | Value |
|---|---|
| Freeze date | 2026-12-11 |
| Git commit | the commit that adds this file (see `git log -- eval/freeze.md`); recorded again in each run's `environment.json` |
| Model + digest | `qwen3:8b`, `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` (Ollama 0.40.18) |
| Model options | num_ctx 16384, num_predict 8192, temperature 0.3, top_p 0.8, seed 42 (+ repeat index), thinking off |
| Output schema limits | JSON schema sent to the model is bounded (`pipeline.bounded_schema`): max 15 findings, 3 case-law entries per finding, 6 items in other lists (10 for checklist / questions); max string lengths (e.g. claim 600 chars). Field names and types unchanged. |
| Embedding model | `bge-m3` |
| Index snapshot id | `20261124-50104dceba` (1,598 chunks from 19 official sources) |
| Retrieval | hybrid BM25 + bge-m3, RRF k=60, per-topic queries, k=14, max 2 chunks per document, min relative score 0.4 |
| Prompt variants (all reported, none selected) | baseline v1 `f3d421c3c9b58b0a`, structured v3 `f43dbf1b9b979a7d`, optimized v4 `a07dd5a335b5d795` |
| Measures | `eval/harness/autocheck.py` at this commit (deterministic reference checks; see worksheet E.1). Human rubric `eval/rubric.md` draft v0 not applied: no gold keys |
| Test cases / repeat cases | 12 (`eval/cases/test`, T-001 – T-012) / 3 (T-002, T-004, T-008: optimized, RAG off/on, 3 seeds) |
| Hardware | Development runs: MacBook (Apple silicon, Metal). Test run: rented NVIDIA RTX 4090 (Runpod) with the same Ollama version and model digests, via `cloud/run_benchmark.sh`. Outputs are not bit-identical across hardware, so all test runs use the same machine. |
| Exclusion rules | None for the reference checks. Failed runs (truncation, invalid JSON, model unavailable) stay in the failure counts and are left out of per-answer reference counts. Infrastructure failures get one retry; the first attempt is the primary record. |
| Prepared by | Claude Code for Kerim Alp Özkan, 2026-12-11. Not yet reviewed by Joel Siso Giribet. |
