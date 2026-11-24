"""Jurisdiction- and date-aware hybrid retrieval (BM25 + dense, reciprocal rank fusion).

1. Hard filters: chunk jurisdiction in requested states or "EU"; source valid on the reference
   date (effective_from <= date <= effective_to; judgments decided on or before the date).
2. Rank candidates by BM25 and by cosine similarity, fuse with RRF.
3. Select round-robin across jurisdictions so one state's corpus cannot crowd out another.
"""

from __future__ import annotations

import re
from datetime import date

import numpy as np
from rank_bm25 import BM25Okapi

from backend.app.config import Settings, get_settings
from backend.app.llm.ollama_client import Embedder, OllamaEmbedder
from backend.app.retrieval.store import normalize, read_snapshot
from backend.app.schemas import AnalyzeRequest, EvidenceChunk

RRF_K = 60
_TOKEN = re.compile(r"\w+", re.UNICODE)

TOPIC_TERMS = {
    # Pillar A: destination legal environment
    "taxation": "corporate income tax rate tax base tax residence permanent establishment tax relief research and development deduction",
    "subsidies_incentives": "state aid investment incentive grant subsidy research and development aid eligibility conditions amount",
    "industry_regulation": "licence permit authorisation trade licence regulated activity supervisory authority sector requirements",
    # Pillar B: cost of moving
    "legal_transfer_costs": "cross-border conversion transfer of registered office notary fee court registry fee independent expert report procedure",
    "exit_entry_penalties": "exit taxation transfer of assets unrealised gains deferral instalments repayment of aid clawback deregistration minimum share capital",
    "relocation_costs": "posting of workers employment contract transfer social security registration premises establishment costs",
}
# Exit and transfer rules are found in the law of the state the company LEAVES.
ORIGIN_TOPICS = {"legal_transfer_costs", "exit_entry_penalties", "taxation", "subsidies_incentives"}


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def build_query(req: AnalyzeRequest, topic: str | None = None) -> str:
    """Retrieval query built WITHOUT the company name or free-text notes (privacy: section J).
    With `topic`, the query is focused on that one criterion; without it, all selected topics are included."""
    p = req.profile
    parts = [req.question, f"Industry: {p.industry}", f"Planned activity: {p.planned_activity}"]
    if p.legal_form_preference:
        parts.append(f"Legal form: {p.legal_form_preference}")
    if p.has_rnd:
        parts.append("research and development activities")
    parts += [TOPIC_TERMS[topic]] if topic else [TOPIC_TERMS[t.value] for t in req.topics]
    return "\n".join(parts)


def allowed_jurisdictions(req: AnalyzeRequest, topic: str | None = None) -> list[str]:
    """Requested destinations + EU, plus the origin state for topics governed by the law of the state left."""
    out = list(req.jurisdictions)
    origin = req.profile.current_jurisdiction
    if origin and origin not in out and (topic is None or topic in ORIGIN_TOPICS):
        out.append(origin)
    return out + ["EU"]


def _d(v) -> date | None:
    if v in (None, ""):
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def valid_on(chunk: dict, ref: date) -> bool:
    ef, et, dd = _d(chunk.get("effective_from")), _d(chunk.get("effective_to")), _d(chunk.get("decision_date"))
    if ef and ef > ref:
        return False
    if et and et < ref:
        return False
    if dd and dd > ref:
        return False
    return True


def _ranks(scores: np.ndarray) -> np.ndarray:
    order = np.argsort(-scores, kind="stable")
    ranks = np.empty_like(order)
    ranks[order] = np.arange(len(order))
    return ranks


class Retriever:
    def __init__(self, chunks: list[dict], embeddings: np.ndarray, embedder: Embedder, snapshot_id: str):
        self.chunks = chunks
        self.emb = normalize(embeddings)
        self.embedder = embedder
        self.snapshot_id = snapshot_id
        self._tokens = [tokenize(c["title"] + " " + c["text"]) for c in chunks]

    @classmethod
    def load(cls, settings: Settings | None = None, snapshot_id: str | None = None) -> "Retriever":
        s = settings or get_settings()
        sid, chunks, emb, manifest = read_snapshot(s.index_dir, snapshot_id)
        if manifest["embed_model"] != s.embed_model:
            raise ValueError(f"index built with {manifest['embed_model']}, settings use {s.embed_model}")
        return cls(chunks, emb, OllamaEmbedder(s), sid)

    def candidates(self, req: AnalyzeRequest, topic: str | None = None) -> list[int]:
        allowed = set(allowed_jurisdictions(req, topic))
        return [i for i, c in enumerate(self.chunks)
                if c["jurisdiction"] in allowed and valid_on(c, req.reference_date)]

    def _search_one(self, req: AnalyzeRequest, topic: str | None, k: int, min_rel_score: float) -> list[tuple[int, float]]:
        """Returns [(chunk index, fused score)] for one query, jurisdiction-balanced."""
        idx = self.candidates(req, topic)
        if not idx:
            return []
        query = build_query(req, topic)
        qv = normalize(np.asarray(self.embedder.embed([query])[0], dtype=np.float32))
        dense = self.emb[idx] @ qv
        bm25 = np.asarray(BM25Okapi([self._tokens[i] for i in idx]).get_scores(tokenize(query)))
        fused = 1.0 / (RRF_K + _ranks(dense) + 1) + 1.0 / (RRF_K + _ranks(bm25) + 1)

        # round-robin across jurisdictions, but only among chunks that are reasonably relevant:
        # otherwise a state with a thin corpus gets padded with boilerplate.
        order = [o for o in np.argsort(-fused, kind="stable") if fused[o] >= min_rel_score * fused.max()]
        # jurisdictions enter the round-robin in order of their best match, so a strongly relevant EU or
        # origin-state source is not crowded out by a fixed destination-first order
        groups: dict[str, list[int]] = {}
        for o in order:
            groups.setdefault(self.chunks[idx[o]]["jurisdiction"], []).append(int(o))
        picked: list[int] = []
        while len(picked) < k and any(groups.values()):
            for j in groups:
                if groups[j] and len(picked) < k:
                    picked.append(groups[j].pop(0))
        return [(idx[o], float(fused[o])) for o in picked]

    def search(self, req: AnalyzeRequest, k: int = 8, min_rel_score: float = 0.4,
               max_per_doc: int = 2) -> list[EvidenceChunk]:
        """One focused query per selected topic, so both pillars get evidence; merged and de-duplicated."""
        topics = [t.value for t in req.topics] or [None]
        best: dict[int, float] = {}
        per_doc: dict[str, int] = {}
        rounds = [self._search_one(req, t, 3 * k, min_rel_score) for t in topics]
        # interleave topic results so every topic is represented before any gets a second slot;
        # a chunk already picked for another topic does not use up a slot, and no single document
        # (e.g. one long judgment) takes more than max_per_doc slots
        for r in range(3 * k):
            for res in rounds:
                if r < len(res):
                    ci, score = res[r]
                    doc = self.chunks[ci]["doc_id"]
                    if ci in best:
                        best[ci] = max(best[ci], score)
                    elif len(best) < k and per_doc.get(doc, 0) < max_per_doc:
                        best[ci] = score
                        per_doc[doc] = per_doc.get(doc, 0) + 1
        picked = sorted(best, key=lambda ci: -best[ci])

        out = []
        for n, ci in enumerate(picked, start=1):
            c = self.chunks[ci]
            fields = {f: c.get(f) for f in EvidenceChunk.model_fields if f in c}
            out.append(EvidenceChunk(**fields, evidence_id=f"E{n}", score=best[ci]))
        return out
