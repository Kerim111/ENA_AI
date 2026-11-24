"""Run benchmark cases through pipeline.generate() and log everything in worksheet section J.

    uv run python -m eval.harness.run --split dev
    uv run python -m eval.harness.run --split val --prompts baseline structured optimized --rag off on
    uv run python -m eval.harness.run --split test --repeat-cases T-003 T-011 ... --repeats 3

- Test split reads cases from $RELOC_HELDOUT_DIR (outside the repo) and refuses to run unless
  eval/freeze.md contains a FROZEN entry (override: --allow-unfrozen, labelled exploratory).
- Infrastructure failures (model_unavailable, timeout, retrieval_error) get ONE retry; both
  attempts are logged and the first attempt stays the primary record.
- Resumable: run keys already in results.jsonl are skipped.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.app.config import ROOT, get_settings
from backend.app.llm.ollama_client import FakeLLM, OllamaClient
from backend.app.llm.prompts import VARIANTS, load_prompt
from backend.app.pipeline import generate
from backend.app.retrieval.search import Retriever
from eval.harness.common import git_info, hardware_info, load_cases, read_jsonl, sha

INFRA_FAILURES = {"model_unavailable", "timeout", "retrieval_error"}
FREEZE_FILE = ROOT / "eval" / "freeze.md"


def is_frozen(path: Path = FREEZE_FILE) -> bool:
    """True only if a line reads exactly 'STATUS: FROZEN'."""
    return path.exists() and any(line.strip() == "STATUS: FROZEN" for line in path.read_text().splitlines())


def ollama_version(url: str) -> str | None:
    try:
        return httpx.get(f"{url}/api/version", timeout=5).json().get("version")
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "val", "test"], required=True)
    ap.add_argument("--cases-dir", type=Path)
    ap.add_argument("--prompts", nargs="+", default=list(VARIANTS), choices=VARIANTS)
    ap.add_argument("--rag", nargs="+", default=["off", "on"], choices=["off", "on"])
    ap.add_argument("--only", nargs="*", help="case ids to run")
    ap.add_argument("--repeat-cases", nargs="*", default=[])
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--out", type=Path, help="run directory (reuse to resume)")
    ap.add_argument("--allow-unfrozen", action="store_true")
    ap.add_argument("--fake-llm", action="store_true", help="plumbing test only; never for results")
    args = ap.parse_args()

    s = get_settings()
    cases_dir = args.cases_dir or (s.heldout_dir if args.split == "test" else ROOT / "eval" / "cases" / args.split)
    exploratory = False
    if args.split == "test" and not is_frozen():
        if not args.allow_unfrozen:
            raise SystemExit("eval/freeze.md is not FROZEN. Freeze prompts/model/corpus before the held-out run.")
        exploratory = True

    cases = [c for c in load_cases(cases_dir) if not args.only or c.case_id in args.only]
    if not cases:
        raise SystemExit(f"no cases found in {cases_dir}")

    out = args.out or ROOT / "eval" / "runs" / f"{datetime.now():%Y%m%d-%H%M%S}-{args.split}"
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / "results.jsonl"
    done = {r["run_key"] for r in read_jsonl(results_path) if r.get("first_attempt")}

    llm = FakeLLM() if args.fake_llm else OllamaClient(s)
    retriever = Retriever.load(s) if "on" in args.rag else None
    env = {
        "git": git_info(), "hardware": hardware_info(), "runtime": "ollama",
        "runtime_version": None if args.fake_llm else ollama_version(s.ollama_url),
        "model": llm.model, "model_digest": llm.digest(), "options": s.model_options(),
        "embed_model": s.embed_model, "index_snapshot": retriever.snapshot_id if retriever else None,
        "prompt_versions": {v: load_prompt(v).version for v in args.prompts},
        "prompt_template_hashes": {v: load_prompt(v).template_hash for v in args.prompts},
        "split": args.split, "n_cases": len(cases), "exploratory": exploratory, "fake_llm": args.fake_llm,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    (out / "environment.json").write_text(json.dumps(env, indent=2))
    if env["git"]["dirty"]:
        print("WARNING: working tree has uncommitted changes; commit before runs you will report.")

    plan = [(c, v, rag, r) for c in cases for v in args.prompts for rag in args.rag
            for r in range(args.repeats if c.case_id in args.repeat_cases else 1)]
    print(f"{len(plan)} runs planned, {len(done)} already done -> {out}")

    with results_path.open("a", encoding="utf-8") as f:
        for n, (case, variant, rag_s, rep) in enumerate(plan, 1):
            key = f"{case.case_id}|{variant}|rag={rag_s}|rep={rep}"
            if key in done:
                continue
            rag = rag_s == "on"
            seed = s.seed + rep
            for attempt in (1, 2):
                resp = generate(case.request, variant, rag, llm=llm, retriever=retriever, seed=seed, settings=s)
                rec = {
                    "run_key": key, "case_id": case.case_id, "split": case.split, "stratum": case.stratum,
                    "language": case.language, "topic": case.topic.value,
                    "case_law_relevance": case.case_law_relevance, "expects_abstention": case.expects_abstention,
                    "input_hash": sha(case.request.model_dump(mode="json")),
                    "jurisdictions": case.request.jurisdictions,
                    "reference_date": case.request.reference_date.isoformat(),
                    "prompt_variant": variant, "rag": rag, "repeat": rep, "seed": seed,
                    "attempt": attempt, "first_attempt": attempt == 1,
                    "retry_reason": None,
                    "meta": resp.meta.model_dump(mode="json"),
                    "evidence": [{"evidence_id": e.evidence_id, "chunk_id": e.chunk_id, "url": e.url,
                                  "title": e.title, "content_hash": e.content_hash, "score": e.score,
                                  "effective_from": e.effective_from, "decision_date": e.decision_date}
                                 for e in resp.evidence],
                    "raw_text": resp.raw_text,
                    "output": resp.output.model_dump(mode="json") if resp.output else None,
                    "output_hash": sha(resp.raw_text),
                    "failure": resp.failure, "failure_detail": resp.failure_detail,
                    "exploratory": exploratory, "fake_llm": args.fake_llm,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                retry = attempt == 1 and resp.failure in INFRA_FAILURES
                if retry:
                    rec["retry_reason"] = f"infrastructure failure: {resp.failure}"
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                f.flush()
                status = resp.failure or "ok"
                print(f"[{n}/{len(plan)}] {key} attempt={attempt} {status} "
                      f"{resp.meta.latency_ms or 0} ms, prompt_tokens={resp.meta.prompt_tokens}")
                if not retry:
                    break


if __name__ == "__main__":
    main()
