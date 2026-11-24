import { useEffect, useState } from "react";
import { api } from "../api";
import {
  PILLARS, TOPIC_LABEL, pillarOf,
  type AnalyzeResponse, type FinancialInputs, type Jurisdiction, type LineItem, type Range,
  type Scenario, type ViabilityRequest, type ViabilityResponse,
} from "../types";
import { Badge, Card, Empty, ExtLink, Spinner, type Tone } from "./ui";

export interface ViabilityForm {
  origin: string | null;
  destinations: string[];
  inputs: FinancialInputs;
}

export const EMPTY_VIABILITY = (): ViabilityForm => ({
  origin: null,
  destinations: [],
  inputs: {
    annual_taxable_profit_eur: null,
    unrealised_gains_leaving_eur: null,
    aid_subject_to_repayment_eur: null,
    employees_relocating: 0,
    expected_incentives_eur: {},
    regulation_score: {},
    legal_cost_quotes: {},
    horizon_years: 5,
  },
});

const eur0 = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const fmt = (n: number) => eur0.format(Math.round(n));
const mid = (r: Range) => (r.min + r.max) / 2;
export const fmtRange = (r: Range | null | undefined) =>
  !r ? "not quantified" : r.min === r.max ? fmt(r.min) : `${fmt(r.min)} – ${fmt(r.max)}`;
const signTone = (n: number): string => (n > 0 ? "text-emerald-700" : n < 0 ? "text-rose-700" : "text-slate-600");

const KIND: Record<LineItem["kind"], [Tone, string, string]> = {
  statutory_rate: ["blue", "Statutory rate", "Rate from an official source listed in indicators.yaml"],
  user_input: ["purple", "Your input", "A figure you entered"],
  planning_assumption: ["amber", "Planning assumption", "Typical range, not a legal fact. Replace with a real quote."],
  information: ["slate", "Information", "Shown for context, not counted in the totals"],
};

function NumberField({ label, value, onChange, hint }: {
  label: string; value: number | null | undefined; onChange: (v: number | null) => void; hint?: string;
}) {
  return (
    <div>
      <label className="label">{label}</label>
      <input
        className="field" type="number" min={0} inputMode="decimal"
        value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Math.max(0, Number(e.target.value)))}
      />
      {hint && <p className="mt-1 text-[11px] text-slate-500">{hint}</p>}
    </div>
  );
}

function setMap<T>(m: Record<string, T>, k: string, v: T | null): Record<string, T> {
  const next = { ...m };
  if (v == null) delete next[k];
  else next[k] = v;
  return next;
}

