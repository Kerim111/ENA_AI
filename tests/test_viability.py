"""Two-pillar logic: viability engine, pillar-aware retrieval and output safeguards."""

import json

import numpy as np
import pytest
import yaml

from backend.app.config import ROOT, Settings
from backend.app.llm.ollama_client import MOCK_OUTPUT, FakeLLM
from backend.app.pipeline import apply_safeguards, generate
from backend.app.retrieval.search import Retriever, allowed_jurisdictions
from backend.app.schemas import (AnalyzeRequest, CaseLawRef, EvalCase, EvidenceChunk, Finding, ModelOutput,
                                 PILLARS, Topic)
from backend.app.viability.engine import WEIGHTS, ViabilityRequest, analyse

CASE = EvalCase.model_validate(yaml.safe_load((ROOT / "eval/cases/dev/D-001.yaml").read_text()))
REQ = CASE.request


def req_from_de(**inputs):
    return ViabilityRequest.model_validate({"origin": "DE", "destinations": ["IE", "NL"], "inputs": inputs})


# ---------------------------------------------------------------- weights and pillars

def test_weights_fixed_and_cover_both_pillars():
    assert sum(WEIGHTS.values()) == 100
    assert set(WEIGHTS) == {t for ts in PILLARS.values() for t in ts} == set(Topic)
    a = sum(WEIGHTS[t] for t in PILLARS["destination_environment"])
    assert a == 60 and 100 - a == 40


# ---------------------------------------------------------------- tangible figures

def test_stay_is_the_zero_baseline():
    r = analyse(req_from_de(annual_taxable_profit_eur=1_000_000))
    stay = r.scenarios[0]
    assert stay.is_stay and stay.country == "DE"
    assert stay.one_off_cost.max == 0 and stay.horizon_net.min == 0 == stay.horizon_net.max
    assert stay.weighted_score == pytest.approx(5.0)


def test_tax_difference_and_exit_tax_use_sourced_rates():
    from backend.app.ranking.engine import load_indicators
    cit = load_indicators()["headline_cit_rate"].values
    de, ie_rate = cit["DE"].value, cit["IE"].value
    r = analyse(req_from_de(annual_taxable_profit_eur=1_000_000, unrealised_gains_leaving_eur=100_000))
    ie = next(s for s in r.scenarios if s.country == "IE")
    tax = next(i for i in ie.line_items if i.criterion == Topic.taxation)
    assert tax.effect == "benefit" and tax.eur.min == pytest.approx(1_000_000 * (de - ie_rate) / 100)
    exit_tax = next(i for i in ie.line_items if i.criterion == Topic.exit_entry_penalties and i.in_totals)
    assert exit_tax.eur.min == pytest.approx(100_000 * de / 100) and "CELEX:32016L1164" in exit_tax.source_url


def test_horizon_net_and_payback():
    from backend.app.ranking.engine import load_indicators
    cit = load_indicators()["headline_cit_rate"].values
    r = analyse(req_from_de(annual_taxable_profit_eur=1_000_000, horizon_years=5))
    ie = next(s for s in r.scenarios if s.country == "IE")
    annual = 1_000_000 * (cit["DE"].value - cit["IE"].value) / 100
    assert ie.annual_net.min == pytest.approx(annual)
    assert ie.horizon_net.min == pytest.approx(annual * 5 - ie.one_off_cost.max)
    assert ie.payback_years == pytest.approx(round(ie.one_off_cost.mid / annual, 1))


def test_capital_requirement_not_counted_as_cost():
    r = analyse(ViabilityRequest(origin="CZ", destinations=["DE"]))
    de = next(s for s in r.scenarios if s.country == "DE")
    cap = next(i for i in de.line_items if "share capital" in i.label)
    assert cap.in_totals is False and cap.eur.min == 25000


def test_entered_incentive_raises_score_and_net():
    base = analyse(req_from_de(annual_taxable_profit_eur=500_000))
    more = analyse(req_from_de(annual_taxable_profit_eur=500_000, expected_incentives_eur={"NL": 200_000}))
    nl0 = next(s for s in base.scenarios if s.country == "NL")
    nl1 = next(s for s in more.scenarios if s.country == "NL")
    assert nl1.horizon_net.mid == pytest.approx(nl0.horizon_net.mid + 200_000)
    assert nl1.weighted_score > nl0.weighted_score


def test_missing_data_is_reported_not_invented():
    r = analyse(req_from_de())  # no profit, no gains
    ie = next(s for s in r.scenarios if s.country == "IE")
    assert any("taxable profit" in g for g in ie.data_gaps)
    tax = next(i for i in ie.line_items if i.criterion == Topic.taxation)
    assert tax.eur is None


def test_scenarios_sorted_stay_first_then_best_net():
    r = analyse(req_from_de(annual_taxable_profit_eur=1_000_000))
    assert r.scenarios[0].is_stay
    nets = [s.horizon_net.mid for s in r.scenarios[1:]]
    assert nets == sorted(nets, reverse=True)


# ---------------------------------------------------------------- retrieval

def test_origin_included_only_for_origin_topics():
    req = REQ.model_copy(update={"jurisdictions": ["SK"]})  # origin CZ
    assert "CZ" in allowed_jurisdictions(req, "exit_entry_penalties")
    assert "CZ" not in allowed_jurisdictions(req, "industry_regulation")


