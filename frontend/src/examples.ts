import { ALL_TOPICS, type AnalyzeRequest } from "./types";

const today = () => new Date().toISOString().slice(0, 10);

// Fictional companies only. Never enter real client data in this prototype.
export const EXAMPLES: { label: string; request: () => AnalyzeRequest }[] = [
  {
    label: "SaaS company moving its registered office (CZ → SK)",
    request: () => ({
      profile: {
        name: "Fictional Nordwind Analytics s.r.o.",
        industry: "Software / SaaS",
        nace_code: "62.01",
        planned_activity:
          "Move the registered office of an existing Czech limited liability company to another member state while keeping the development team in Prague.",
        current_jurisdiction: "CZ",
        legal_form_preference: "private limited liability company",
        turnover_band: "2m_10m",
        staff_headcount: 35,
        has_rnd: true,
        rnd_description: "Machine-learning features for logistics software",
        relocation_priorities: ["legal certainty", "low administrative burden", "access to R&D incentives"],
        notes: null,
      },
      jurisdictions: ["CZ", "SK"],
      reference_date: today(),
      question:
        "Can the company move only its registered office from Czechia to Slovakia without moving its real head office, and which EU rules and court decisions are relevant?",
      topics: ALL_TOPICS,
    }),
  },
  {
    label: "German manufacturer comparing IE, NL and CZ",
    request: () => ({
      profile: {
        name: "Fictional Lumen Components GmbH",
        industry: "Electronic components manufacturing",
        nace_code: "26.11",
        planned_activity: "Move the company (registered office, production line and R&D team of 10) out of Germany.",
        current_jurisdiction: "DE",
        legal_form_preference: "private limited company",
        turnover_band: "2m_10m",
        staff_headcount: 18,
        has_rnd: true,
        rnd_description: "Low-power sensor design",
        relocation_priorities: ["lower tax", "R&D support", "low exit costs"],
        notes: null,
      },
      jurisdictions: ["IE", "NL", "CZ"],
      reference_date: today(),
      question:
        "What would moving the company cost (transfer procedure, exit taxation in Germany, repayment of aid) and how do taxation, incentives and industry regulation compare in each destination?",
      topics: ALL_TOPICS,
    }),
  },
];

export const EMPTY_REQUEST = (): AnalyzeRequest => ({
  profile: {
    name: "",
    industry: "",
    nace_code: null,
    planned_activity: "",
    current_jurisdiction: null,
    legal_form_preference: null,
    turnover_band: "unknown",
    staff_headcount: null,
    has_rnd: null,
    rnd_description: null,
    relocation_priorities: [],
    notes: null,
  },
  jurisdictions: [],
  reference_date: today(),
  question: "",
  topics: ALL_TOPICS,
});