function ScoreBar({ score }: { score: number }) {
  const pct = Math.max(0, Math.min(100, score * 10));
  return (
    <div className="relative h-2 w-full rounded-full bg-slate-100">
      <div className="absolute inset-y-0 left-1/2 w-px bg-slate-400" title="5 = same as staying" />
      <div
        className={`h-2 rounded-full ${score >= 5 ? "bg-emerald-500" : "bg-rose-500"}`}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

function ScenarioDetail({ s, name, resp, horizon }: {
  s: Scenario; name: (c: string) => string; resp: AnalyzeResponse | null; horizon: number;
}) {
  const findings = (resp?.output?.findings ?? []).filter(
    (f) => f.jurisdiction === s.country || f.jurisdiction === "EU",
  );
  return (
    <Card className="grid gap-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-base font-semibold">
          {s.is_stay ? `Stay in ${name(s.country)}` : `Move to ${name(s.country)}`}
        </h3>
        <span className="text-sm text-slate-500">
          Reference score <span className="font-semibold text-slate-800">{s.weighted_score.toFixed(2)}</span> / 10
        </span>
      </div>

      {PILLARS.map((p) => {
        const items = s.line_items.filter((i) => i.pillar === p.id);
        const related = findings.filter((f) => pillarOf(f.topic) === p.id);
        return (
          <section key={p.id} className="grid gap-2">
            <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">{p.label}</h4>
            {items.length === 0 && <p className="text-sm text-slate-500">No line items.</p>}
            <ul className="grid gap-2">
              {items.map((i, k) => {
                const [tone, label, title] = KIND[i.kind];
                return (
                  <li key={k} className={`rounded-lg border p-3 text-sm ${i.in_totals ? "border-slate-200" : "border-dashed border-slate-300 bg-slate-50/60"}`}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-medium text-slate-900">{i.label}</p>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          <Badge>{TOPIC_LABEL[i.criterion]}</Badge>
                          <Badge tone={tone} title={title}>{label}</Badge>
                          <Badge>{i.recurrence === "annual" ? "Every year" : "One-off"}</Badge>
                          {i.kind === "statutory_rate" && (
                            <Badge tone={i.verified ? "green" : "amber"}>{i.verified ? "Verified" : "Not yet verified"}</Badge>
                          )}
                          {!i.in_totals && <Badge>Not in totals</Badge>}
                        </div>
                      </div>
                      <p className={`whitespace-nowrap font-semibold ${i.eur == null ? "text-slate-400" : i.effect === "benefit" ? "text-emerald-700" : i.effect === "cost" ? "text-rose-700" : "text-slate-700"}`}>
                        {i.eur == null ? "not quantified" : <><span className="mr-1 text-[11px] font-semibold uppercase">{i.effect === "benefit" ? "Benefit" : i.effect === "cost" ? "Cost" : ""}</span>{fmtRange(i.eur)}</>}
                      </p>
                    </div>
                    <p className="mt-2 text-xs text-slate-600">{i.basis}</p>
                    {i.source_url && <p className="mt-1 text-xs"><ExtLink href={i.source_url}>Source</ExtLink></p>}
                  </li>
                );
              })}
            </ul>
            {related.length > 0 && (
              <details className="rounded-lg bg-slate-50 p-3 text-sm">
                <summary className="cursor-pointer text-xs font-semibold text-brand-600">
                  Research findings for this pillar ({related.length})
                </summary>
                <ul className="mt-2 grid gap-2">
                  {related.map((f, k) => (
                    <li key={k}>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge tone={f.status === "supported" ? "green" : "amber"}>{f.status}</Badge>
                        <Badge>{f.jurisdiction}</Badge>
                        <Badge>{TOPIC_LABEL[f.topic]}</Badge>
                        {f.amount_text && <Badge tone="orange">{f.amount_text}</Badge>}
                      </div>
                      <p className="mt-1 text-slate-700">{f.claim}</p>
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-[11px] text-slate-500">
                  Amounts quoted by the model are shown for review only. They are not added to the totals; enter a figure
                  above once a professional has confirmed it.
                </p>
              </details>
            )}
          </section>
        );
      })}

      <section>
        <h4 className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-500">Weighted criteria (reference)</h4>
        <div className="grid gap-2">
          {s.criteria.map((c) => (
            <div key={c.criterion} className="grid grid-cols-[minmax(0,9rem)_1fr_3rem] items-center gap-3 text-sm">
              <span className="truncate" title={TOPIC_LABEL[c.criterion]}>
                {TOPIC_LABEL[c.criterion]} <span className="text-xs text-slate-400">×{c.weight}</span>
              </span>
              <ScoreBar score={c.score} />
              <span className="text-right tabular-nums">{c.score.toFixed(1)}</span>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-slate-500">
          5 = same as staying. Scores share one euro scale over {horizon} years, so they follow the money; industry regulation
          uses your 0–10 rating.
        </p>
      </section>

      {s.data_gaps.length > 0 && (
        <div className="rounded-md bg-amber-50 p-3">
          <p className="label text-amber-800">Data gaps</p>
          <ul className="list-disc pl-5 text-sm text-amber-900">{s.data_gaps.map((g, i) => <li key={i}>{g}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}

interface Props {
  form: ViabilityForm;
  onFormChange: (f: ViabilityForm) => void;
  result: ViabilityResponse | null;
  onResult: (r: ViabilityResponse | null) => void;
  jurisdictions: Jurisdiction[];
  resp: AnalyzeResponse | null;
  profileOrigin: string | null | undefined;
  profileDestinations: string[];
}

export function Viability({ form, onFormChange, result, onResult, jurisdictions, resp, profileOrigin, profileDestinations }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [weights, setWeights] = useState<Record<string, number> | null>(null);
  const name = (c: string) => jurisdictions.find((j) => j.code === c)?.name ?? c;
  const inp = form.inputs;
  const setInp = (patch: Partial<FinancialInputs>) => onFormChange({ ...form, inputs: { ...inp, ...patch } });

  const fromProfile = () =>
    onFormChange({
      ...form,
      origin: profileOrigin ?? null,
      destinations: profileDestinations.filter((d) => d !== profileOrigin).slice(0, 6),
    });

  useEffect(() => {
    if (form.destinations.length === 0 && profileDestinations.length > 0) fromProfile();
    api.viabilityWeights().then((w) => setWeights(w.weights)).catch(() => setWeights(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleDest = (c: string) =>
    onFormChange({
      ...form,
      destinations: form.destinations.includes(c)
        ? form.destinations.filter((d) => d !== c)
        : form.destinations.length >= 6 ? form.destinations : [...form.destinations, c],
    });

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const req: ViabilityRequest = { origin: form.origin, destinations: form.destinations, inputs: inp };
      const r = await api.viability(req);
      onResult(r);
      setSelected(r.scenarios.find((s) => !s.is_stay)?.country ?? r.scenarios[0]?.country ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const shownWeights = weights ?? result?.weights ?? null;
  const sel = result?.scenarios.find((s) => s.country === selected) ?? null;
  const destOptions = jurisdictions.filter((j) => j.code !== form.origin);

  return (
    <div className="grid gap-5 lg:grid-cols-[360px_1fr]">
      <form className="grid content-start gap-5" onSubmit={(e) => { e.preventDefault(); if (form.destinations.length && !loading) run(); }}>
        <Card className="grid gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Move scenario</h2>
            {profileDestinations.length > 0 && (
              <button type="button" className="text-xs font-semibold text-brand-600" onClick={fromProfile}>Use profile countries</button>
            )}
          </div>
          <p className="rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
            These figures stay in the app. They are never sent to the language model. All arithmetic is done by code.
          </p>
          <div>
            <label className="label">Moving from</label>
            <select
              className="field" value={form.origin ?? ""}
              onChange={(e) => {
                const o = e.target.value || null;
                onFormChange({ ...form, origin: o, destinations: form.destinations.filter((d) => d !== o) });
              }}
            >
              <option value="">Not yet established (new set-up)</option>
              {jurisdictions.map((j) => <option key={j.code} value={j.code}>{j.name}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Destinations (up to 6)</label>
            <div className="flex flex-wrap gap-1.5">
              {destOptions.filter((j) => j.pilot || form.destinations.includes(j.code)).map((j) => {
                const on = form.destinations.includes(j.code);
                return (
                  <button
                    key={j.code} type="button" onClick={() => toggleDest(j.code)}
                    className={`rounded-full border px-2.5 py-0.5 text-sm ${on ? "border-brand-600 bg-brand-600 text-white" : "border-slate-300 bg-white text-slate-700"}`}
                  >
                    {j.code}
                  </button>
                );
              })}
              <select className="field w-auto py-0.5 text-xs" value="" onChange={(e) => e.target.value && toggleDest(e.target.value)}>
                <option value="">Other…</option>
                {destOptions.filter((j) => !j.pilot && !form.destinations.includes(j.code)).map((j) => (
                  <option key={j.code} value={j.code}>{j.name}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <NumberField label="Horizon (years)" value={inp.horizon_years}
              onChange={(v) => setInp({ horizon_years: Math.min(20, Math.max(1, v ?? 5)) })} />
            <NumberField label="Staff relocating" value={inp.employees_relocating}
              onChange={(v) => setInp({ employees_relocating: Math.round(v ?? 0) })} />
          </div>
          <NumberField label="Annual taxable profit (€)" value={inp.annual_taxable_profit_eur}
            onChange={(v) => setInp({ annual_taxable_profit_eur: v })} hint="Drives the yearly tax difference." />
          {form.origin && (
            <>
              <NumberField label="Unrealised gains leaving the origin (€)" value={inp.unrealised_gains_leaving_eur}
                onChange={(v) => setInp({ unrealised_gains_leaving_eur: v })}
                hint="Market value minus tax value of assets that move. Basis for exit tax (ATAD Art. 5)." />
              <NumberField label="Aid that would have to be repaid (€)" value={inp.aid_subject_to_repayment_eur}
                onChange={(v) => setInp({ aid_subject_to_repayment_eur: v })}
                hint="Grants received in the origin whose conditions a move would breach." />
            </>
          )}
        </Card>

        {form.destinations.length > 0 && (
          <Card className="grid gap-4">
            <h2 className="text-base font-semibold">Per destination</h2>
            {form.destinations.map((c) => (
              <div key={c} className="grid gap-2 border-t border-slate-100 pt-3 first:border-0 first:pt-0">
                <p className="text-sm font-semibold">{name(c)}</p>
                <NumberField label="Expected incentive / grant (€, total)" value={inp.expected_incentives_eur[c]}
                  onChange={(v) => setInp({ expected_incentives_eur: setMap(inp.expected_incentives_eur, c, v) })} />
                <div>
                  <label className="label">Industry regulation: {inp.regulation_score[c] ?? 5} / 10</label>
                  <input
                    type="range" min={0} max={10} step={1} className="w-full accent-brand-600"
                    value={inp.regulation_score[c] ?? 5}
                    onChange={(e) => setInp({ regulation_score: setMap(inp.regulation_score, c, Number(e.target.value)) })}
                  />
                  <p className="text-[11px] text-slate-500">10 = easiest for your industry. 5 = like the origin.</p>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <NumberField label="Legal quote min (€)" value={inp.legal_cost_quotes[c]?.min}
                    onChange={(v) => setInp({ legal_cost_quotes: setMap(inp.legal_cost_quotes, c,
                      v == null ? null : { min: v, max: Math.max(v, inp.legal_cost_quotes[c]?.max ?? v) }) })} />
                  <NumberField label="Legal quote max (€)" value={inp.legal_cost_quotes[c]?.max}
                    onChange={(v) => setInp({ legal_cost_quotes: setMap(inp.legal_cost_quotes, c,
                      v == null ? null : { min: Math.min(v, inp.legal_cost_quotes[c]?.min ?? v), max: v }) })} />
                </div>
              </div>
            ))}
          </Card>
        )}

        <button type="submit" className="btn-primary w-full" disabled={!form.destinations.length || loading}>
          {loading ? <><Spinner /> Calculating…</> : "Calculate costs and benefits"}
        </button>
        {error && <Card className="border-rose-200 bg-rose-50 text-sm text-rose-800">{error}</Card>}
      </form>

      <div className="grid content-start gap-5">
        {!result && (
          <Empty title="No calculation yet">
            Pick the origin and destinations, add what you know, and calculate. Missing figures are reported as gaps, never
            guessed.
          </Empty>
        )}
        {result && (
          <Card className="overflow-x-auto p-0">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3 py-3">Scenario</th>
                  <th className="px-3 py-3">One-off cost</th>
                  <th className="px-3 py-3">Each year</th>
                  <th className="px-3 py-3">Net over {result.horizon_years} y</th>
                  <th className="px-3 py-3">Payback</th>
                  <th className="px-3 py-3">Score</th>
                </tr>
              </thead>
              <tbody>
                {result.scenarios.map((s) => (
                  <tr
                    key={s.country}
                    onClick={() => setSelected(s.country)}
                    className={`cursor-pointer border-t border-slate-100 ${selected === s.country ? "bg-brand-50" : "hover:bg-slate-50"}`}
                  >
                    <td className="px-3 py-3 font-medium">
                      {s.is_stay ? `Stay (${s.country})` : `→ ${name(s.country)}`}
                      {s.data_gaps.length > 0 && <span className="ml-1.5"><Badge tone="amber">{s.data_gaps.length} gaps</Badge></span>}
                    </td>
                    <td className="px-3 py-3 tabular-nums text-rose-700">{fmtRange(s.one_off_cost)}</td>
                    <td className={`px-4 py-3 tabular-nums ${signTone(mid(s.annual_net))}`}>{fmtRange(s.annual_net)}</td>
                    <td className={`px-4 py-3 font-semibold tabular-nums ${signTone(mid(s.horizon_net))}`}>{fmtRange(s.horizon_net)}</td>
                    <td className="px-3 py-3 tabular-nums">
                      {s.is_stay ? "–" : s.payback_years == null ? "never" : `${s.payback_years} y`}
                    </td>
                    <td className="px-3 py-3 tabular-nums">{s.weighted_score.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">{result.note}</p>
          </Card>
        )}
        {sel && <ScenarioDetail s={sel} name={name} resp={resp} horizon={result!.horizon_years} />}

        {shownWeights && (
          <Card>
            <p className="label">Fixed reference weights</p>
            <div className="grid gap-4 sm:grid-cols-2">
              {PILLARS.map((p) => (
                <div key={p.id}>
                  <p className="mb-1 text-sm font-semibold">
                    {p.label}{" "}
                    <span className="font-normal text-slate-500">
                      ({p.topics.reduce((a, t) => a + (shownWeights[t.id] ?? 0), 0)}%)
                    </span>
                  </p>
                  <ul className="text-sm text-slate-700">
                    {p.topics.map((t) => (
                      <li key={t.id} className="flex justify-between border-b border-slate-100 py-1">
                        <span>{t.label}</span><span className="tabular-nums">{shownWeights[t.id]}%</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
            <p className="mt-3 text-xs text-slate-500">
              The score is a reference only. Decide on the euro figures, after a professional has checked them.
            </p>
          </Card>
        )}
      </div>
    </div>
  );
}