def test_every_selected_topic_gets_evidence():
    class Emb:
        def embed(self, texts):
            return [[float(w in t) for w in ("exit", "fee", "tax", "licence")] for t in texts]
    chunks = [
        {"chunk_id": f"{j}-{w}#0", "doc_id": f"{j}-{w}", "source_type": "legislation", "jurisdiction": j,
         "title": w, "url": f"https://x/{j}{w}", "text": f"{w} rules", "content_hash": f"{j}{w}"}
        for j in ("EU", "CZ", "SK") for w in ("exit", "fee", "tax", "licence")
    ]
    r = Retriever(chunks, np.asarray(Emb().embed([c["text"] for c in chunks])), Emb(), "t")
    req = REQ.model_copy(update={"topics": [Topic.exit_entry_penalties, Topic.industry_regulation]})
    ev = r.search(req, k=6)
    assert any("exit" in e.text for e in ev) and any("licence" in e.text for e in ev)


# ---------------------------------------------------------------- safeguards

def _ev(eid="E1", case_id=None, **kw):
    return EvidenceChunk(evidence_id=eid, chunk_id="c", doc_id="d", source_type="judgment" if case_id else "legislation",
                         jurisdiction="EU", title="t", url="https://eur-lex.europa.eu/x", text="x", content_hash="h",
                         case_id=case_id, **kw)


def test_supported_without_retrieved_evidence_is_downgraded():
    out = ModelOutput(findings=[
        Finding(jurisdiction="EU", topic=Topic.taxation, claim="a", status="supported", evidence_id="E1"),
        Finding(jurisdiction="EU", topic=Topic.taxation, claim="b", status="supported"),
        Finding(jurisdiction="EU", topic=Topic.taxation, claim="c", status="supported", evidence_id="E9"),
    ])
    w = apply_safeguards(out, REQ, [_ev("E1")])
    assert [f.status for f in out.findings] == ["supported", "unverified", "unverified"]
    assert any("downgraded" in x for x in w) and any("unknown_evidence_ids" in x for x in w)


def test_case_law_date_filled_and_fake_hosts_flagged():
    from datetime import date
    out = ModelOutput(findings=[Finding(
        jurisdiction="EU", topic=Topic.legal_transfer_costs, claim="x", source_url="https://www.zakonbook.cz/x",
        related_case_law=[CaseLawRef(court="CJEU", case_id="C-106/16", relevant_holding="h")])])
    w = apply_safeguards(out, REQ, [_ev("E1", case_id="C-106/16", decision_date=date(2017, 10, 25))])
    assert out.findings[0].related_case_law[0].decision_date == "2017-10-25"
    assert any("zakonbook.cz" in x for x in w)


def test_rag_off_output_is_never_supported():
    out = generate(REQ, "optimized", rag=False, llm=FakeLLM(), settings=Settings())
    assert all(f.status == "unverified" for f in out.output.findings)


def test_source_fields_filled_from_evidence_and_duplicates_removed():
    dup = dict(jurisdiction="IE", topic=Topic.taxation, claim="Same  claim.", evidence_id="E1")
    out = ModelOutput(findings=[Finding(**dup), Finding(**{**dup, "claim": "same claim.", "evidence_id": "E2"}),
                                Finding(jurisdiction="IE", topic=Topic.relocation_costs, claim="Same claim.")])
    w = apply_safeguards(out, REQ.model_copy(update={"jurisdictions": ["IE"]}), [_ev("E1"), _ev("E2")])
    assert len(out.findings) == 2 and any("duplicate_findings_removed: 1" in x for x in w)
    f = out.findings[0]
    assert f.source_type.value == "legislation" and f.source_title == "t" and f.source_url == "https://eur-lex.europa.eu/x"


def test_no_single_document_floods_the_evidence():
    class Emb:
        def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]
    chunks = [{"chunk_id": f"long#{i}", "doc_id": "long", "source_type": "judgment", "jurisdiction": "EU", "title": "j",
               "url": "https://x/j", "text": f"exit tax {i}", "content_hash": f"l{i}"} for i in range(6)]
    chunks.append({"chunk_id": "sk#0", "doc_id": "sk", "source_type": "legislation", "jurisdiction": "SK", "title": "s",
                   "url": "https://x/s", "text": "exit tax", "content_hash": "s"})
    r = Retriever(chunks, np.ones((len(chunks), 2)), Emb(), "t")
    ev = r.search(REQ.model_copy(update={"topics": [Topic.exit_entry_penalties]}), k=6)
    assert sum(e.doc_id == "long" for e in ev) == 2 and any(e.doc_id == "sk" for e in ev)


def test_effective_date_not_in_cited_evidence_is_cleared():
    from datetime import date
    ev = [_ev("E1", effective_from=date(2016, 8, 8)), _ev("E2")]
    out = ModelOutput(findings=[
        Finding(jurisdiction="EU", topic=Topic.exit_entry_penalties, claim="a", evidence_id="E1", effective_date="2016-08-08"),
        Finding(jurisdiction="EU", topic=Topic.taxation, claim="b", evidence_id="E2", effective_date="2027-01-01"),
        Finding(jurisdiction="EU", topic=Topic.taxation, claim="c", effective_date="2027-01-01"),  # no evidence: kept
    ])
    w = apply_safeguards(out, REQ, ev)
    assert [f.effective_date for f in out.findings] == ["2016-08-08", None, "2027-01-01"]
    assert any("cleared: 1" in x for x in w)


def test_output_schema_is_bounded_but_keeps_fields():
    from backend.app.pipeline import OUTPUT_SCHEMA
    assert OUTPUT_SCHEMA["properties"]["findings"]["maxItems"] == 15
    f = OUTPUT_SCHEMA["$defs"]["Finding"]["properties"]
    assert f["claim"]["maxLength"] == 600 and f["related_case_law"]["maxItems"] == 3
    assert any(b.get("maxLength") == 200 for b in f["amount_text"]["anyOf"])
    assert set(f) == set(Finding.model_fields)  # contract unchanged
    ModelOutput.model_validate_json(json.dumps(MOCK_OUTPUT))
