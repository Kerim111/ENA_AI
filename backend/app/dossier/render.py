"""Legal Review Dossier: built from an AnalyzeResponse, rendered as Markdown or printable HTML.

Keeps legislation, administrative guidance and court interpretation visibly distinct (worksheet section Q).
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape

from backend.app.countries import COUNTRY_NAMES
from backend.app.schemas import AnalyzeResponse, CaseLawRef, Dossier, Finding

SOURCE_TYPE_LABEL = {
    "legislation": "Legislation", "judgment": "Judicial decision", "guidance": "Administrative guidance",
    "incentive_program": "Incentive programme", None: "Unspecified source",
}


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(i.strip() for i in items if i and i.strip()))


def build_dossier(resp: AnalyzeResponse) -> Dossier:
    req = resp.request
    findings = resp.output.findings if resp.output else []
    case_law: dict[tuple, CaseLawRef] = {}
    for f in findings:
        for c in f.related_case_law:
            case_law.setdefault((c.court, c.case_id), c)
    questions = (resp.output.unresolved_questions if resp.output else []) + [a for f in findings for a in f.follow_up_actions]
    return Dossier(
        title=f"Legal Review Dossier: {req.profile.name}",
        generated_at=datetime.now(timezone.utc),
        profile=req.profile,
        jurisdictions=req.jurisdictions,
        reference_date=req.reference_date,
        findings=findings,
        case_law=list(case_law.values()),
        missing_information=_dedupe([m for f in findings for m in f.missing_information]),
        questions_for_counsel=_dedupe(questions),
        sources=resp.evidence,
    )


def _jur(code: str) -> str:
    return "EU-wide" if code == "EU" else f"{COUNTRY_NAMES.get(code, code)} ({code})"


def _group(findings: list[Finding]) -> dict[str, list[Finding]]:
    groups: dict[str, list[Finding]] = {}
    for f in sorted(findings, key=lambda f: (f.jurisdiction != "EU", f.jurisdiction)):
        groups.setdefault(f.jurisdiction, []).append(f)
    return groups


PILLAR_LABEL = {"destination_environment": "Legal environment of the destination", "moving_costs": "Cost of moving"}
CRITERION_LABEL = {"taxation": "taxation", "subsidies_incentives": "subsidies & incentives",
                   "industry_regulation": "industry regulation", "legal_transfer_costs": "legal transfer costs",
                   "exit_entry_penalties": "exit / entry charges", "relocation_costs": "relocation costs"}
KIND_LABEL = {"statutory_rate": "statutory rate", "user_input": "company input",
              "planning_assumption": "PLANNING ASSUMPTION", "information": "info"}


def _eur(r) -> str:
    if r is None:
        return "not quantified"
    return f"€{r.min:,.0f}" if r.min == r.max else f"€{r.min:,.0f} – €{r.max:,.0f}"


def viability_markdown(v) -> list[str]:
    L = ["## 7. Viability and cost estimate (reference)", "",
         f"> {v.note}", "",
         f"Horizon: {v.horizon_years} years. Origin: {_jur(v.origin) if v.origin else 'new establishment'}. "
         "Fixed reference weights: " + ", ".join(f"{CRITERION_LABEL.get(getattr(k, 'value', k), k)} {w}" for k, w in v.weights.items()) + ".", ""]
    L += ["| Scenario | One-off cost | Annual effect | Net over horizon | Payback | Reference score |", "|---|---|---|---|---|---|"]
    for s in v.scenarios:
        name = f"Stay in {s.country}" if s.is_stay else f"Move to {_jur(s.country)}"
        payback = f"{s.payback_years} y" if s.payback_years is not None else "–"
        L.append(f"| {name} | {_eur(s.one_off_cost)} | {_eur(s.annual_net)} | {_eur(s.horizon_net)} | {payback} | {s.weighted_score:.1f}/10 |")
    L.append("")
    for s in v.scenarios:
        if s.is_stay:
            continue
        L += [f"### Move to {_jur(s.country)}", ""]
        for i in s.line_items:
            src = f" — {i.source_url}" if i.source_url else ""
            L.append(f"- **{i.label}** ({i.effect}, {i.recurrence.replace('_', '-')}): {_eur(i.eur)} "
                     f"[{KIND_LABEL[i.kind]}{', verified' if i.verified else ''}]. {i.basis}{src}")
        if s.data_gaps:
            L.append("- Data gaps: " + "; ".join(s.data_gaps))
        L.append("")
    return L


def to_markdown(d: Dossier, resp: AnalyzeResponse, viability=None) -> str:
    p = d.profile
    L = [f"# {d.title}", "",
         f"> {d.disclaimer}", "",
         f"- **Reference date:** {d.reference_date}",
         f"- **Jurisdictions:** {', '.join(_jur(j) for j in d.jurisdictions)}",
         f"- **Generated:** {d.generated_at:%Y-%m-%d %H:%M} UTC with {resp.meta.model} "
         f"(prompt {resp.meta.prompt_variant} {resp.meta.prompt_version}, RAG {'on' if resp.meta.rag else 'off'}"
         f"{', index ' + resp.meta.index_snapshot if resp.meta.index_snapshot else ''})",
         "", "## 1. Company profile (fictional)", "",
         f"- **Industry:** {p.industry}" + (f" (NACE {p.nace_code})" if p.nace_code else ""),
         f"- **Planned activity:** {p.planned_activity}",
         f"- **Current jurisdiction:** {p.current_jurisdiction or 'not established'}",
         f"- **Turnover band / staff:** {p.turnover_band.value} / {p.staff_headcount if p.staff_headcount is not None else 'unknown'}",
         f"- **R&D:** {'yes' if p.has_rnd else 'no' if p.has_rnd is False else 'unknown'}"
         + (f" ({p.rnd_description})" if p.rnd_description else ""),
         f"- **Priorities:** {', '.join(p.relocation_priorities) or 'not stated'}",
         "", f"**Question:** {resp.request.question}", ""]
    if resp.failure:
        L += [f"**The analysis did not complete:** {resp.failure}. {resp.failure_detail or ''}", ""]
    if not resp.output and resp.raw_text:
        L += ["## 2. Findings (unstructured model output)", "", resp.raw_text, ""]

    L += ["## 2. Findings by jurisdiction", ""]
    if not d.findings:
        L += ["_No structured findings._", ""]
    for jur, fs in _group(d.findings).items():
        L += [f"### {_jur(jur)}", ""]
        for f in fs:
            badge = "SUPPORTED" if f.status == "supported" else "UNVERIFIED"
            L.append(f"**[{badge}] {f.claim}**  ")
            L.append(f"_Topic:_ {f.topic.value.replace('_', ' ')} · _Legal basis type:_ {SOURCE_TYPE_LABEL[f.source_type.value if f.source_type else None]}"
                     + (f" · _Effective:_ {f.effective_date}" if f.effective_date else ""))
            if f.source_title or f.source_url:
                L.append(f"- Source: {f.source_title or ''} {f.source_url or ''}".rstrip())
            if f.evidence_excerpt:
                L.append(f"- Evidence: \"{f.evidence_excerpt}\"")
            if f.applicability_conditions:
                L.append("- Applicability conditions: " + "; ".join(f.applicability_conditions))
            if f.missing_information:
                L.append("- Missing information: " + "; ".join(f.missing_information))
            L.append("")

    L += ["## 3. Case-law and practical interpretation", ""]
    if not d.case_law:
        L += ["_No relevant judicial decision was identified. This does not mean the law is settled._", ""]
    for c in d.case_law:
        L += [f"**{c.court} — {c.case_id}**" + (f" ({c.decision_date})" if c.decision_date else ""),
              f"- Holding: {c.relevant_holding}"]
        if c.practical_implication:
            L.append(f"- Practical implication: {c.practical_implication}")
        if c.applicability_limitations:
            L.append(f"- Limits: {c.applicability_limitations}")
        if c.source_url:
            L.append(f"- Official text: {c.source_url}")
        L.append("")

    L += ["## 4. Missing information", ""] + ([f"- {m}" for m in d.missing_information] or ["_None listed._"]) + [""]
    L += ["## 5. Questions for local counsel and tax advisers", ""]
    L += [f"- [ ] {q}" for q in d.questions_for_counsel] or ["_None listed._"]
    if resp.output and resp.output.dossier_checklist:
        L += ["", "### Review checklist", ""] + [f"- [ ] {c}" for c in resp.output.dossier_checklist]
    L += ["", "## 6. Official sources retrieved", ""]
    if not d.sources:
        L += ["_Retrieval was off or found nothing; findings above are not backed by retrieved sources._"]
    for e in d.sources:
        dates = e.decision_date or e.effective_from
        L.append(f"- [{e.evidence_id}] {e.title} — {SOURCE_TYPE_LABEL[e.source_type.value]}, {_jur(e.jurisdiction)}"
                 + (f", {dates}" if dates else "") + f" — {e.url}")
    if viability is not None:
        L += [""] + viability_markdown(viability)
    if resp.meta.warnings:
        L += ["", "## Processing notes", ""] + [f"- {w}" for w in resp.meta.warnings]
    return "\n".join(L) + "\n"


def to_html(markdown_text: str, title: str) -> str:
    """Minimal Markdown-to-HTML for the dossier's own output (headings, lists, bold, quotes). Escapes all text."""
    import re

    def inline(s: str) -> str:
        s = escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"<em>\1</em>", s)
        s = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', s)
        return s

    out, in_list, table = [], False, []

    def flush_table():
        if not table:
            return
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table if not set(r) <= set("|-: ")]
        head, body = rows[0], rows[1:]
        out.append("<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
                   + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
                   + "</tbody></table>")
        table.clear()

    for line in markdown_text.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush_table()
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            item = line[2:]
            if item.startswith("[ ] "):
                item = "☐ " + item[4:]
            out.append(f"<li>{inline(item)}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("### "):
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("> "):
            out.append(f'<p class="disclaimer">{inline(line[2:])}</p>')
        elif line.strip():
            out.append(f"<p>{inline(line.rstrip())}</p>")
    flush_table()
    if in_list:
        out.append("</ul>")
    css = """
    table{border-collapse:collapse;width:100%;margin:8px 0 14px;font-size:13px}
    th,td{border:1px solid #dde1e8;padding:5px 8px;text-align:left;vertical-align:top}th{background:#f4f6f9}
    body{font:14px/1.55 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1f2430;background:#fff;max-width:820px;margin:32px auto;padding:0 16px}
    h1{font-size:24px;margin:0 0 12px}h2{font-size:18px;margin:28px 0 8px;border-bottom:1px solid #dde1e8;padding-bottom:4px}
    h3{font-size:15px;margin:18px 0 6px}p{margin:6px 0}ul{margin:4px 0 10px;padding-left:20px}
    a{color:#3b4cca;word-break:break-all}.disclaimer{background:#fff7e0;border:1px solid #f1d58a;padding:8px 12px;border-radius:6px}
    @media print{body{margin:0}a{color:inherit}}
    """
    return (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{escape(title)}</title>"
            f"<style>{css}</style></head><body>{''.join(out)}</body></html>")
