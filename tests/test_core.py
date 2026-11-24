from datetime import date

import numpy as np
import pytest
import yaml

from backend.app.config import ROOT, Settings
from backend.app.llm.ollama_client import FakeLLM
from backend.app.llm.prompts import VARIANTS, load_prompt
from backend.app.pipeline import generate
from backend.app.retrieval.search import Retriever, build_query, valid_on
from backend.app.schemas import AnalyzeRequest, EvalCase
from eval.harness.metrics import cohen_kappa, response_scores
from ingest.build_index import chunk_text

CASE = EvalCase.model_validate(yaml.safe_load((ROOT / "eval/cases/dev/D-001.yaml").read_text()))
REQ = CASE.request


class FakeEmbedder:
    """Bag-of-words hashing embedder: deterministic, no Ollama needed."""

    def embed(self, texts):
        out = []
        for t in texts:
            v = np.zeros(64)
            for w in t.lower().split():
                v[hash(w) % 64] += 1
            out.append(v.tolist())
        return out


def chunk(cid, jur, text, **kw):
    base = {"chunk_id": cid, "doc_id": cid.split("#")[0], "source_type": "legislation", "jurisdiction": jur,
            "title": cid, "url": f"https://example.org/{cid}", "text": text, "content_hash": cid}
    return {**base, **kw}


@pytest.fixture
def retriever():
    chunks = [
        chunk("eu-a#0", "EU", "cross-border conversion registered office freedom of establishment"),
        chunk("cz-a#0", "CZ", "registered office of a limited liability company in Czechia commercial register"),
        chunk("sk-a#0", "SK", "registered office Slovakia commercial register conversion"),
        chunk("de-a#0", "DE", "GmbH registered office conversion"),  # not requested -> must be filtered out
        chunk("eu-old#0", "EU", "repealed rule cross-border conversion", effective_to="2010-01-01"),
        chunk("eu-future#0", "EU", "future rule cross-border conversion", effective_from="2030-01-01"),
        chunk("cj-late#0", "EU", "judgment cross-border conversion", source_type="judgment",
              decision_date="2027-05-01"),
    ]
    emb = FakeEmbedder()
    vecs = np.asarray(emb.embed([c["text"] for c in chunks]))
    return Retriever(chunks, vecs, emb, "test-snapshot")


def test_case_template_is_valid():
    assert CASE.request.jurisdictions == ["CZ", "SK"]


def test_rejects_non_eu_jurisdiction():
    with pytest.raises(ValueError):
        AnalyzeRequest(profile=REQ.profile, jurisdictions=["US"], reference_date=date(2026, 1, 1), question="hello world")


def test_query_excludes_company_name():
    assert "Nordwind" not in build_query(REQ)


def test_date_filter():
    ref = date(2026, 11, 1)
    assert valid_on({"effective_from": "2020-01-01"}, ref)
    assert not valid_on({"effective_to": "2010-01-01"}, ref)
    assert not valid_on({"effective_from": "2030-01-01"}, ref)
    assert not valid_on({"decision_date": "2027-05-01"}, ref)


def test_retrieval_is_jurisdiction_and_date_aware(retriever):
    ev = retriever.search(REQ, k=10)
    ids = {e.chunk_id for e in ev}
    assert ids == {"eu-a#0", "cz-a#0", "sk-a#0"}
    assert [e.evidence_id for e in ev] == ["E1", "E2", "E3"]


@pytest.mark.parametrize("variant", VARIANTS)
def test_rag_toggle_changes_only_evidence(variant, retriever):
    s = Settings()
    llm = FakeLLM()
    off = generate(REQ, variant, rag=False, llm=llm, settings=s)
    p_off = llm.last_prompt
    on = generate(REQ, variant, rag=True, llm=llm, retriever=retriever, settings=s)
    p_on = llm.last_prompt
    assert off.failure is None and on.failure is None
    assert "<evidence" not in p_off and "<evidence" in p_on
    assert p_on.startswith(p_off.rstrip("\n").rsplit("\n", 1)[0])  # identical up to the evidence line
    assert off.meta.prompt_variant == on.meta.prompt_variant and off.meta.options == on.meta.options
    assert (on.output is None) == (not load_prompt(variant).wants_json)


def test_unparsable_json_is_a_failure():
    out = generate(REQ, "optimized", rag=False, llm=FakeLLM(payload=None), settings=Settings())
    assert out.failure is None
    bad = FakeLLM()
    bad.chat = lambda prompt, json_schema, options: type(FakeLLM().chat(prompt, json_schema=None, options=options))(
        text="not json", prompt_tokens=1, output_tokens=1, latency_ms=1, done_reason="stop")
    assert generate(REQ, "optimized", rag=False, llm=bad, settings=Settings()).failure == "unparsable_output"


def test_retrieval_failure_reported():
    class Broken:
        snapshot_id = "x"

        def search(self, req, k):
            raise RuntimeError("index missing")
    out = generate(REQ, "optimized", rag=True, llm=FakeLLM(), retriever=Broken(), settings=Settings())
    assert out.failure == "retrieval_error"


def test_chunking_respects_size():
    text = "\n".join(f"Paragraph {i} " + "word " * 50 for i in range(40))
    chunks = chunk_text(text, max_chars=800, overlap=100)
    assert len(chunks) > 5 and all(len(c) <= 900 for c in chunks)


def test_egfa_definition():
    rows = [
        {"claim_no": "1", "correct": "1", "supported": "1", "material": "1", "gold_finding_id": "F1", "severity": ""},
        {"claim_no": "2", "correct": "0", "supported": "1", "material": "1", "gold_finding_id": "", "severity": "high"},
        {"claim_no": "3", "correct": "1", "supported": "0", "material": "0", "gold_finding_id": "F2", "severity": ""},
    ]
    s = response_scores(rows, {"F1", "F2"})
    assert s["egfa"] == pytest.approx(1 / 3)  # 1 matched / (2 required + 1 bad material)
    assert s["recall"] == pytest.approx(0.5)
    assert s["precision"] == pytest.approx(1 / 3)
    assert s["critical_error"] is True


def test_freeze_guard(tmp_path):
    from eval.harness.run import FREEZE_FILE, is_frozen
    assert not is_frozen(FREEZE_FILE)  # repo template must stay NOT FROZEN
    f = tmp_path / "freeze.md"
    f.write_text("The line `STATUS: FROZEN` is required.\nSTATUS: NOT FROZEN\n")
    assert not is_frozen(f)
    f.write_text("STATUS: FROZEN\n")
    assert is_frozen(f)


def test_api_mock_mode(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    monkeypatch.setenv("RELOC_MOCK", "1")
    r = TestClient(app).post("/api/analyze", json=REQ.model_dump(mode="json"))
    assert r.status_code == 200
    body = r.json()
    assert body["failure"] is None and body["output"]["findings"]


def test_kappa():
    assert cohen_kappa([1, 0, 1, 0], [1, 0, 1, 0]) == pytest.approx(1.0)
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 1, 0]) == pytest.approx(0.0)
