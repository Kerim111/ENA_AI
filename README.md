# EU Company Relocation Assistant

Evidence-grounded AI for EU cross-border company-relocation pre-feasibility. Course project by
Kerim Alp Özkan and Joel Siso Giribet. Research design: [docs/worksheet.md](docs/worksheet.md).
Agent conventions: [CLAUDE.md](CLAUDE.md).

**Demo video (3:24):** https://youtu.be/3lrrFl-5ysg

## Setup

```bash
uv sync
brew install ollama && ollama serve        # separate terminal
ollama pull qwen3:8b                       # ~5.2 GB
ollama pull bge-m3                         # ~1.2 GB
```

## Build the corpus

```bash
uv run python -m ingest.fetch              # downloads enabled sources in ingest/sources.yaml
uv run python -m ingest.build_index        # chunks + embeds -> data/index/<snapshot>, sets CURRENT
```

## Run the web app

```bash
RELOC_MOCK=1 uv run uvicorn backend.app.main:app --reload   # API with fake findings, no model needed
uv run uvicorn backend.app.main:app --reload                # API with the real model + index
cd frontend && npm install && npm run dev                   # http://localhost:5173 (proxies /api to :8000)
```

API: `POST /api/analyze` (AnalyzeRequest -> AnalyzeResponse), `POST /api/viability`, `GET /api/viability/weights`,
`POST /api/dossier?format=md|html` (body `{analysis, viability?}`), `GET /api/indicators`, `POST /api/rank`,
`GET /api/jurisdictions`, `GET /api/health`.

The app flow is: company profile -> findings (grouped by jurisdiction and pillar, with amounts quoted from sources,
case-law cards, retrieved sources) -> **Viability & costs** -> Legal Review Dossier (Markdown, HTML, print to PDF).

### Two pillars, six criteria

A move is analysed from two angles. Research (retrieval + model) and the cost calculation both use them.

| Pillar | Criterion | Fixed weight |
|---|---|---|
| A. Legal environment of the destination | Taxation | 30 |
| | Subsidies & incentives | 15 |
| | Industry regulation | 15 |
| B. Cost of moving | Legal transfer costs | 10 |
| | Exit / entry charges (exit tax, repayment of aid) | 15 |
| | Relocation costs | 15 |

The **euro figures are the result**: one-off cost, yearly effect, net effect over the horizon and payback, each
compared with staying. Every line item says where its number comes from: a statutory rate (`indicators.yaml`),
a figure the user entered, or a labelled planning assumption (`viability/assumptions.yaml`). The model never
supplies numbers to the totals; amounts it quotes from sources are shown for review only. The weighted score
(0-10, 5 = same as staying) is a reference. All criteria share one euro scale, so the score follows the money.
Company figures entered in the Viability tab are never sent to the model.

## Evaluate

```bash
uv run python -m eval.harness.run --split dev                     # all 3 prompts x RAG off/on
uv run python -m eval.harness.blind eval/runs/<run> --raters KO JS
uv run python -m eval.harness.metrics eval/runs/<run> --scores blind/KO/claims.csv --second blind/JS/claims.csv
```

Automatic reference checks (no gold keys needed) and the chart:

```bash
uv run python -m eval.harness.autocheck eval/runs/<run>   # CELLAR + link checks -> autocheck.md
uv run python -m eval.harness.chart eval/runs/<run>       # invalid_refs.svg
```

The frozen test run used a rented GPU: `bash cloud/make_bundle.sh` on the Mac, then `bash cloud/run_benchmark.sh`
on the server (see the comments in both scripts).

Gold keys (`$RELOC_GOLD_DIR`, default `~/study-private/gold`) and held-out cases (`$RELOC_HELDOUT_DIR`,
default `~/study-private/heldout`) are kept outside the repo. Template: `eval/gold_template.yaml`.
The held-out run refuses to start until `eval/freeze.md` says `STATUS: FROZEN`.

## Results (test run, 11 December 2026)

12 fictional test cases × 3 prompts × RAG off/on, `qwen3:8b`, frozen setup (`eval/freeze.md`, commit `b7eea0e`).
Measure: references the model cites that do not exist (fake CJEU case numbers, wrong or non-existent EU acts,
dead links), checked automatically against CELLAR and by resolving the links. This measures fabrication, not
legal correctness; no human correctness rating was done.

| Prompt | Invalid refs per answer, RAG off | RAG on | Paired difference (95% CI) |
|---|---|---|---|
| baseline | 0.58 | 0.00 | −0.58 [−1.25, 0.00] |
| structured | 1.50 | 0.67 | −0.70 [−1.30, −0.10] |
| optimized | 2.45 | 0.00 | −2.45 [−3.55, −1.45] |

![Invalid references per answer](docs/results/invalid_refs.svg)

Retrieval removed fabricated references for two of three prompts. It also made answers narrower: optimized covers
36% of the jurisdiction × topic cells with RAG against 67% without. Full tables: `docs/results/test-autocheck.md`;
discussion and limitations: `docs/worksheet.md` sections K–O.

## Status

| Area | Owner | State |
|---|---|---|
| Schemas contract, config | both | done |
| Ollama client, versioned prompts, pipeline | Kerim | done; bounded output schema against repetition loops |
| Corpus: 6 EU acts, 7 CJEU judgments, DE (GmbHG, KStG), IE (Companies Act, Revenue), NL, CZ (CzechInvest) | both | fetched; every source `metadata_verified: false` |
| Manual downloads: CZ acts (e-Sbirka), SK (Slov-Lex), EE (Riigi Teataja), NL BW Boek 2 | both | TODO (portals block scripts) |
| Hybrid retrieval (BM25 + bge-m3, RRF, jurisdiction/date filters) | Kerim | done, used in the test run |
| Eval harness: run / blind / metrics, freeze guard | Kerim | done |
| API, viability & cost engine (two pillars, fixed weights), dossier rendering | Joel | done |
| Planning assumptions (legal transfer, relocation cost ranges) | both | placeholders, replace with real quotes |
| Ranking indicators (CIT rate, min. share capital) | Joel | values entered, all `verified: false` |
| Frontend: profile, findings, viability & costs, dossier | Joel | done |
| Privacy: local-only model guard, egress canary test | Joel | done |
| Dev / test cases | both | 6 dev + 12 test (fictional, drafted by Claude Code, frozen before the run) |
| Test run + automatic reference checks | Kerim | done, see Results |
| Gold keys, blind human correctness rating (EGFA) | both | not done |
| Review of `eval/freeze.md` by Joel | Joel | TODO |
