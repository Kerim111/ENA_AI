"""HTTP API for the web app.

    RELOC_MOCK=1 uv run uvicorn backend.app.main:app --reload   # fake findings, no model needed
    uv run uvicorn backend.app.main:app --reload                # real model + index
"""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse

from backend.app.config import get_settings
from backend.app.countries import COUNTRY_NAMES, PILOT
from backend.app.dossier.render import build_dossier, to_html, to_markdown
from backend.app.pipeline import generate
from backend.app.ranking.engine import RankRequest, RankResponse, load_indicators, rank
from pydantic import BaseModel

from backend.app.schemas import PILLARS, AnalyzeRequest, AnalyzeResponse
from backend.app.viability.engine import WEIGHTS, ViabilityRequest, ViabilityResponse, analyse

app = FastAPI(title="EU Company Relocation Assistant", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

APP_PROMPT_VARIANT = "optimized"  # switch to the frozen best variant after validation


@app.get("/api/health")
def health() -> dict:
    s = get_settings()
    cur = s.index_dir / "CURRENT"
    return {
        "mock": s.mock,
        "model": s.model,
        "embed_model": s.embed_model,
        "index_snapshot": cur.read_text().strip() if cur.exists() else None,
        "prompt_variant": APP_PROMPT_VARIANT,
    }


@app.get("/api/jurisdictions")
def jurisdictions() -> list[dict]:
    return [{"code": c, "name": n, "pilot": c in PILOT} for c, n in sorted(COUNTRY_NAMES.items(), key=lambda x: x[1])]


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest, rag: bool = True) -> AnalyzeResponse:
    s = get_settings()
    # in mock mode skip retrieval so the frontend works without an index
    return generate(req, APP_PROMPT_VARIANT, rag=rag and not s.mock, settings=s)


@app.get("/api/indicators")
def indicators() -> list[dict]:
    return [i.model_dump() for i in load_indicators().values()]


@app.post("/api/rank", response_model=RankResponse)
def rank_countries(req: RankRequest) -> RankResponse:
    try:
        return rank(req)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.get("/api/viability/weights")
def viability_weights() -> dict:
    return {"weights": {t.value: w for t, w in WEIGHTS.items()},
            "pillars": {p: [t.value for t in ts] for p, ts in PILLARS.items()}}


@app.post("/api/viability", response_model=ViabilityResponse)
def viability(req: ViabilityRequest) -> ViabilityResponse:
    try:
        return analyse(req)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


class DossierRequest(BaseModel):
    analysis: AnalyzeResponse
    viability: ViabilityResponse | None = None


@app.post("/api/dossier")
def dossier(body: DossierRequest, format: Literal["md", "html"] = "md"):
    d = build_dossier(body.analysis)
    md = to_markdown(d, body.analysis, body.viability)
    if format == "html":
        return HTMLResponse(to_html(md, d.title))
    return PlainTextResponse(md, media_type="text/markdown; charset=utf-8")
