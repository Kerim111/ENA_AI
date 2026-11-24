"""Shared contract between the web app and the evaluation harness.

Do not rename or retype fields without both team members agreeing (see CLAUDE.md).
Adding new optional fields is fine.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# EU member states (ISO 3166-1 alpha-2; Greece uses "EL" as in EU practice) plus "EU" for EU-wide law.
EU_MEMBER_STATES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "EL", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}
JURISDICTIONS = EU_MEMBER_STATES | {"EU"}


class Topic(str, Enum):
    """Six analysis criteria in two pillars (agreed 2026-11-24)."""

    # Pillar A: legal environment of the destination
    taxation = "taxation"
    subsidies_incentives = "subsidies_incentives"
    industry_regulation = "industry_regulation"
    # Pillar B: cost of moving
    legal_transfer_costs = "legal_transfer_costs"
    exit_entry_penalties = "exit_entry_penalties"
    relocation_costs = "relocation_costs"


PILLARS: dict[str, list[Topic]] = {
    "destination_environment": [Topic.taxation, Topic.subsidies_incentives, Topic.industry_regulation],
    "moving_costs": [Topic.legal_transfer_costs, Topic.exit_entry_penalties, Topic.relocation_costs],
}


def pillar_of(topic: Topic) -> str:
    return next(p for p, ts in PILLARS.items() if topic in ts)


class SourceType(str, Enum):
    legislation = "legislation"
    judgment = "judgment"
    guidance = "guidance"
    incentive_program = "incentive_program"


class TurnoverBand(str, Enum):
    lt_2m = "lt_2m"
    m2_10 = "2m_10m"
    m10_50 = "10m_50m"
    gt_50m = "gt_50m"
    unknown = "unknown"


# ---------------------------------------------------------------- input


class CompanyProfile(BaseModel):
    """A FICTIONAL or anonymized company. Never real client data."""

    name: str = Field(description="Fictional company name; never sent to retrieval")
    industry: str
    nace_code: str | None = None
    planned_activity: str
    current_jurisdiction: str | None = Field(default=None, description="ISO code, or None if not yet established")
    legal_form_preference: str | None = None
    turnover_band: TurnoverBand = TurnoverBand.unknown
    staff_headcount: int | None = Field(default=None, ge=0)
    has_rnd: bool | None = None
    rnd_description: str | None = None
    relocation_priorities: list[str] = Field(default_factory=list)
    notes: str | None = None


class AnalyzeRequest(BaseModel):
    profile: CompanyProfile
    jurisdictions: list[str] = Field(min_length=1, max_length=6)
    reference_date: date
    question: str = Field(min_length=5)
    topics: list[Topic] = Field(default_factory=lambda: list(Topic))

    @field_validator("jurisdictions")
    @classmethod
    def _valid_jurisdictions(cls, v: list[str]) -> list[str]:
        v = [j.upper() for j in v]
        bad = [j for j in v if j not in EU_MEMBER_STATES]
        if bad:
            raise ValueError(f"not EU member-state codes: {bad}")
        return v


# ---------------------------------------------------------------- model output


class CaseLawRef(BaseModel):
    court: str
    case_id: str
    decision_date: str | None = None
    relevant_holding: str
    practical_implication: str | None = None
    applicability_limitations: str | None = None
    source_url: str | None = None


class Finding(BaseModel):
    jurisdiction: str = Field(description="Member-state code or 'EU'")
    topic: Topic
    claim: str
    source_type: SourceType | None = None
    source_title: str | None = None
    source_url: str | None = None
    evidence_id: str | None = Field(default=None, description="Id of the retrieved excerpt, e.g. 'E3'")
    effective_date: str | None = None
    evidence_excerpt: str | None = None
    applicability_conditions: list[str] = Field(default_factory=list)
    # Tangible effect, only when an official source states it (never estimated by the model)
    cost_effect: Literal["cost", "benefit", "neutral"] | None = None
    recurrence: Literal["one_off", "annual", "conditional"] | None = None
    amount_text: str | None = Field(default=None, description="Amount, rate or fee exactly as the source states it")
    amount_eur_min: float | None = None
    amount_eur_max: float | None = None
    status: Literal["supported", "unverified"] = "unverified"
    related_case_law: list[CaseLawRef] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    follow_up_actions: list[str] = Field(default_factory=list)


class ModelOutput(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    dossier_checklist: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- retrieval


class EvidenceChunk(BaseModel):
    evidence_id: str = ""  # assigned per response: E1, E2, ...
    chunk_id: str
    doc_id: str
    source_type: SourceType
    jurisdiction: str
    title: str
    url: str
    publisher: str | None = None
    language: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    decision_date: date | None = None
    court: str | None = None
    case_id: str | None = None
    text: str
    content_hash: str
    score: float = 0.0


# ---------------------------------------------------------------- response


class RunMeta(BaseModel):
    model: str
    model_digest: str | None = None
    options: dict
    prompt_variant: str
    prompt_version: str
    prompt_hash: str
    rag: bool
    index_snapshot: str | None = None
    retrieval_query: str | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None
    warnings: list[str] = Field(default_factory=list)


FailureType = Literal[
    "model_unavailable", "timeout", "retrieval_error", "unparsable_output",
    "output_truncated", "missing_fields", "other",
]


class AnalyzeResponse(BaseModel):
    request: AnalyzeRequest
    output: ModelOutput | None = None  # None for the free-text baseline prompt or on failure
    raw_text: str = ""
    evidence: list[EvidenceChunk] = Field(default_factory=list)
    meta: RunMeta
    failure: FailureType | None = None
    failure_detail: str | None = None


# ---------------------------------------------------------------- dossier (rendered by the app)


class Dossier(BaseModel):
    title: str
    generated_at: datetime
    profile: CompanyProfile
    jurisdictions: list[str]
    reference_date: date
    findings: list[Finding]
    case_law: list[CaseLawRef]
    missing_information: list[str]
    questions_for_counsel: list[str]
    sources: list[EvidenceChunk]
    disclaimer: str = (
        "Pre-feasibility research brief for review by qualified local legal and tax professionals. "
        "Not legal or tax advice, not a determination of eligibility or tax liability."
    )


# ---------------------------------------------------------------- evaluation


class EvalCase(BaseModel):
    """Benchmark case. Gold findings are stored separately (GoldKey) outside the repo."""

    case_id: str
    split: Literal["dev", "val", "test"]
    stratum: Literal["ordinary", "difficult", "edge", "ambiguous"]
    language: Literal["en", "cs", "mixed"]
    topic: Topic
    template_family: str = Field(description="Profile/fact family; used to keep splits leak-free")
    case_law_relevance: Literal["present", "absent", "inconclusive"] = "absent"
    expects_abstention: bool = False
    request: AnalyzeRequest
    notes: str | None = None


class GoldFinding(BaseModel):
    finding_id: str
    claim: str
    required: bool = True
    jurisdiction: str
    source_type: SourceType
    source_url: str
    source_excerpt: str
    effective_date: str | None = None
    case_law: CaseLawRef | None = None
    severity_if_wrong: Literal["low", "medium", "high"] = "medium"


class GoldKey(BaseModel):
    case_id: str
    key_version: str
    verification_level: Literal["team_checked", "dual_checked", "expert_checked"]
    findings: list[GoldFinding]
    notes: str | None = None
