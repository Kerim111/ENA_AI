"""The single generation pipeline used by BOTH the web app and the evaluation harness.

    generate(request, prompt_variant, rag) -> AnalyzeResponse

Within one prompt variant, the only difference between rag=False and rag=True is the
evidence block. Model, options, template and output schema stay identical.
"""

from __future__ import annotations

import hashlib
import json

from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.llm.ollama_client import LLM, FakeLLM, LLMError, OllamaClient
from backend.app.llm.prompts import load_prompt
from backend.app.retrieval.search import Retriever, build_query
from backend.app.schemas import AnalyzeRequest, AnalyzeResponse, EvidenceChunk, ModelOutput, RunMeta

# Size limits for the JSON schema sent to the model. Ollama turns the schema into a grammar, so these are
# enforced during generation: a repetition loop (the same finding over and over, or a number that never
# ends) has to stop instead of running into the output-token limit. Field names and types are unchanged.
ARRAY_LIMITS = {"findings": 15, "related_case_law": 3, "dossier_checklist": 10, "unresolved_questions": 10}
DEFAULT_ARRAY_LIMIT = 6
STRING_LIMITS = {"claim": 600, "evidence_excerpt": 600, "relevant_holding": 600, "practical_implication": 400,
                 "applicability_limitations": 400, "amount_text": 200, "source_title": 200, "source_url": 300,
                 "case_id": 80, "court": 80, "jurisdiction": 4, "evidence_id": 8, "effective_date": 10,
                 "decision_date": 10}
DEFAULT_STRING_LIMIT = 300


def bounded_schema(schema: dict) -> dict:
    """Copy of a pydantic JSON schema with maxItems on arrays and maxLength on strings."""
    import copy

    out = copy.deepcopy(schema)

    def limit(name: str, node: dict) -> None:
        if node.get("type") == "array":
            node["maxItems"] = ARRAY_LIMITS.get(name, DEFAULT_ARRAY_LIMIT)
            items = node.get("items", {})
            if items.get("type") == "string":
                items["maxLength"] = DEFAULT_STRING_LIMIT
        elif node.get("type") == "string" and "enum" not in node:
            node["maxLength"] = STRING_LIMITS.get(name, DEFAULT_STRING_LIMIT)
        for branch in node.get("anyOf", []):
            if branch.get("type") == "string" and "enum" not in branch:
                branch["maxLength"] = STRING_LIMITS.get(name, DEFAULT_STRING_LIMIT)

    for definition in [out, *out.get("$defs", {}).values()]:
        for name, node in definition.get("properties", {}).items():
            limit(name, node)
    return out


OUTPUT_SCHEMA = bounded_schema(ModelOutput.model_json_schema())


def render_profile(req: AnalyzeRequest) -> str:
    return req.profile.model_dump_json(indent=2, exclude_none=True)


def format_evidence(chunks: list[EvidenceChunk], max_chars: int) -> str:
    if not chunks:
        return ""
    blocks = []
    for c in chunks:
        attrs = {
            "id": c.evidence_id,
            "source_type": c.source_type.value,
            "jurisdiction": c.jurisdiction,
            "title": c.title,
            "url": c.url,
            "publisher": c.publisher,
            "language": c.language,
            "effective_from": c.effective_from,
            "effective_to": c.effective_to,
            "court": c.court,
            "case_id": c.case_id,
            "decision_date": c.decision_date,
        }
        head = " ".join(f'{k}="{v}"' for k, v in attrs.items() if v is not None)
        text = c.text if len(c.text) <= max_chars else c.text[:max_chars] + " [...]"
        blocks.append(f"<evidence {head}>\n{text}\n</evidence>")
    return "\n" + "\n\n".join(blocks)


