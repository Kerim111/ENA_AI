// Mirrors backend/app/schemas.py and backend/app/ranking/engine.py. Keep in sync with the contract.

export type Topic =
  | "taxation" | "subsidies_incentives" | "industry_regulation"
  | "legal_transfer_costs" | "exit_entry_penalties" | "relocation_costs";
export type Pillar = "destination_environment" | "moving_costs";

export const PILLARS: { id: Pillar; label: string; topics: { id: Topic; label: string }[] }[] = [
  {
    id: "destination_environment",
    label: "Legal environment of the destination",
    topics: [
      { id: "taxation", label: "Taxation" },
      { id: "subsidies_incentives", label: "Subsidies & incentives" },
      { id: "industry_regulation", label: "Industry regulation" },
    ],
  },
  {
    id: "moving_costs",
    label: "Cost of moving",
    topics: [
      { id: "legal_transfer_costs", label: "Legal transfer costs" },
      { id: "exit_entry_penalties", label: "Exit / entry charges" },
      { id: "relocation_costs", label: "Relocation costs" },
    ],
  },
];
export const ALL_TOPICS: Topic[] = PILLARS.flatMap((p) => p.topics.map((t) => t.id));
export const TOPIC_LABEL = Object.fromEntries(PILLARS.flatMap((p) => p.topics.map((t) => [t.id, t.label]))) as Record<Topic, string>;
export const pillarOf = (t: Topic): Pillar => PILLARS.find((p) => p.topics.some((x) => x.id === t))!.id;
export type SourceType = "legislation" | "judgment" | "guidance" | "incentive_program";
export type TurnoverBand = "lt_2m" | "2m_10m" | "10m_50m" | "gt_50m" | "unknown";

export interface CompanyProfile {
  name: string;
  industry: string;
  nace_code?: string | null;
  planned_activity: string;
  current_jurisdiction?: string | null;
  legal_form_preference?: string | null;
  turnover_band: TurnoverBand;
  staff_headcount?: number | null;
  has_rnd?: boolean | null;
  rnd_description?: string | null;
  relocation_priorities: string[];
  notes?: string | null;
}

export interface AnalyzeRequest {
  profile: CompanyProfile;
  jurisdictions: string[];
  reference_date: string;
  question: string;
  topics: Topic[];
}

export interface CaseLawRef {
  court: string;
  case_id: string;
  decision_date?: string | null;
  relevant_holding: string;
  practical_implication?: string | null;
  applicability_limitations?: string | null;
  source_url?: string | null;
}

export interface Finding {
  jurisdiction: string;
  topic: Topic;
  claim: string;
  source_type?: SourceType | null;
  source_title?: string | null;
  source_url?: string | null;
  evidence_id?: string | null;
  effective_date?: string | null;
  evidence_excerpt?: string | null;
  applicability_conditions: string[];
  cost_effect?: "cost" | "benefit" | "neutral" | null;
  recurrence?: "one_off" | "annual" | "conditional" | null;
  amount_text?: string | null;
  amount_eur_min?: number | null;
  amount_eur_max?: number | null;
  status: "supported" | "unverified";
  related_case_law: CaseLawRef[];
  missing_information: string[];
  follow_up_actions: string[];
}

export interface ModelOutput {
  findings: Finding[];
  dossier_checklist: string[];
  unresolved_questions: string[];
}

export interface EvidenceChunk {
  evidence_id: string;
  chunk_id: string;
  doc_id: string;
  source_type: SourceType;
  jurisdiction: string;
  title: string;
  url: string;
  publisher?: string | null;
  language?: string | null;
  effective_from?: string | null;
  effective_to?: string | null;
  decision_date?: string | null;
  court?: string | null;
  case_id?: string | null;
  text: string;
  content_hash: string;
  score: number;
}

export interface RunMeta {
  model: string;
  model_digest?: string | null;
  options: Record<string, number>;
  prompt_variant: string;
  prompt_version: string;
  prompt_hash: string;
  rag: boolean;
  index_snapshot?: string | null;
  retrieval_query?: string | null;
  prompt_tokens?: number | null;
  output_tokens?: number | null;
  latency_ms?: number | null;
  warnings: string[];
}

export interface AnalyzeResponse {
  request: AnalyzeRequest;
  output: ModelOutput | null;
  raw_text: string;
  evidence: EvidenceChunk[];
  meta: RunMeta;
  failure: string | null;
  failure_detail: string | null;
}

export interface Jurisdiction {
  code: string;
  name: string;
  pilot: boolean;
}

export interface Health {
  mock: boolean;
  model: string;
  embed_model: string;
  index_snapshot: string | null;
  prompt_variant: string;
}

export interface IndicatorValue {
  value: number;
  source_url: string;
  as_of: string;
  verified: boolean;
  note?: string | null;
  user_override?: boolean;
}

export interface Indicator {
  id: string;
  name: string;
  direction: "cost" | "benefit";
  unit: string;
  description: string;
  values: Record<string, IndicatorValue>;
}

export interface Range {
  min: number;
  max: number;
}

export interface FinancialInputs {
  annual_taxable_profit_eur: number | null;
  unrealised_gains_leaving_eur: number | null;
  aid_subject_to_repayment_eur: number | null;
  employees_relocating: number;
  expected_incentives_eur: Record<string, number>;
  regulation_score: Record<string, number>;
  legal_cost_quotes: Record<string, Range>;
  horizon_years: number;
}

export interface ViabilityRequest {
  origin: string | null;
  destinations: string[];
  inputs: FinancialInputs;
}

export interface LineItem {
  criterion: Topic;
  pillar: Pillar;
  label: string;
  effect: "cost" | "benefit" | "neutral";
  recurrence: "one_off" | "annual";
  eur: Range | null;
  basis: string;
  kind: "statutory_rate" | "user_input" | "planning_assumption" | "information";
  source_url: string | null;
  verified: boolean;
  in_totals: boolean;
}

export interface CriterionScore {
  criterion: Topic;
  pillar: Pillar;
  weight: number;
  score: number;
  quantified: boolean;
  value_eur: number | null;
}

export interface Scenario {
  country: string;
  is_stay: boolean;
  line_items: LineItem[];
  one_off_cost: Range;
  one_off_benefit: Range;
  annual_net: Range;
  horizon_net: Range;
  payback_years: number | null;
  criteria: CriterionScore[];
  weighted_score: number;
  data_gaps: string[];
}

export interface ViabilityResponse {
  origin: string | null;
  horizon_years: number;
  weights: Record<Topic, number>;
  scenarios: Scenario[];
  note: string;
}
