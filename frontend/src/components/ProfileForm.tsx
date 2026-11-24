import { useState } from "react";
import { EXAMPLES } from "../examples";
import { PILLARS, type AnalyzeRequest, type CompanyProfile, type Jurisdiction, type Topic, type TurnoverBand } from "../types";
import { Card, Spinner } from "./ui";

const BANDS: { id: TurnoverBand; label: string }[] = [
  { id: "unknown", label: "Unknown" },
  { id: "lt_2m", label: "< €2m" },
  { id: "2m_10m", label: "€2m – €10m" },
  { id: "10m_50m", label: "€10m – €50m" },
  { id: "gt_50m", label: "> €50m" },
];

interface Props {
  value: AnalyzeRequest;
  onChange: (r: AnalyzeRequest) => void;
  jurisdictions: Jurisdiction[];
  rag: boolean;
  onRagChange: (v: boolean) => void;
  onSubmit: () => void;
  loading: boolean;
  elapsed: number;
}

export function ProfileForm({ value, onChange, jurisdictions, rag, onRagChange, onSubmit, loading, elapsed }: Props) {
  const [showAll, setShowAll] = useState(false);
  const p = value.profile;
  const setP = (patch: Partial<CompanyProfile>) => onChange({ ...value, profile: { ...p, ...patch } });
  const toggleJ = (code: string) =>
    onChange({
      ...value,
      jurisdictions: value.jurisdictions.includes(code)
        ? value.jurisdictions.filter((j) => j !== code)
        : value.jurisdictions.length >= 6 ? value.jurisdictions : [...value.jurisdictions, code],
    });
  const toggleTopic = (t: Topic) =>
    onChange({ ...value, topics: value.topics.includes(t) ? value.topics.filter((x) => x !== t) : [...value.topics, t] });

  const pilot = jurisdictions.filter((j) => j.pilot);
  const others = jurisdictions.filter((j) => !j.pilot);
  const valid =
    p.name.trim() && p.industry.trim() && p.planned_activity.trim() && value.jurisdictions.length > 0 &&
    value.question.trim().length >= 5 && value.topics.length > 0;

  const chip = (j: Jurisdiction) => {
    const on = value.jurisdictions.includes(j.code);
    return (
      <button
        key={j.code}
        type="button"
        onClick={() => toggleJ(j.code)}
        className={`rounded-full border px-3 py-1 text-sm transition ${
          on ? "border-brand-600 bg-brand-600 text-white" : "border-slate-300 bg-white text-slate-700 hover:border-brand-500"
        }`}
      >
        <span className="font-mono text-xs opacity-70">{j.code}</span> {j.name}
      </button>
    );
  };

  return (
    <form
      className="grid gap-5 lg:grid-cols-[1fr_340px]"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid && !loading) onSubmit();
      }}
    >
      <div className="grid gap-5">
        <Card>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Company profile</h2>
            <select
              className="field w-auto text-xs"
              value=""
              onChange={(e) => {
                const ex = EXAMPLES[Number(e.target.value)];
                if (ex) onChange(ex.request());
              }}
            >
              <option value="">Load a fictional example…</option>
              {EXAMPLES.map((ex, i) => (
                <option key={i} value={i}>{ex.label}</option>
              ))}
            </select>
          </div>
          <p className="mb-4 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800">
            Use fictional or anonymised companies only. This prototype is not designed for confidential client data.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label">Company name (fictional)</label>
              <input className="field" value={p.name} onChange={(e) => setP({ name: e.target.value })} />
            </div>
            <div>
              <label className="label">Industry</label>
              <input className="field" value={p.industry} onChange={(e) => setP({ industry: e.target.value })} />
            </div>
            <div className="sm:col-span-2">
              <label className="label">Planned activity</label>
              <textarea className="field min-h-20" value={p.planned_activity} onChange={(e) => setP({ planned_activity: e.target.value })} />
            </div>
            <div>
              <label className="label">NACE code (optional)</label>
              <input className="field" value={p.nace_code ?? ""} onChange={(e) => setP({ nace_code: e.target.value || null })} />
            </div>
            <div>
              <label className="label">Currently established in</label>
              <select className="field" value={p.current_jurisdiction ?? ""} onChange={(e) => setP({ current_jurisdiction: e.target.value || null })}>
                <option value="">Not yet established</option>
                {jurisdictions.map((j) => (
                  <option key={j.code} value={j.code}>{j.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Preferred legal form</label>
              <input className="field" value={p.legal_form_preference ?? ""} onChange={(e) => setP({ legal_form_preference: e.target.value || null })} />
            </div>
            <div>
              <label className="label">Turnover band</label>
              <select className="field" value={p.turnover_band} onChange={(e) => setP({ turnover_band: e.target.value as TurnoverBand })}>
                {BANDS.map((b) => (
                  <option key={b.id} value={b.id}>{b.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Staff headcount</label>
              <input
                className="field"
                type="number"
                min={0}
                value={p.staff_headcount ?? ""}
                onChange={(e) => setP({ staff_headcount: e.target.value === "" ? null : Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="label">R&amp;D activities</label>
              <select
                className="field"
                value={p.has_rnd == null ? "" : p.has_rnd ? "yes" : "no"}
                onChange={(e) => setP({ has_rnd: e.target.value === "" ? null : e.target.value === "yes" })}
              >
                <option value="">Unknown</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </div>
            {p.has_rnd && (
              <div className="sm:col-span-2">
                <label className="label">R&amp;D description</label>
                <input className="field" value={p.rnd_description ?? ""} onChange={(e) => setP({ rnd_description: e.target.value || null })} />
              </div>
            )}
            <div className="sm:col-span-2">
              <label className="label">Relocation priorities (comma-separated)</label>
              <input
                className="field"
                value={p.relocation_priorities.join(", ")}
                onChange={(e) => setP({ relocation_priorities: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })}
              />
            </div>
          </div>
        </Card>

        <Card>
          <h2 className="mb-1 text-base font-semibold">Candidate member states</h2>
          <p className="mb-3 text-xs text-slate-500">Up to 6. Pilot states have curated official sources in the research corpus.</p>
          <div className="flex flex-wrap gap-2">{pilot.map(chip)}</div>
          <button type="button" className="mt-3 text-xs font-semibold text-brand-600" onClick={() => setShowAll(!showAll)}>
            {showAll ? "Hide other member states" : `Show all ${others.length} other member states`}
          </button>
          {showAll && <div className="mt-3 flex flex-wrap gap-2">{others.map(chip)}</div>}
        </Card>
      </div>

      <div className="grid content-start gap-5">
        <Card>
          <h2 className="mb-4 text-base font-semibold">Research question</h2>
          <label className="label">Question</label>
          <textarea className="field min-h-32" value={value.question} onChange={(e) => onChange({ ...value, question: e.target.value })} />
          <label className="label mt-4">Reference date</label>
          <input className="field" type="date" value={value.reference_date} onChange={(e) => onChange({ ...value, reference_date: e.target.value })} />
          <label className="label mt-4">What to research</label>
          <div className="grid gap-3">
            {PILLARS.map((pl) => (
              <fieldset key={pl.id} className="rounded-md border border-slate-200 p-3">
                <legend className="px-1 text-xs font-semibold text-slate-600">{pl.label}</legend>
                <div className="grid gap-1.5">
                  {pl.topics.map((t) => (
                    <label key={t.id} className="flex items-center gap-2 text-sm">
                      <input type="checkbox" className="accent-brand-600" checked={value.topics.includes(t.id)} onChange={() => toggleTopic(t.id)} />
                      {t.label}
                    </label>
                  ))}
                </div>
              </fieldset>
            ))}
          </div>
          {!p.current_jurisdiction && (
            <p className="mt-2 text-xs text-slate-500">Set "Currently established in" to include exit rules of the origin country.</p>
          )}
          <label className="mt-5 flex items-start gap-2 rounded-md bg-slate-50 p-3 text-sm">
            <input type="checkbox" className="mt-0.5 accent-brand-600" checked={rag} onChange={(e) => onRagChange(e.target.checked)} />
            <span>
              <span className="font-semibold">Use official-source retrieval</span>
              <span className="block text-xs text-slate-500">Off = the same model answers from memory only (research baseline).</span>
            </span>
          </label>
          <button type="submit" className="btn-primary mt-5 w-full" disabled={!valid || loading}>
            {loading ? (
              <>
                <Spinner /> Researching… {elapsed}s
              </>
            ) : (
              "Run pre-feasibility research"
            )}
          </button>
          {loading && <p className="mt-2 text-center text-xs text-slate-500">A local model can take a minute or two.</p>}
          {!valid && !loading && (
            <p className="mt-2 text-center text-xs text-slate-500">Fill in name, industry, activity, at least one state and a question.</p>
          )}
        </Card>
      </div>
    </form>
  );
}
