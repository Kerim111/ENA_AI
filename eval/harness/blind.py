"""Make blinded scoring packets from a run directory.

    uv run python -m eval.harness.blind eval/runs/<run> --raters KO JS

Writes:
  <run>/blind/_key.csv                 code -> condition (raters must NOT open this)
  <run>/blind/<rater>/responses.md     responses in a rater-specific random order, condition hidden
  <run>/blind/<rater>/claims.csv       scoring sheet (one row per claim) to fill in

Only first-attempt records are scored (worksheet section I). Every response gets the same code for
all raters, so ratings can be compared for Cohen's kappa. Evidence ids are stripped from what raters
see because they would reveal the RAG condition; cited source URLs stay, because they are scored.
"""

from __future__ import annotations

import argparse
import csv
import random
import secrets
from pathlib import Path

from eval.harness.common import read_jsonl

CLAIM_COLUMNS = ["code", "case_id", "claim_no", "jurisdiction", "claim_text", "cited_source",
                 "gold_finding_id", "correct", "supported", "material", "severity", "citation_valid",
                 "case_law_correct", "notes", "rater"]


def render_response(code: str, rec: dict) -> str:
    lines = [f"## Response {code}  (case {rec['case_id']})", ""]
    if rec.get("failure"):
        lines.append(f"**RUN FAILURE:** {rec['failure']}")
    out = rec.get("output")
    if not out:
        lines += ["```text", rec.get("raw_text", "").strip(), "```", ""]
        return "\n".join(lines)
    for i, f in enumerate(out.get("findings", []), 1):
        lines.append(f"**{i}. [{f['jurisdiction']} / {f['topic']}] {f['claim']}**")
        # 'status' and 'evidence_id' are hidden: after pipeline safeguards they reveal the RAG condition.
        for k in ("source_title", "source_url", "effective_date", "evidence_excerpt", "amount_text", "cost_effect", "recurrence"):
            if f.get(k):
                lines.append(f"- {k}: {f[k]}")
        for k in ("applicability_conditions", "missing_information", "follow_up_actions"):
            if f.get(k):
                lines.append(f"- {k}: " + "; ".join(f[k]))
        for cl in f.get("related_case_law", []):
            lines.append(f"- case law: {cl.get('court')} {cl.get('case_id')} ({cl.get('decision_date')}): "
                         f"{cl.get('relevant_holding')} | implication: {cl.get('practical_implication')} | "
                         f"limits: {cl.get('applicability_limitations')}")
        lines.append("")
    if out.get("dossier_checklist"):
        lines += ["Checklist: " + "; ".join(out["dossier_checklist"])]
    if out.get("unresolved_questions"):
        lines += ["Unresolved: " + "; ".join(out["unresolved_questions"]), ""]
    return "\n".join(lines)


def claim_rows(code: str, rec: dict, rater: str) -> list[dict]:
    out = rec.get("output")
    base = {"code": code, "case_id": rec["case_id"], "rater": rater}
    if not out:  # free text: rater splits claims by hand (an LLM may propose splits; human confirms)
        return [{**base, "claim_no": n} for n in range(1, 11)]
    rows = []
    for n, f in enumerate(out.get("findings", []), 1):
        rows.append({**base, "claim_no": n, "jurisdiction": f["jurisdiction"], "claim_text": f["claim"],
                     "cited_source": f.get("source_url") or f.get("source_title") or ""})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--raters", nargs="+", required=True, help="rater codes, e.g. KO JS")
    ap.add_argument("--seed", type=int, default=20261124)
    args = ap.parse_args()

    recs = [r for r in read_jsonl(args.run_dir / "results.jsonl") if r.get("first_attempt")]
    if not recs:
        raise SystemExit("no first-attempt records found")
    bdir = args.run_dir / "blind"
    bdir.mkdir(exist_ok=True)

    used: set[str] = set()
    coded = []
    for r in recs:
        code = secrets.token_hex(3).upper()
        while code in used:
            code = secrets.token_hex(3).upper()
        used.add(code)
        coded.append((code, r))
    with (bdir / "_key.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "run_key", "case_id", "prompt_variant", "rag", "repeat", "failure"])
        for code, r in coded:
            w.writerow([code, r["run_key"], r["case_id"], r["prompt_variant"], r["rag"], r["repeat"], r["failure"]])

    for i, rater in enumerate(args.raters):
        order = coded[:]
        random.Random(args.seed + i).shuffle(order)
        rdir = bdir / rater
        rdir.mkdir(exist_ok=True)
        (rdir / "responses.md").write_text(
            "# Blinded responses\n\nScore against the gold key only. Do not open ../_key.csv.\n\n"
            + "\n\n---\n\n".join(render_response(c, r) for c, r in order), encoding="utf-8")
        with (rdir / "claims.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=CLAIM_COLUMNS)
            w.writeheader()
            for c, r in order:
                w.writerows(claim_rows(c, r, rater))
        print(f"{rater}: {len(order)} responses -> {rdir}")


if __name__ == "__main__":
    main()
