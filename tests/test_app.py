"""Tests for the application layer: ranking, dossier, API, privacy/egress (worksheet section H)."""

import json

import httpx
import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

from backend.app.config import ROOT, Settings
from backend.app.dossier.render import build_dossier, to_html, to_markdown
from backend.app.llm.ollama_client import MOCK_OUTPUT, FakeLLM, OllamaClient, OllamaEmbedder
from backend.app.main import app
from backend.app.pipeline import generate
from backend.app.ranking.engine import IndicatorValue, RankRequest, rank
from backend.app.retrieval.search import Retriever
from backend.app.schemas import EvalCase

CASE = EvalCase.model_validate(yaml.safe_load((ROOT / "eval/cases/dev/D-001.yaml").read_text()))
REQ = CASE.request


# ---------------------------------------------------------------- ranking

def test_ranking_is_reproducible():
    req = RankRequest(countries=["CZ", "DE", "IE", "NL"], weights={"headline_cit_rate": 2, "min_share_capital_eur": 1})
    a, b = rank(req), rank(req)
    assert [r.country for r in a.results] == [r.country for r in b.results]
    assert a.weights_normalised == pytest.approx({"headline_cit_rate": 2 / 3, "min_share_capital_eur": 1 / 3}, abs=1e-4)


@pytest.mark.parametrize("method", ["weighted_sum", "topsis"])
def test_ranking_orders_by_cost(method):
    r = rank(RankRequest(countries=["DE", "IE"], weights={"headline_cit_rate": 1}, method=method))
    assert [x.country for x in r.results] == ["IE", "DE"]  # lower CIT ranks first


def test_ranking_excludes_missing_and_uses_overrides():
    ov = {"headline_cit_rate": {"FR": IndicatorValue(value=25.0, source_url="https://www.impots.gouv.fr/", as_of="2026")}}
    r = rank(RankRequest(countries=["FR", "IE", "PL"], weights={"headline_cit_rate": 1}, overrides=ov))
    assert "PL" in r.excluded and {x.country for x in r.results} == {"FR", "IE"}
    fr = next(x for x in r.results if x.country == "FR")
    assert fr.values["headline_cit_rate"].user_override is True


def test_ranking_rejects_unknown_indicator():
    with pytest.raises(ValueError):
        rank(RankRequest(countries=["CZ", "IE"], weights={"made_up": 1}))


# ---------------------------------------------------------------- dossier

def test_dossier_keeps_case_law_and_escapes_html():
    payload = json.loads(json.dumps(MOCK_OUTPUT))
    payload["findings"][0]["claim"] = "<script>alert(1)</script> claim"
    resp = generate(REQ, "optimized", rag=False, llm=FakeLLM(payload=payload), settings=Settings())
    d = build_dossier(resp)
    md = to_markdown(d, resp)
    assert "Case-law and practical interpretation" in md and "C-106/16" in md
    assert "Questions for local counsel" in md
    html = to_html(md, d.title)
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_dossier_without_structured_output():
    resp = generate(REQ, "baseline", rag=False, llm=FakeLLM(text="free text brief"), settings=Settings())
    md = to_markdown(build_dossier(resp), resp)
    assert "free text brief" in md and "No relevant judicial decision" in md


# ---------------------------------------------------------------- API

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("RELOC_MOCK", "1")
    return TestClient(app)


def test_api_flow(client):
    assert len(client.get("/api/jurisdictions").json()) == 27
    resp = client.post("/api/analyze", json=REQ.model_dump(mode="json")).json()
    assert resp["output"]["findings"]
    md = client.post("/api/dossier?format=md", json={"analysis": resp})
    assert md.status_code == 200 and md.text.startswith("# Legal Review Dossier")
    v = client.post("/api/viability", json={"origin": "DE", "destinations": ["IE"],
                                             "inputs": {"annual_taxable_profit_eur": 500000}}).json()
    html = client.post("/api/dossier?format=html", json={"analysis": resp, "viability": v})
    assert html.headers["content-type"].startswith("text/html")
    assert "Viability and cost estimate" in html.text and "<table>" in html.text
    assert client.post("/api/viability", json={"origin": "US", "destinations": ["IE"]}).status_code == 422
    ind = client.get("/api/indicators").json()
    r = client.post("/api/rank", json={"countries": ["CZ", "IE"], "weights": {i["id"]: 1 for i in ind}})
    assert r.status_code == 200 and r.json()["results"][0]["rank"] == 1
    assert client.post("/api/rank", json={"countries": ["CZ", "IE"], "weights": {"x": 1}}).status_code == 422


# ---------------------------------------------------------------- privacy / egress

def test_no_egress_and_no_profile_in_retrieval_query():
    """Canary test: every outbound request goes to the local Ollama host, and the fictional company
    name (canary) never appears in the retrieval/embedding request."""
    canary = "CANARY-7f3a Fictional Holdings"
    req = REQ.model_copy(update={"profile": REQ.profile.model_copy(update={"name": canary, "notes": canary})})
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/embed":
            n = len(json.loads(request.content)["input"])
            return httpx.Response(200, json={"embeddings": [[1.0, 0.0, 0.0]] * n})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, json={"message": {"content": json.dumps(MOCK_OUTPUT)},
                                         "prompt_eval_count": 10, "eval_count": 10, "done_reason": "stop"})

    s = Settings()
    transport = httpx.MockTransport(handler)
    llm, emb = OllamaClient(s), OllamaEmbedder(s)
    llm._http = httpx.Client(base_url=s.ollama_url, transport=transport)
    emb._http = httpx.Client(base_url=s.ollama_url, transport=transport)
    chunks = [{"chunk_id": "eu#0", "doc_id": "eu", "source_type": "legislation", "jurisdiction": "EU",
               "title": "t", "url": "https://eur-lex.europa.eu/x", "text": "conversion", "content_hash": "h"}]
    retriever = Retriever(chunks, np.array([[1.0, 0.0, 0.0]]), emb, "snap")

    out = generate(req, "optimized", rag=True, llm=llm, retriever=retriever, settings=s)
    assert out.failure is None
    assert {r.url.host for r in seen} <= {"localhost", "127.0.0.1"}
    embed_bodies = [r.content.decode() for r in seen if r.url.path == "/api/embed"]
    assert embed_bodies and all("CANARY-7f3a" not in b for b in embed_bodies)


def test_remote_llm_host_refused(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "https://llm.example.com")
    with pytest.raises(RuntimeError):
        OllamaClient(Settings())
    monkeypatch.setenv("RELOC_ALLOW_REMOTE_LLM", "1")
    OllamaClient(Settings())  # explicit opt-in works
