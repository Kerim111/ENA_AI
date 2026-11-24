"""Viability & cost analysis for moving a company from an origin state to candidate destinations.

Two pillars, six criteria (see schemas.PILLARS). The primary output is TANGIBLE: euro amounts for one-off
moving costs, annual effects and the net effect over a horizon, compared with staying put. A fixed weighted
score (0-10) is computed as a reference only.

All arithmetic is deterministic code. Each line item states where its number comes from:
  statutory_rate      rate from backend/app/ranking/indicators.yaml (official source URL, verified flag)
  user_input          figure entered by the user (e.g. from the company's books or a programme decision)
  planning_assumption range from viability/assumptions.yaml (NOT a legal fact; replace with quotes)
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from backend.app.ranking.engine import load_indicators
from backend.app.schemas import EU_MEMBER_STATES, PILLARS, Topic, pillar_of

ASSUMPTIONS_FILE = Path(__file__).parent / "assumptions.yaml"
ATAD_URL = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016L1164"

# Fixed reference weights (sum 100). Pillar A 60 / Pillar B 40: recurring effects of the destination's
# legal environment usually outweigh one-off moving costs over a multi-year horizon.
WEIGHTS: dict[Topic, int] = {
    Topic.taxation: 30,
    Topic.subsidies_incentives: 15,
    Topic.industry_regulation: 15,
    Topic.legal_transfer_costs: 10,
    Topic.exit_entry_penalties: 15,
    Topic.relocation_costs: 15,
}

Kind = Literal["statutory_rate", "user_input", "planning_assumption", "information"]


class Range(BaseModel):
    min: float
    max: float

    @property
    def mid(self) -> float:
        return (self.min + self.max) / 2


class FinancialInputs(BaseModel):
    """Company figures. These stay in the app: they are never sent to the language model."""

    annual_taxable_profit_eur: float | None = Field(default=None, ge=0)
    unrealised_gains_leaving_eur: float | None = Field(
        default=None, ge=0, description="Market value minus tax value of assets that leave the origin's tax net")
    aid_subject_to_repayment_eur: float | None = Field(
        default=None, ge=0, description="Subsidies/incentives received in the origin whose conditions a move would breach")
    employees_relocating: int = Field(default=0, ge=0)
    expected_incentives_eur: dict[str, float] = Field(
        default_factory=dict, description="Country -> expected incentive/grant in EUR (from programme documents)")
    regulation_score: dict[str, float] = Field(
        default_factory=dict, description="Country -> 0-10 rating of the industry's regulatory burden (10 = easiest)")
    legal_cost_quotes: dict[str, Range] = Field(default_factory=dict, description="Country -> quoted legal transfer cost")
    horizon_years: int = Field(default=5, ge=1, le=20)


class ViabilityRequest(BaseModel):
    origin: str | None = Field(default=None, description="Current member state; None = new establishment")
    destinations: list[str] = Field(min_length=1, max_length=6)
    inputs: FinancialInputs = Field(default_factory=FinancialInputs)


class LineItem(BaseModel):
    criterion: Topic
    pillar: str
    label: str
    effect: Literal["cost", "benefit", "neutral"]
    recurrence: Literal["one_off", "annual"]
    eur: Range | None  # None = not quantified
    basis: str
    kind: Kind
    source_url: str | None = None
    verified: bool = False
    in_totals: bool = True


class CriterionScore(BaseModel):
    criterion: Topic
    pillar: str
    weight: int
    score: float
    quantified: bool
    value_eur: float | None  # horizon net value used for scoring (benefit +, cost -)


class Scenario(BaseModel):
    country: str
    is_stay: bool
    line_items: list[LineItem]
    one_off_cost: Range
    one_off_benefit: Range
    annual_net: Range
    horizon_net: Range
    payback_years: float | None
    criteria: list[CriterionScore]
    weighted_score: float
    data_gaps: list[str]


class ViabilityResponse(BaseModel):
    origin: str | None
    horizon_years: int
    weights: dict[str, int]
    scenarios: list[Scenario]  # stay-put first, then destinations by horizon net (midpoint), best first
    note: str = ("Tangible figures are estimates from the stated rates, your inputs and labelled planning assumptions. "
                 "The weighted score is a reference only. Neither is tax or legal advice.")


def load_assumptions(path: Path = ASSUMPTIONS_FILE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _cit(country: str | None, indicators) -> tuple[float | None, str | None, bool]:
    if not country:
        return None, None, False
    v = indicators["headline_cit_rate"].values.get(country)
    return (v.value, v.source_url, v.verified) if v else (None, None, False)


def _line(criterion, label, effect, recurrence, eur, basis, kind, url=None, verified=False, in_totals=True) -> LineItem:
    return LineItem(criterion=criterion, pillar=pillar_of(criterion), label=label, effect=effect, recurrence=recurrence,
                    eur=eur, basis=basis, kind=kind, source_url=url, verified=verified, in_totals=in_totals)


def _scenario_items(country: str, origin: str | None, inp: FinancialInputs, ind, assum) -> tuple[list[LineItem], list[str]]:
    stay = country == origin
    items: list[LineItem] = []
    gaps: list[str] = []
    origin_rate, origin_url, origin_ver = _cit(origin, ind)
    rate, url, ver = _cit(country, ind)

    # --- Pillar A: taxation (annual difference against the origin)
    if stay:
        items.append(_line(Topic.taxation, "Corporate tax: no change", "neutral", "annual", Range(min=0, max=0),
                           "Staying keeps the current tax position.", "information"))
    elif inp.annual_taxable_profit_eur is None:
        gaps.append("annual taxable profit (needed for the tax comparison)")
        items.append(_line(Topic.taxation, "Corporate tax difference", "neutral", "annual", None,
                           "Enter the annual taxable profit to compare tax.", "user_input"))
    elif origin_rate is None or rate is None:
        missing = [c for c, r in ((origin, origin_rate), (country, rate)) if r is None]
        gaps.append(f"headline corporate tax rate for {', '.join(c or 'origin' for c in missing)}")
        items.append(_line(Topic.taxation, "Corporate tax difference", "neutral", "annual", None,
                           "No sourced rate available.", "statutory_rate"))
    else:
        delta = inp.annual_taxable_profit_eur * (origin_rate - rate) / 100
        items.append(_line(Topic.taxation, f"Corporate tax at {rate:g}% vs {origin_rate:g}% in {origin}",
                           "benefit" if delta >= 0 else "cost", "annual", Range(min=abs(delta), max=abs(delta)),
                           f"profit {inp.annual_taxable_profit_eur:,.0f} × ({origin_rate:g}% − {rate:g}%). Headline rates only; "
                           "reduced rates, local taxes, Pillar Two and incentives not modelled.",
                           "statutory_rate", url, ver and origin_ver))

    # --- Pillar A: subsidies and incentives
    inc = inp.expected_incentives_eur.get(country)
    if inc is not None:
        items.append(_line(Topic.subsidies_incentives, "Expected incentive / grant", "benefit", "one_off",
                           Range(min=inc, max=inc), "Entered from programme documents; eligibility not determined.",
                           "user_input"))
    else:
        gaps.append(f"expected incentives in {country} (see subsidy findings)")
        items.append(_line(Topic.subsidies_incentives, "Incentives / grants: none entered", "benefit", "one_off",
                           Range(min=0, max=0),
                           "Counted as 0 until an expected amount is entered from the subsidy findings.", "user_input"))

    # --- Pillar A: industry regulation (qualitative)
    reg = inp.regulation_score.get(country)
    items.append(_line(Topic.industry_regulation, "Industry regulatory burden", "neutral", "annual", None,
                       f"Rated {reg:g}/10 by the user from the regulation findings." if reg is not None else
                       "Not rated. Review the industry-regulation findings and rate 0–10.",
                       "user_input", in_totals=False))
    if reg is None:
        gaps.append(f"regulation rating for {country}")

    if stay:
        for crit, label in ((Topic.legal_transfer_costs, "Legal transfer costs"),
                            (Topic.exit_entry_penalties, "Exit charges"), (Topic.relocation_costs, "Relocation costs")):
            items.append(_line(crit, f"{label}: none when staying", "neutral", "one_off", Range(min=0, max=0),
                               "No move.", "information"))
        return items, gaps

    # --- Pillar B: legal transfer costs
    q = inp.legal_cost_quotes.get(country)
    pc = assum["legal_transfer_costs"]["per_country"].get(country)
    if q:
        items.append(_line(Topic.legal_transfer_costs, "Legal transfer costs (quote)", "cost", "one_off", q,
                           "Quote entered by the user.", "user_input"))
    else:
        rng = Range(**{k: (pc or assum["legal_transfer_costs"]["default"])[k] for k in ("min", "max")})
        items.append(_line(Topic.legal_transfer_costs, "Legal transfer costs", "cost", "one_off", rng,
                           assum["legal_transfer_costs"]["description"] + " Replace with adviser quotes.",
                           "planning_assumption"))

    # --- Pillar B: exit charges (origin) and entry requirements (destination)
    if origin and origin_rate is not None and inp.unrealised_gains_leaving_eur is not None:
        tax = inp.unrealised_gains_leaving_eur * origin_rate / 100
        items.append(_line(Topic.exit_entry_penalties, f"Exit tax in {origin} on unrealised gains", "cost", "one_off",
                           Range(min=tax, max=tax),
                           f"gains {inp.unrealised_gains_leaving_eur:,.0f} × {origin_rate:g}% (ATAD Art. 5). Payment can be "
                           "deferred in instalments over 5 years within the EU/EEA. Assets that stay with a permanent "
                           f"establishment in {origin} are not taxed.", "statutory_rate", ATAD_URL, origin_ver))
    elif origin:
        gaps.append("unrealised gains on assets leaving the origin (exit tax)")
        items.append(_line(Topic.exit_entry_penalties, f"Exit tax in {origin}", "neutral", "one_off", None,
                           "Enter the unrealised gains on assets that leave the origin's tax net.", "user_input",
                           ATAD_URL))
    if inp.aid_subject_to_repayment_eur:
        items.append(_line(Topic.exit_entry_penalties, f"Repayment of aid received in {origin or 'origin'}", "cost",
                           "one_off", Range(min=inp.aid_subject_to_repayment_eur, max=inp.aid_subject_to_repayment_eur),
                           "Aid whose conditions (e.g. keeping jobs or assets for a period) the move would breach. "
                           "Check the aid decision.", "user_input"))
    cap = ind["min_share_capital_eur"].values.get(country)
    if cap:
        items.append(_line(Topic.exit_entry_penalties, "Minimum share capital in destination", "neutral", "one_off",
                           Range(min=cap.value, max=cap.value),
                           "Capital tied up, not a cost; excluded from totals.", "statutory_rate", cap.source_url,
                           cap.verified, in_totals=False))

    # --- Pillar B: relocation costs
    rc = assum["relocation_costs"]
    n = inp.employees_relocating
    rng = Range(min=rc["fixed_setup"]["min"] + n * rc["per_relocating_employee"]["min"],
                max=rc["fixed_setup"]["max"] + n * rc["per_relocating_employee"]["max"])
    items.append(_line(Topic.relocation_costs, f"Relocation ({n} employees moving)", "cost", "one_off", rng,
                       rc["description"] + " Replace with quotes.", "planning_assumption"))
    return items, gaps


def _totals(items: list[LineItem], years: int) -> tuple[Range, Range, Range, Range, float | None]:
    def s(effect, rec, which):
        return sum(getattr(i.eur, which) for i in items
                   if i.in_totals and i.eur and i.effect == effect and i.recurrence == rec)
    one_cost = Range(min=s("cost", "one_off", "min"), max=s("cost", "one_off", "max"))
    one_ben = Range(min=s("benefit", "one_off", "min"), max=s("benefit", "one_off", "max"))
    annual = Range(min=s("benefit", "annual", "min") - s("cost", "annual", "max"),
                   max=s("benefit", "annual", "max") - s("cost", "annual", "min"))
    horizon = Range(min=annual.min * years + one_ben.min - one_cost.max,
                    max=annual.max * years + one_ben.max - one_cost.min)
    net_one_off = one_cost.mid - one_ben.mid
    payback = round(net_one_off / annual.mid, 1) if annual.mid > 0 and net_one_off > 0 else None
    return one_cost, one_ben, annual, horizon, payback


def _criterion_value(items: list[LineItem], crit: Topic, years: int) -> float | None:
    rel = [i for i in items if i.criterion == crit and i.in_totals]
    if not rel or any(i.eur is None for i in rel):
        return None
    v = 0.0
    for i in rel:
        amount = i.eur.mid * (years if i.recurrence == "annual" else 1)
        v += amount if i.effect == "benefit" else -amount if i.effect == "cost" else 0
    return v


def analyse(req: ViabilityRequest) -> ViabilityResponse:
    ind = load_indicators()
    assum = load_assumptions()
    inp = req.inputs
    origin = req.origin.upper() if req.origin else None
    for c in [origin, *req.destinations]:
        if c and c.upper() not in EU_MEMBER_STATES:
            raise ValueError(f"not an EU member-state code: {c}")
    countries = ([origin] if origin else []) + [d.upper() for d in dict.fromkeys(req.destinations) if d.upper() != origin]
    if not countries:
        raise ValueError("no destination different from the origin")

    built = {c: _scenario_items(c, origin, inp, ind, assum) for c in countries}

    # Criterion scores on ONE common euro scale: 5 = no effect (= staying), 10 = the largest absolute euro
    # effect of any criterion in any scenario as a gain, 0 = the same as a loss. Criteria with no euro value
    # (regulation, or missing data) score 5 unless the user rates them.
    vals = {c: {crit: _criterion_value(built[c][0], crit, inp.horizon_years) for crit in WEIGHTS} for c in countries}
    scale = max([abs(v) for c in countries for v in vals[c].values() if v is not None] or [0])
    scores: dict[str, list[CriterionScore]] = {c: [] for c in countries}
    for crit, w in WEIGHTS.items():
        for c in countries:
            if crit == Topic.industry_regulation:
                r = inp.regulation_score.get(c)
                sc, q, v = (float(r) if r is not None else 5.0), r is not None, None
            else:
                v = vals[c][crit]
                q = v is not None
                sc = 5.0 if v is None or scale == 0 else min(10.0, max(0.0, 5 + 5 * v / scale))
            scores[c].append(CriterionScore(criterion=crit, pillar=pillar_of(crit), weight=w, score=round(sc, 2),
                                            quantified=q, value_eur=None if v is None else round(v, 2)))

    scenarios = []
    for c in countries:
        items, gaps = built[c]
        one_cost, one_ben, annual, horizon, payback = _totals(items, inp.horizon_years)
        weighted = sum(cs.score * cs.weight for cs in scores[c]) / sum(WEIGHTS.values())
        scenarios.append(Scenario(country=c, is_stay=c == origin, line_items=items, one_off_cost=one_cost,
                                  one_off_benefit=one_ben, annual_net=annual, horizon_net=horizon,
                                  payback_years=payback, criteria=scores[c], weighted_score=round(weighted, 2),
                                  data_gaps=sorted(set(gaps))))
    scenarios.sort(key=lambda s: (not s.is_stay, -s.horizon_net.mid))
    return ViabilityResponse(origin=origin, horizon_years=inp.horizon_years,
                             weights={t.value: w for t, w in WEIGHTS.items()}, scenarios=scenarios)


__all__ = ["analyse", "ViabilityRequest", "ViabilityResponse", "FinancialInputs", "WEIGHTS", "PILLARS"]
