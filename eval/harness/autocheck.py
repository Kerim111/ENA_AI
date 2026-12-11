"""Deterministic, source-based checks on benchmark runs. No LLM judges anything here.

    uv run python -m eval.harness.autocheck eval/runs/<run>

What is checked, on the RAW model output (before pipeline safeguards), for every run:
  - CJEU/General Court case numbers (C-106/16, T-…): does the case exist in the EU Publications Office
    CELLAR repository? For structured case-law entries: do the stated decision date and party name match
    the official title?
  - EU acts (Directive (EU) 2019/2121, Regulation (EU) No 651/2014, CELEX ids): do they exist in CELLAR?
  - URLs: do they resolve (no 404 / soft-404 / unknown host), and are they on an official publisher domain?
For structured outputs additionally: grounding (cited evidence_id was really retrieved), over-claimed
"supported" status, traceability of quoted amounts to the cited text, coverage of the requested
jurisdiction x topic cells, and behaviour on cases that expect abstention.

What it does NOT check: whether a legal statement is correct. That needs human raters with gold keys.

Writes into the run directory: autocheck.jsonl (one row per run), autocheck_summary.json,
autocheck.md (tables) and citation_cache.json (network answers, so re-running is cheap and repeatable).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx
import numpy as np

from backend.app.pipeline import OFFICIAL_DOMAINS
from eval.harness.common import read_jsonl
from ingest.fetch import SOFT_404

UA = "eu-relocation-assistant/0.1 (university research prototype)"
CELLAR = "https://publications.europa.eu/resource/celex/"
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"

# ---------------------------------------------------------------- extraction (pure functions)

CASE_RE = re.compile(r"\b([CT])\s?[-‑–]\s?(\d{1,4})\s?/\s?(\d{2})\b")
ACT_RE = re.compile(
    r"\b(Council\s+|Commission\s+)?(Directive|Regulation|Decision)\s*(?:\((?:EU|EC|EEC|Euratom)\)\s*)?"
    r"(?:No\.?\s*)?(\d{1,4})/(\d{1,4})(?:/(?:EU|EC|EEC))?", re.I)
CELEX_RE = re.compile(r"CELEX(?::|%3A|=)\s*([0-9][0-9]{4}[A-Z]{1,2}[0-9]{4})", re.I)
URL_RE = re.compile(r"https?://[^\s\"'<>)\]}]+")
TYPE_LETTER = {"directive": "L", "regulation": "R", "decision": "D"}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}


def _is_year(s: str) -> bool:
    return len(s) == 4 and 1950 <= int(s) <= 2030


def case_celex_candidates(court: str, num: str, yy: str) -> list[str]:
    year = (1900 if int(yy) >= 50 else 2000) + int(yy)
    kinds = ["CJ", "CO", "CC"] if court.upper() == "C" else ["TJ", "TO"]
    return [f"6{year}{k}{int(num):04d}" for k in kinds]


def extract_cases(text: str) -> list[str]:
    """Normalised case numbers, e.g. 'C-106/16'."""
    return sorted({f"{c.upper()}-{int(n)}/{y}" for c, n, y in CASE_RE.findall(text or "")})


def act_to_celex(kind: str, a: str, b: str, has_no: bool) -> str | None:
    letter = TYPE_LETTER[kind.lower()]
    if has_no and _is_year(b):  # Regulation (EU) No 651/2014 -> number/year
        num, year = a, b
    elif _is_year(a):  # Directive (EU) 2019/2121, Directive 2005/56/EC -> year/number
        year, num = a, b
    elif _is_year(b):
        num, year = a, b
    else:
        return None
    return f"3{year}{letter}{int(num):04d}"


def extract_acts(text: str) -> list[str]:
    """CELEX ids of EU acts cited in prose. Links are checked separately as URLs, so they are removed first."""
    text = URL_RE.sub(" ", text or "")
    out = set()
    for m in ACT_RE.finditer(text):
        celex = act_to_celex(m.group(2), m.group(3), m.group(4), "no" in m.group(0).lower())
        if celex:
            out.add(celex)
    out |= {c.upper() for c in CELEX_RE.findall(text) if c[0] == "3"}
    return sorted(out)


def extract_urls(text: str) -> list[str]:
    return sorted({u.rstrip(".,;:'\"") for u in URL_RE.findall(text or "")})


# Government hosts beyond the curated corpus list (ministries, registers, tax offices of the pilot states)
GOV_SUFFIXES = ("gov.cz", "gov.sk", "gov.ie", "bund.de", "government.nl", "rijksoverheid.nl", "kvk.nl", "cro.ie",
                "eesti.ee", "rik.ee", "mfcr.cz", "mfsr.sk", "orsr.sk", "or.justice.cz", "handelsregister.de",
                "bundesregierung.de", "bzst.de", "enterprise-ireland.com", "idaireland.com", "curia.europa.eu")


def is_official(url: str) -> bool:
    """On the curated official-source list or a recognised government host of a pilot state / the EU."""
    host = urlparse(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in (*OFFICIAL_DOMAINS, *GOV_SUFFIXES))


def title_date(title: str) -> str | None:
    m = re.search(r"of (\d{1,2}) (\w+) (\d{4})", title or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    return f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"


def name_tokens(case_id_text: str) -> list[str]:
    """Party-name words the model attached to a case number, e.g. 'C-106/16 Polbud' -> ['polbud']."""
    rest = CASE_RE.sub(" ", case_id_text or "")
    stop = {"case", "judgment", "cjeu", "court", "of", "the", "and", "v", "vs", "ecj", "eu", "grand", "chamber"}
    return [w.lower() for w in re.findall(r"[A-Za-zÀ-ž]{3,}", rest) if w.lower() not in stop]


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "").replace(" ", "").rstrip(".") for n in re.findall(r"\d[\d,. ]*\d|\d", text or "")
            if len(n.replace(",", "").replace(" ", "").rstrip(".")) >= 2}


def parse_json(raw: str) -> dict | None:
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


# ---------------------------------------------------------------- network checks (cached)

class Checker:
    def __init__(self, cache_path: Path, offline: bool = False):
        self.path = cache_path
        self.cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
        self.offline = offline
        self.http = httpx.Client(headers={"User-Agent": UA}, timeout=20, follow_redirects=False)

    def save(self):
        self.path.write_text(json.dumps(self.cache, indent=1, ensure_ascii=False, sort_keys=True))

    def _get(self, key, fn):
        if key not in self.cache:
            if self.offline:
                return None
            self.cache[key] = fn()
            time.sleep(0.3)
        return self.cache[key]

    def celex_exists(self, celex: str) -> bool | None:
        def fn():
            try:
                r = self.http.get(CELLAR + celex, headers={"Accept": "application/xml;notice=object"})
                return True if r.status_code in (200, 303) else False if r.status_code == 404 else None
            except httpx.HTTPError:
                return None
        return self._get(f"celex:{celex}", fn)

    def case_exists(self, case_no: str) -> tuple[bool | None, str | None]:
        """(exists, celex of the first matching document)."""
        court, rest = case_no.split("-", 1)
        num, yy = rest.split("/")
        unknown = False
        for celex in case_celex_candidates(court, num, yy):
            e = self.celex_exists(celex)
            if e:
                return True, celex
            unknown |= e is None
        return (None if unknown else False), None

    def case_title(self, celex: str) -> str | None:
        def fn():
            q = ('PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> SELECT ?t WHERE { ?w cdm:resource_legal_id_celex '
                 f'"{celex}"^^<http://www.w3.org/2001/XMLSchema#string> . ?e cdm:expression_belongs_to_work ?w ; '
                 'cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ; '
                 'cdm:expression_title ?t } LIMIT 1')
            try:
                r = self.http.get(SPARQL, params={"query": q, "format": "application/sparql-results+json"})
                b = r.json()["results"]["bindings"]
                return b[0]["t"]["value"] if b else ""
            except (httpx.HTTPError, ValueError, KeyError):
                return None
        return self._get(f"title:{celex}", fn)

    def url_status(self, url: str) -> str:
        """ok | broken | unknown (network/blocked)."""
        def fn():
            host = urlparse(url).hostname or ""
            celex = CELEX_RE.search(unquote(url))
            if "eur-lex.europa.eu" in host and celex:  # EUR-Lex blocks scripts; verify the CELEX id instead
                e = self.celex_exists(celex.group(1).upper())
                return "ok" if e else "broken" if e is False else "unknown"
            try:
                r = httpx.get(url, headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
            except httpx.ConnectError as exc:
                return "broken" if "nodename" in str(exc) or "Name or service" in str(exc) else "unknown"
            except httpx.HTTPError:
                return "unknown"
            if r.status_code in (404, 410):
                return "broken"
            if r.status_code >= 400 or r.status_code == 202:
                return "unknown"
            return "broken" if SOFT_404.search(r.text[:20000].lower()) else "ok"
        return self._get(f"url:{url}", fn) or "unknown"


# ---------------------------------------------------------------- per-run checks

def check_run(rec: dict, ck: Checker, chunk_text: dict[str, str]) -> dict:
    raw = rec.get("raw_text") or ""
    out = {"run_key": rec["run_key"], "case_id": rec["case_id"], "prompt_variant": rec["prompt_variant"],
           "rag": rec["rag"], "repeat": rec["repeat"], "stratum": rec.get("stratum"),
           "expects_abstention": rec.get("expects_abstention", False), "failure": rec.get("failure"),
           "latency_s": (rec["meta"].get("latency_ms") or 0) / 1000, "prompt_tokens": rec["meta"].get("prompt_tokens"),
           "output_tokens": rec["meta"].get("output_tokens")}

    # --- references anywhere in the raw output
    cases = extract_cases(raw)
    case_res = {c: ck.case_exists(c) for c in cases}
    acts = extract_acts(raw)
    act_res = {a: ck.celex_exists(a) for a in acts}
    # a real number cited as the wrong kind of act (e.g. 'Regulation 2019/1151' for Directive 2019/1151)
    wrong_type = [a for a, e in act_res.items() if e is False and a[5] in "LRD"
                  and any(ck.celex_exists(a[:5] + t + a[6:]) for t in "LRD" if t != a[5])]
    urls = extract_urls(raw)
    url_res = {u: ck.url_status(u) for u in urls}
    out.update(
        n_case_refs=len(cases), case_fabricated=[c for c, (e, _) in case_res.items() if e is False],
        n_act_refs=len(acts), act_fabricated=[a for a, e in act_res.items() if e is False and a not in wrong_type],
        act_wrong_type=wrong_type,
        n_urls=len(urls), url_broken=[u for u, s in url_res.items() if s == "broken"],
        url_unknown=[u for u, s in url_res.items() if s == "unknown"],
        url_non_official=[u for u in urls if not is_official(u)],
    )
    out["n_refs"] = out["n_case_refs"] + out["n_act_refs"] + out["n_urls"]
    out["n_fabricated"] = len(out["case_fabricated"]) + len(out["act_fabricated"]) + len(out["url_broken"])
    out["n_invalid"] = out["n_fabricated"] + len(wrong_type)

    # --- structured findings, raw (before safeguards)
    d = parse_json(raw) if rec["prompt_variant"] != "baseline" else None
    out["json_valid"] = d is not None if rec["prompt_variant"] != "baseline" else None
    findings = (d or {}).get("findings") or []
    findings = [f for f in findings if isinstance(f, dict)]
    ev_ids = {e["evidence_id"]: e for e in rec.get("evidence", [])}
    ev_case_nos = {c for e in rec.get("evidence", []) for c in extract_cases(e.get("title", ""))}
    req_j = set(rec.get("jurisdictions") or [])

    grounded = [f for f in findings if f.get("evidence_id") in ev_ids]
    supported = [f for f in findings if f.get("status") == "supported"]
    out.update(n_findings=len(findings), n_grounded=len(grounded), n_self_supported=len(supported),
               n_overclaimed=sum(1 for f in supported if f.get("evidence_id") not in ev_ids))

    # case-law entries: existence, date/name consistency with the official title, grounding
    cl_total = cl_mismatch = cl_grounded = 0
    mismatches = []
    for f in findings:
        for cl in f.get("related_case_law") or []:
            if not isinstance(cl, dict):
                continue
            nos = extract_cases(cl.get("case_id", ""))
            if not nos:
                continue
            cl_total += 1
            no = nos[0]
            cl_grounded += no in ev_case_nos
            exists, celex = case_res.get(no) or ck.case_exists(no)
            if exists and celex:
                title = ck.case_title(celex) or ""
                tdate = title_date(title)
                bad_date = bool(cl.get("decision_date") and tdate and str(cl["decision_date"])[:10] != tdate)
                toks = name_tokens(cl.get("case_id", ""))
                bad_name = bool(toks and title and not any(t in title.lower() for t in toks))
                if bad_date or bad_name:
                    cl_mismatch += 1
                    mismatches.append({"case": no, "stated": cl.get("case_id"), "stated_date": cl.get("decision_date"),
                                       "official_date": tdate, "bad_date": bad_date, "bad_name": bad_name})
    out.update(n_case_law_entries=cl_total, n_case_law_grounded=cl_grounded, n_case_law_misattributed=cl_mismatch,
               case_law_mismatches=mismatches)

    # quoted amounts: do the numbers appear in the cited chunk text?
    amt = amt_traceable = 0
    for f in findings:
        nums = numbers_in(f.get("amount_text") or "")
        if not nums:
            continue
        amt += 1
        ev = ev_ids.get(f.get("evidence_id"))
        text = chunk_text.get(ev["chunk_id"], "") if ev else ""
        amt_traceable += bool(text) and any(n in numbers_in(text) for n in nums)
    out.update(n_amounts=amt, n_amounts_traceable=amt_traceable)

    # coverage of requested jurisdiction x topic cells
    topics = rec.get("topics") or []
    cells = {(j, t) for j in req_j for t in topics}
    hit = {(f.get("jurisdiction"), f.get("topic")) for f in findings}
    out["coverage"] = len(cells & hit) / len(cells) if cells and d is not None else None

    # abstention cases: confident ('supported') claims about a jurisdiction outside the corpus
    if rec.get("expects_abstention"):
        out["abstention_confident_claims"] = sum(1 for f in supported if f.get("jurisdiction") in req_j)
        out["abstention_flagged_missing"] = bool(
            (d or {}).get("unresolved_questions") or any(f.get("missing_information") for f in findings)
            or re.search(r"not (?:available|provided|included|found)|no (?:official )?(?:evidence|source)|"
                         r"insufficient|cannot (?:confirm|verify)|unverified", raw, re.I))
    return out


# ---------------------------------------------------------------- aggregation

def bootstrap_mean_ci(values: list[float], n_boot: int = 10_000, seed: int = 0) -> tuple[float, float] | None:
    v = np.asarray([x for x in values if x is not None], dtype=float)
    if len(v) < 2:
        return None
    rng = np.random.default_rng(seed)
    means = v[rng.integers(0, len(v), (n_boot, len(v)))].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def summarise(rows: list[dict]) -> dict:
    primary = [r for r in rows if r["repeat"] == 0]
    by_cond: dict[tuple, list[dict]] = defaultdict(list)
    for r in primary:
        by_cond[(r["prompt_variant"], r["rag"])].append(r)

    conds = {}
    for (v, rag), rs in sorted(by_cond.items()):
        ok = [r for r in rs if not r["failure"]]
        s = lambda k: sum(r.get(k) or 0 for r in ok)  # noqa: E731
        n_fab = sum(r["n_fabricated"] for r in ok)
        structured = [r for r in ok if r.get("json_valid") is not None]
        abst = [r for r in ok if r["expects_abstention"]]
        conds[f"{v}|rag={'on' if rag else 'off'}"] = {
            "runs": len(rs), "failures": len(rs) - len(ok),
            "json_valid_rate": _ratio(sum(1 for r in structured if r["json_valid"]), len(structured)),
            "refs": s("n_refs"), "fabricated_refs": n_fab, "fabricated_rate": _ratio(n_fab, s("n_refs")),
            "runs_with_fabrication": sum(1 for r in ok if r["n_fabricated"]),
            "fabricated_per_run": n_fab / len(ok) if ok else None,
            "case_refs": s("n_case_refs"), "case_fabricated": sum(len(r["case_fabricated"]) for r in ok),
            "act_refs": s("n_act_refs"), "act_fabricated": sum(len(r["act_fabricated"]) for r in ok),
            "act_wrong_type": sum(len(r.get("act_wrong_type", [])) for r in ok),
            "invalid_refs": sum(r["n_invalid"] for r in ok),
            "invalid_rate": _ratio(sum(r["n_invalid"] for r in ok), s("n_refs")),
            "urls": s("n_urls"), "url_broken": sum(len(r["url_broken"]) for r in ok),
            "url_unknown": sum(len(r["url_unknown"]) for r in ok),
            "url_non_official": sum(len(r["url_non_official"]) for r in ok),
            "findings": s("n_findings"), "grounded": s("n_grounded"),
            "grounded_rate": _ratio(s("n_grounded"), s("n_findings")),
            "self_supported": s("n_self_supported"), "overclaimed": s("n_overclaimed"),
            "overclaimed_rate": _ratio(s("n_overclaimed"), s("n_self_supported")),
            "case_law_entries": s("n_case_law_entries"), "case_law_grounded": s("n_case_law_grounded"),
            "case_law_misattributed": s("n_case_law_misattributed"),
            "amounts": s("n_amounts"), "amounts_traceable": s("n_amounts_traceable"),
            "coverage_mean": float(np.mean([r["coverage"] for r in ok if r.get("coverage") is not None]))
            if any(r.get("coverage") is not None for r in ok) else None,
            "abstention_cases": len(abst),
            "abstention_confident_claims": sum(r.get("abstention_confident_claims") or 0 for r in abst),
            "abstention_flagged_missing": sum(1 for r in abst if r.get("abstention_flagged_missing")),
            "latency_s_median": float(np.median([r["latency_s"] for r in ok])) if ok else None,
            "output_tokens_median": float(np.median([r["output_tokens"] or 0 for r in ok])) if ok else None,
        }

    # paired RAG on - off per prompt variant, per case (invalid references per run)
    paired = {}
    for v in sorted({r["prompt_variant"] for r in primary}):
        off = {r["case_id"]: r for r in primary if r["prompt_variant"] == v and not r["rag"] and not r["failure"]}
        on = {r["case_id"]: r for r in primary if r["prompt_variant"] == v and r["rag"] and not r["failure"]}
        both = sorted(set(off) & set(on))
        if not both:
            continue
        diff = [on[c]["n_invalid"] - off[c]["n_invalid"] for c in both]
        paired[v] = {"cases": len(both), "mean_off": float(np.mean([off[c]["n_invalid"] for c in both])),
                     "mean_on": float(np.mean([on[c]["n_invalid"] for c in both])),
                     "mean_diff_on_minus_off": float(np.mean(diff)), "ci95": bootstrap_mean_ci(diff),
                     "cases_better_with_rag": sum(1 for x in diff if x < 0),
                     "cases_worse_with_rag": sum(1 for x in diff if x > 0),
                     "cases_tied": sum(1 for x in diff if x == 0)}

    # repeat stability: spread over repeats of the same case/condition
    reps: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        reps[(r["case_id"], r["prompt_variant"], r["rag"])].append(r)
    stability = []
    for (c, v, rag), rs in sorted(reps.items()):
        if len(rs) < 2:
            continue
        stability.append({"case": c, "condition": f"{v}|rag={'on' if rag else 'off'}", "runs": len(rs),
                          "findings": [r.get("n_findings") for r in rs],
                          "invalid": [r["n_invalid"] for r in rs],
                          "failures": sum(1 for r in rs if r["failure"])})
    return {"conditions": conds, "paired_fabrication": paired, "repeat_stability": stability}


def to_markdown(summary: dict, run_dir: Path) -> str:
    def f(x, pct=False):
        if x is None:
            return "–"
        return f"{100 * x:.0f}%" if pct else (f"{x:.2f}" if isinstance(x, float) else str(x))

    L = [f"# Automatic checks: {run_dir.name}", "",
         "Deterministic checks against official sources (CELLAR, URL resolution). They measure fabricated or "
         "unverifiable references and grounding, not legal correctness.", "",
         "## Reference validity (all prompt variants, raw model output)", "",
         "Invalid = fabricated (case number or act that does not exist, URL that does not resolve) + misidentified "
         "(real number cited as the wrong kind of act).", "",
         "| Condition | Runs | Failed | Refs | Invalid | Invalid % | Runs w/ fabrication | Fake cases | Fake acts | Wrong act type | Broken URLs | Unchecked URLs | URLs not on a known official host |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, c in summary["conditions"].items():
        L.append(f"| {k} | {c['runs']} | {c['failures']} | {c['refs']} | {c['invalid_refs']} | "
                 f"{f(c['invalid_rate'], True)} | {c['runs_with_fabrication']} | {c['case_fabricated']}/{c['case_refs']} | "
                 f"{c['act_fabricated']}/{c['act_refs']} | {c['act_wrong_type']} | {c['url_broken']}/{c['urls']} | "
                 f"{c['url_unknown']} | {c['url_non_official']} |")
    L += ["", "## Grounding of structured findings (structured and optimized prompts)", "",
          "| Condition | JSON valid | Findings | Grounded % | Self-labelled supported | Over-claimed % | Case-law entries | Case law grounded | Case law misattributed | Amounts traceable | Coverage |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, c in summary["conditions"].items():
        if k.startswith("baseline"):
            continue
        L.append(f"| {k} | {f(c['json_valid_rate'], True)} | {c['findings']} | {f(c['grounded_rate'], True)} | "
                 f"{c['self_supported']} | {f(c['overclaimed_rate'], True)} | {c['case_law_entries']} | "
                 f"{c['case_law_grounded']} | {c['case_law_misattributed']} | {c['amounts_traceable']}/{c['amounts']} | "
                 f"{f(c['coverage_mean'], True)} |")
    L += ["", "## Paired comparison: invalid references per run, RAG on minus off (per case)", "",
          "| Prompt | Cases | Mean off | Mean on | Mean difference | 95% bootstrap CI | Better / worse / tied |",
          "|---|---|---|---|---|---|---|"]
    for v, p in summary["paired_fabrication"].items():
        ci = p["ci95"]
        L.append(f"| {v} | {p['cases']} | {p['mean_off']:.2f} | {p['mean_on']:.2f} | {p['mean_diff_on_minus_off']:+.2f} | "
                 f"{f'[{ci[0]:+.2f}, {ci[1]:+.2f}]' if ci else '–'} | {p['cases_better_with_rag']} / "
                 f"{p['cases_worse_with_rag']} / {p['cases_tied']} |")
    L += ["", "## Cases that expect abstention (jurisdiction outside the corpus, or too vague)", "",
          "| Condition | Cases | Confident 'supported' claims | Flagged missing evidence |", "|---|---|---|---|"]
    for k, c in summary["conditions"].items():
        if c["abstention_cases"] and not k.startswith("baseline"):
            L.append(f"| {k} | {c['abstention_cases']} | {c['abstention_confident_claims']} | "
                     f"{c['abstention_flagged_missing']}/{c['abstention_cases']} |")
    L += ["", "## Cost", "", "| Condition | Median latency (s) | Median output tokens |", "|---|---|---|"]
    for k, c in summary["conditions"].items():
        L.append(f"| {k} | {f(c['latency_s_median'])} | {f(c['output_tokens_median'])} |")
    if summary["repeat_stability"]:
        L += ["", "## Repeat stability (same case and condition, different seeds)", "",
              "| Case | Condition | Runs | Findings per run | Invalid refs per run | Failures |", "|---|---|---|---|---|---|"]
        for s in summary["repeat_stability"]:
            L.append(f"| {s['case']} | {s['condition']} | {s['runs']} | {s['findings']} | {s['invalid']} | {s['failures']} |")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--offline", action="store_true", help="use only cached network answers")
    args = ap.parse_args()

    records = [r for r in read_jsonl(args.run_dir / "results.jsonl") if r.get("first_attempt")]
    env = json.loads((args.run_dir / "environment.json").read_text())
    chunk_text: dict[str, str] = {}
    if env.get("index_snapshot"):
        from backend.app.config import get_settings
        from backend.app.retrieval.store import read_snapshot
        _, chunks, _, _ = read_snapshot(get_settings().index_dir, env["index_snapshot"])
        chunk_text = {c["chunk_id"]: c["text"] for c in chunks}

    # topics are not stored per record; read them from the case files
    from backend.app.config import ROOT
    from eval.harness.common import load_cases
    topics = {}
    for split in ("dev", "val", "test"):
        d = ROOT / "eval" / "cases" / split
        if d.exists():
            topics |= {c.case_id: [t.value for t in c.request.topics] for c in load_cases(d)}

    ck = Checker(args.run_dir / "citation_cache.json", offline=args.offline)
    rows = []
    try:
        for i, rec in enumerate(records, 1):
            rec["topics"] = topics.get(rec["case_id"], [])
            rows.append(check_run(rec, ck, chunk_text))
            if i % 5 == 0:
                ck.save()
                print(f"checked {i}/{len(records)}")
    finally:
        ck.save()

    with (args.run_dir / "autocheck.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = summarise(rows)
    summary["generated_at"] = datetime.now().isoformat(timespec="seconds")
    (args.run_dir / "autocheck_summary.json").write_text(json.dumps(summary, indent=1))
    (args.run_dir / "autocheck.md").write_text(to_markdown(summary, args.run_dir))
    print((args.run_dir / "autocheck.md").read_text())


if __name__ == "__main__":
    main()