def _parse_json_output(text: str) -> ModelOutput:
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{"):]
    return ModelOutput.model_validate(json.loads(t))


def generate(
    req: AnalyzeRequest,
    prompt_variant: str = "optimized",
    rag: bool = True,
    *,
    llm: LLM | None = None,
    retriever: Retriever | None = None,
    seed: int | None = None,
    settings: Settings | None = None,
) -> AnalyzeResponse:
    s = settings or get_settings()
    if llm is None:
        llm = FakeLLM() if s.mock else OllamaClient(s)
    tmpl = load_prompt(prompt_variant)
    options = s.model_options(seed)

    evidence: list[EvidenceChunk] = []
    query = None
    snapshot = None
    meta_warnings: list[str] = []

    def meta(**kw) -> RunMeta:
        return RunMeta(
            model=llm.model, options=options, prompt_variant=tmpl.variant, prompt_version=tmpl.version,
            prompt_hash=kw.pop("prompt_hash", tmpl.template_hash), rag=rag, index_snapshot=snapshot,
            retrieval_query=query, warnings=meta_warnings, **kw,
        )

    if rag:
        query = build_query(req)
        try:
            if retriever is None:
                retriever = Retriever.load(s)
            snapshot = retriever.snapshot_id
            evidence = retriever.search(req, k=s.top_k_evidence)
        except Exception as e:  # retrieval failure is a real product outcome; report it
            return AnalyzeResponse(request=req, meta=meta(), failure="retrieval_error", failure_detail=str(e))
        if not evidence:
            meta_warnings.append("no_evidence_retrieved")

    prompt = tmpl.render(
        profile=render_profile(req),
        jurisdictions=", ".join(req.jurisdictions),
        date=req.reference_date.isoformat(),
        question=req.question,
        evidence=format_evidence(evidence, s.max_evidence_chars),
    )
    prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()[:16]

    try:
        res = llm.chat(prompt, json_schema=OUTPUT_SCHEMA if tmpl.wants_json else None, options=options)
    except LLMError as e:
        return AnalyzeResponse(request=req, evidence=evidence, meta=meta(prompt_hash=prompt_hash),
                               failure=e.kind, failure_detail=e.detail)

    meta_warnings.extend(res.warnings)
    m = meta(prompt_hash=prompt_hash, model_digest=res.model_digest, prompt_tokens=res.prompt_tokens,
             output_tokens=res.output_tokens, latency_ms=res.latency_ms)
    out = AnalyzeResponse(request=req, raw_text=res.text, evidence=evidence, meta=m)

    if res.done_reason == "length":
        out.failure, out.failure_detail = "output_truncated", f"hit num_predict={options['num_predict']}"
        return out
    if not tmpl.wants_json:
        return out
    try:
        out.output = _parse_json_output(res.text)
    except (json.JSONDecodeError, ValidationError) as e:
        out.failure, out.failure_detail = "unparsable_output", str(e)[:500]
        return out

    out.meta.warnings.extend(apply_safeguards(out.output, req, evidence))
    return out


# Official publishers whose URLs may be cited without a retrieved excerpt (still shown as unverified).
OFFICIAL_DOMAINS = (
    "europa.eu", "e-sbirka.cz", "e-sbirka.gov.cz", "financnisprava.cz", "czechinvest.org", "justice.cz", "nssoud.cz",
    "slov-lex.sk", "financnasprava.sk", "gesetze-im-internet.de", "rechtsinformationen.bund.de", "bundesfinanzministerium.de",
    "irishstatutebook.ie", "lawreform.ie", "revenue.ie", "riigiteataja.ee", "emta.ee", "overheid.nl", "rechtspraak.nl",
    "belastingdienst.nl", "business.gov.nl", "rvo.nl",
)


def _host(url: str | None) -> str | None:
    from urllib.parse import urlparse
    return urlparse(url).hostname if url and url.startswith("http") else None


def apply_safeguards(output: ModelOutput, req: AnalyzeRequest, evidence: list[EvidenceChunk]) -> list[str]:
    """Deterministic checks on model output. Mutates `output`; returns warnings.

    - 'supported' requires a cited evidence_id that was actually retrieved; otherwise -> 'unverified'.
    - case-law decision dates are filled from the retrieved judgment's metadata when the model omitted them.
    - citations to hosts that are neither retrieved nor official publishers are flagged.
    - source type/title/URL left empty by the model are filled from the cited evidence chunk.
    - exact duplicate findings (same jurisdiction, topic and claim) are removed.
    - an effective date whose year appears neither in the cited excerpt nor in its metadata is cleared.
    """
    warnings = []
    seen, unique = set(), []
    for f in output.findings:
        key = (f.jurisdiction, f.topic, " ".join(f.claim.lower().split()))
        if key not in seen:
            seen.add(key)
            unique.append(f)
    if len(unique) < len(output.findings):
        warnings.append(f"duplicate_findings_removed: {len(output.findings) - len(unique)}")
        output.findings = unique

    allowed = set(req.jurisdictions) | {"EU"} | ({req.profile.current_jurisdiction} if req.profile.current_jurisdiction else set())
    stray = sorted({f.jurisdiction for f in output.findings} - allowed)
    if stray:
        warnings.append(f"findings_outside_requested_jurisdictions: {stray}")

    by_id = {c.evidence_id: c for c in evidence}
    bad_ids = sorted({f.evidence_id for f in output.findings if f.evidence_id and f.evidence_id not in by_id})
    if bad_ids:
        warnings.append(f"unknown_evidence_ids: {bad_ids}")

    for f in output.findings:
        ev = by_id.get(f.evidence_id) if f.evidence_id else None
        if ev:
            f.source_type = f.source_type or ev.source_type
            f.source_title = f.source_title or ev.title
            f.source_url = f.source_url or ev.url

    cleared = 0
    for f in output.findings:
        ev = by_id.get(f.evidence_id) if f.evidence_id else None
        if ev and f.effective_date:
            year = str(f.effective_date)[:4]
            meta_years = {str(d)[:4] for d in (ev.effective_from, ev.effective_to, ev.decision_date) if d}
            if year not in ev.text and year not in meta_years:
                f.effective_date = None
                cleared += 1
    if cleared:
        warnings.append(f"effective_date_not_in_cited_evidence_cleared: {cleared}")

    ref = req.reference_date.isoformat()
    future = sum(1 for f in output.findings if f.effective_date and str(f.effective_date)[:10] > ref)
    if future:
        warnings.append(f"effective_date_after_reference_date: {future} (check against the source)")

    downgraded = 0
    for f in output.findings:
        if f.status == "supported" and f.evidence_id not in by_id:
            f.status = "unverified"
            downgraded += 1
    if downgraded:
        warnings.append(f"downgraded_to_unverified_no_retrieved_evidence: {downgraded}")

    judgments = {(c.case_id or "").replace(" ", "").lower(): c for c in evidence if c.case_id}
    for f in output.findings:
        for cl in f.related_case_law:
            ev = judgments.get(cl.case_id.split()[0].replace(" ", "").lower()) if cl.case_id else None
            if ev and not cl.decision_date and ev.decision_date:
                cl.decision_date = ev.decision_date.isoformat()
            if ev and not cl.source_url:
                cl.source_url = ev.url

    retrieved_hosts = {_host(c.url) for c in evidence}
    odd = sorted({h for f in output.findings for h in [_host(f.source_url)]
                  if h and h not in retrieved_hosts and not any(h == d or h.endswith("." + d) for d in OFFICIAL_DOMAINS)})
    if odd:
        warnings.append(f"non_official_citation_hosts: {odd}")
    return warnings
