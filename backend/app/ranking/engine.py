"""Transparent multi-criteria country comparison: weighted sum or TOPSIS, with weight sensitivity.

This is a decision aid built on attributed inputs. It is NOT evidence that a country is legally or
financially the best choice (worksheet sections A and P).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, Field

INDICATORS_FILE = Path(__file__).parent / "indicators.yaml"


class IndicatorValue(BaseModel):
    value: float
    source_url: str
    as_of: str
    verified: bool = False
    note: str | None = None
    user_override: bool = False


class Indicator(BaseModel):
    id: str
    name: str
    direction: Literal["cost", "benefit"]
    unit: str
    description: str
    values: dict[str, IndicatorValue]


class RankRequest(BaseModel):
    countries: list[str] = Field(min_length=2)
    weights: dict[str, float] = Field(description="indicator id -> non-negative weight")
    method: Literal["weighted_sum", "topsis"] = "weighted_sum"
    overrides: dict[str, dict[str, IndicatorValue]] = Field(
        default_factory=dict, description="indicator id -> country -> user-entered value with source")


class CountryScore(BaseModel):
    country: str
    rank: int
    score: float
    contributions: dict[str, float]  # indicator id -> weighted normalised contribution (weighted sum only)
    values: dict[str, IndicatorValue]


class SensitivityResult(BaseModel):
    indicator: str
    change: str  # "+20%" or "-20%"
    top_country: str
    ranking: list[str]
    ranking_changed: bool


class RankResponse(BaseModel):
    method: str
    weights_normalised: dict[str, float]
    results: list[CountryScore]
    excluded: dict[str, str]  # country -> reason
    sensitivity: list[SensitivityResult]
    stable_top: bool
    unverified_inputs: int
    disclaimer: str = ("Scenario-dependent decision support from the listed indicators and your weights. "
                       "Not a recommendation and not proof that a country is legally or financially optimal.")


def load_indicators(path: Path = INDICATORS_FILE) -> dict[str, Indicator]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))["indicators"]
    return {d["id"]: Indicator.model_validate(d) for d in data}


def _normalise_weights(weights: dict[str, float]) -> dict[str, float]:
    w = {k: max(0.0, float(v)) for k, v in weights.items()}
    total = sum(w.values())
    if total <= 0:
        raise ValueError("at least one weight must be positive")
    return {k: v / total for k, v in w.items() if v > 0}


def _scores(matrix: np.ndarray, weights: np.ndarray, benefit: np.ndarray, method: str) -> tuple[np.ndarray, np.ndarray]:
    """matrix: countries x indicators. Returns (scores, contributions)."""
    if method == "weighted_sum":
        lo, hi = matrix.min(axis=0), matrix.max(axis=0)
        span = np.where(hi - lo == 0, 1.0, hi - lo)
        norm = np.where(benefit, (matrix - lo) / span, (hi - matrix) / span)
        norm = np.where(hi - lo == 0, 1.0, norm)  # all equal -> no discrimination
        contrib = norm * weights
        return contrib.sum(axis=1), contrib
    # TOPSIS
    denom = np.sqrt((matrix ** 2).sum(axis=0))
    norm = matrix / np.where(denom == 0, 1.0, denom)
    v = norm * weights
    ideal = np.where(benefit, v.max(axis=0), v.min(axis=0))
    anti = np.where(benefit, v.min(axis=0), v.max(axis=0))
    d_plus = np.sqrt(((v - ideal) ** 2).sum(axis=1))
    d_minus = np.sqrt(((v - anti) ** 2).sum(axis=1))
    closeness = np.where(d_plus + d_minus == 0, 1.0, d_minus / np.where(d_plus + d_minus == 0, 1, d_plus + d_minus))
    return closeness, np.zeros_like(matrix)


def _order(countries: list[str], scores: np.ndarray) -> list[str]:
    # stable tie-break by country code so identical inputs always give identical output
    return [countries[i] for i in sorted(range(len(countries)), key=lambda i: (-round(float(scores[i]), 12), countries[i]))]


def rank(req: RankRequest, indicators: dict[str, Indicator] | None = None) -> RankResponse:
    indicators = indicators or load_indicators()
    unknown = [k for k in req.weights if k not in indicators]
    if unknown:
        raise ValueError(f"unknown indicators: {unknown}")
    w = _normalise_weights(req.weights)
    ids = list(w)

    def value(ind_id: str, country: str) -> IndicatorValue | None:
        ov = req.overrides.get(ind_id, {}).get(country)
        if ov is not None:
            return ov.model_copy(update={"user_override": True})
        return indicators[ind_id].values.get(country)

    countries, excluded = [], {}
    for c in dict.fromkeys(x.upper() for x in req.countries):
        missing = [i for i in ids if value(i, c) is None]
        if missing:
            excluded[c] = f"no value for {', '.join(missing)}"
        else:
            countries.append(c)
    if len(countries) < 2:
        raise ValueError(f"need at least two countries with complete data; excluded: {excluded}")

    matrix = np.array([[value(i, c).value for i in ids] for c in countries], dtype=float)
    benefit = np.array([indicators[i].direction == "benefit" for i in ids])
    weights = np.array([w[i] for i in ids])
    scores, contrib = _scores(matrix, weights, benefit, req.method)
    order = _order(countries, scores)

    results = []
    for c in order:
        k = countries.index(c)
        results.append(CountryScore(
            country=c, rank=order.index(c) + 1, score=round(float(scores[k]), 4),
            contributions={i: round(float(contrib[k, j]), 4) for j, i in enumerate(ids)},
            values={i: value(i, c) for i in ids}))

    sens = []
    for j, i in enumerate(ids):
        if len(ids) == 1:
            break
        for factor, label in ((1.2, "+20%"), (0.8, "-20%")):
            w2 = weights.copy()
            w2[j] *= factor
            w2 = w2 / w2.sum()
            s2, _ = _scores(matrix, w2, benefit, req.method)
            o2 = _order(countries, s2)
            sens.append(SensitivityResult(indicator=i, change=label, top_country=o2[0], ranking=o2,
                                          ranking_changed=o2 != order))
    unverified = sum(1 for r in results for v in r.values.values() if not v.verified)
    return RankResponse(method=req.method, weights_normalised={k: round(v, 4) for k, v in w.items()},
                        results=results, excluded=excluded, sensitivity=sens,
                        stable_top=all(s.top_country == order[0] for s in sens), unverified_inputs=unverified)
