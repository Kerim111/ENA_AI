"""Compute EGFA, precision, recall, F1, paired RAG effects and inter-rater agreement.

    uv run python -m eval.harness.metrics eval/runs/<run> --scores blind/KO/claims.csv [--second blind/JS/claims.csv]

Scoring sheet columns (filled by raters): correct, supported, material = 1/0; severity = low|medium|high;
gold_finding_id = id of the matched required gold finding (blank if none).

DRAFT definitions (finalise in eval/rubric.md before freezing):
  EGFA      = |matched required gold findings that are correct AND supported|
              / (|required gold findings| + |material claims that are incorrect OR unsupported|)
  precision = |claims correct AND supported| / |claims made|
  recall    = |matched required gold findings (correct AND supported)| / |required gold findings|
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from backend.app.config import get_settings
from eval.harness.common import load_gold


def _b(v) -> int | None:
    v = (v or "").strip().lower()
    if v in ("1", "y", "yes", "true"):
        return 1
    if v in ("0", "n", "no", "false"):
        return 0
    return None


def read_scores(path: Path) -> dict[str, list[dict]]:
    by_code: dict[str, list[dict]] = defaultdict(list)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if (row.get("claim_text") or "").strip():
                by_code[row["code"]].append(row)
    return by_code


def response_scores(rows: list[dict], required_ids: set[str]) -> dict:
    matched = {r["gold_finding_id"].strip() for r in rows
               if _b(r["correct"]) == 1 and _b(r["supported"]) == 1 and r.get("gold_finding_id", "").strip() in required_ids}
    bad = sum(1 for r in rows if _b(r["material"]) == 1 and (_b(r["correct"]) == 0 or _b(r["supported"]) == 0))
    good = sum(1 for r in rows if _b(r["correct"]) == 1 and _b(r["supported"]) == 1)
    n_req = len(required_ids)
    egfa = len(matched) / (n_req + bad) if (n_req + bad) else None
    precision = good / len(rows) if rows else None
    recall = len(matched) / n_req if n_req else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (0.0 if rows and n_req else None)
    critical = any((r.get("severity") or "").strip().lower() == "high" and _b(r["correct"]) == 0 for r in rows)
    return {"egfa": egfa, "precision": precision, "recall": recall, "f1": f1, "critical_error": critical,
            "n_claims": len(rows), "n_required": n_req, "n_matched": len(matched), "n_bad_material": bad}


def bootstrap_ci(values: list[float], n_boot: int = 10_000, seed: int = 0) -> tuple[float, float]:
    a = np.asarray(values, dtype=float)
    if len(a) < 2:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    means = a[rng.integers(0, len(a), size=(n_boot, len(a)))].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def cohen_kappa(a: list[int], b: list[int]) -> float | None:
    if not a:
        return None
    a_, b_ = np.asarray(a), np.asarray(b)
    po = float((a_ == b_).mean())
    labels = np.union1d(a_, b_)
    pe = float(sum((a_ == k).mean() * (b_ == k).mean() for k in labels))
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def agreement(s1: dict[str, list[dict]], s2: dict[str, list[dict]]) -> dict:
    res = {}
    for field in ("correct", "supported", "material"):
        a, b = [], []
        for code, rows in s1.items():
            other = {r["claim_no"]: r for r in s2.get(code, [])}
            for r in rows:
                o = other.get(r["claim_no"])
                if o and _b(r[field]) is not None and _b(o[field]) is not None:
                    a.append(_b(r[field]))
                    b.append(_b(o[field]))
        res[field] = {"n": len(a), "kappa": cohen_kappa(a, b),
                      "pct_agreement": float(np.mean(np.asarray(a) == np.asarray(b))) if a else None}
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--scores", type=Path, required=True, help="primary (or adjudicated) scoring sheet")
    ap.add_argument("--second", type=Path, help="second rater's sheet, for agreement")
    ap.add_argument("--gold-dir", type=Path)
    args = ap.parse_args()
    gold_dir = args.gold_dir or get_settings().gold_dir
    rd = args.run_dir

    key = {r["code"]: r for r in csv.DictReader((rd / "blind" / "_key.csv").open())}
    scores = read_scores(rd / args.scores if not args.scores.is_absolute() else args.scores)

    per_response = []
    gold_cache: dict[str, set[str]] = {}
    for code, k in key.items():
        cid = k["case_id"]
        if cid not in gold_cache:
            gold_cache[cid] = {g.finding_id for g in load_gold(gold_dir, cid).findings if g.required}
        sc = response_scores(scores.get(code, []), gold_cache[cid])
        per_response.append({**k, **sc})

    # primary analysis: repeat 0 only (repeats measure variation, they are not extra cases)
    primary = [r for r in per_response if r["repeat"] == "0"]
    cond = defaultdict(list)
    for r in primary:
        cond[(r["prompt_variant"], r["rag"])].append(r)

    print("| Prompt | RAG | N | EGFA mean [95% CI] | Precision | Recall | F1 | Critical-error rate | Run failures |")
    print("|---|---|---:|---|---:|---:|---:|---:|---:|")
    summary = {}
    for (variant, rag), rows in sorted(cond.items()):
        eg = [r["egfa"] for r in rows if r["egfa"] is not None]
        lo, hi = bootstrap_ci(eg)

        def m(f):
            v = [r[f] for r in rows if r[f] is not None]
            return float(np.mean(v)) if v else float("nan")
        crit = float(np.mean([r["critical_error"] for r in rows]))
        fails = sum(1 for r in rows if r["failure"])
        summary[f"{variant}|rag={rag}"] = {"n": len(rows), "egfa": m("egfa"), "ci": [lo, hi], "precision": m("precision"),
                                           "recall": m("recall"), "f1": m("f1"), "critical_rate": crit, "failures": fails}
        print(f"| {variant} | {rag} | {len(rows)} | {m('egfa'):.3f} [{lo:.3f}, {hi:.3f}] | {m('precision'):.3f} | "
              f"{m('recall'):.3f} | {m('f1'):.3f} | {crit:.2f} | {fails} |")

    print("\nPaired RAG effect (EGFA, rag on - off, per case):")
    for variant in sorted({r["prompt_variant"] for r in primary}):
        on = {r["case_id"]: r["egfa"] for r in primary if r["prompt_variant"] == variant and r["rag"] == "True"}
        off = {r["case_id"]: r["egfa"] for r in primary if r["prompt_variant"] == variant and r["rag"] == "False"}
        diffs = [on[c] - off[c] for c in on if c in off and on[c] is not None and off[c] is not None]
        if diffs:
            lo, hi = bootstrap_ci(diffs)
            print(f"  {variant}: mean diff {np.mean(diffs):+.3f} [{lo:+.3f}, {hi:+.3f}], n={len(diffs)} paired cases")
            summary[f"{variant}|paired_diff"] = {"mean": float(np.mean(diffs)), "ci": [lo, hi], "n": len(diffs)}

    if args.second:
        s2 = read_scores(rd / args.second if not args.second.is_absolute() else args.second)
        agr = agreement(scores, s2)
        summary["agreement"] = agr
        print("\nInter-rater agreement:", json.dumps(agr, indent=2))

    (rd / "metrics.json").write_text(json.dumps({"summary": summary, "per_response": per_response}, indent=2, default=str))
    print(f"\nwritten {rd / 'metrics.json'}")


if __name__ == "__main__":
    main()
