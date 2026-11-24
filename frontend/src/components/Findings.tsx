import { useMemo, useState } from "react";
import { PILLARS, TOPIC_LABEL, pillarOf, type AnalyzeResponse, type Finding, type Jurisdiction } from "../types";
import { Badge, Card, Empty, ExtLink, SourceBadge } from "./ui";

const EFFECT = { cost: ["red", "Cost"], benefit: ["green", "Benefit"], neutral: ["slate", "Neutral"] } as const;
const RECUR = { one_off: "One-off", annual: "Every year", conditional: "Conditional" } as const;

function FindingCard({ f }: { f: Finding }) {
  const [open, setOpen] = useState(false);
  return (
    <Card className="p-4">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <Badge tone={f.status === "supported" ? "green" : "amber"}>{f.status === "supported" ? "Supported" : "Unverified"}</Badge>
        <SourceBadge type={f.source_type} />
        <Badge>{TOPIC_LABEL[f.topic]}</Badge>
        {f.effective_date && <Badge>Effective {f.effective_date}</Badge>}
        {f.evidence_id && <Badge tone="slate">{f.evidence_id}</Badge>}
        {f.cost_effect && <Badge tone={EFFECT[f.cost_effect][0]}>{EFFECT[f.cost_effect][1]}</Badge>}
        {f.recurrence && <Badge>{RECUR[f.recurrence]}</Badge>}
      </div>
      <p className="font-medium leading-snug text-slate-900">{f.claim}</p>
      {(f.amount_text || f.amount_eur_min != null) && (
        <p className="mt-2 inline-block rounded-md bg-orange-50 px-2 py-1 text-sm text-orange-900">
          <span className="font-semibold">Amount in source:</span> {f.amount_text}
          {f.amount_eur_min != null && (
            <span className="text-orange-700">
              {" "}(≈ €{f.amount_eur_min.toLocaleString("en-IE")}
              {f.amount_eur_max != null && f.amount_eur_max !== f.amount_eur_min ? ` – €${f.amount_eur_max.toLocaleString("en-IE")}` : ""})
            </span>
          )}
        </p>
      )}
      {(f.source_title || f.source_url) && (
        <p className="mt-2 text-xs text-slate-600">
          {f.source_title} <ExtLink href={f.source_url}>{f.source_title ? "↗" : undefined}</ExtLink>
        </p>
      )}
      {f.applicability_conditions.length > 0 && (
        <div className="mt-3">
          <p className="label">Applies only if</p>
          <ul className="list-disc pl-5 text-sm text-slate-700">{f.applicability_conditions.map((c, i) => <li key={i}>{c}</li>)}</ul>
        </div>
      )}
      {f.missing_information.length > 0 && (
        <div className="mt-3 rounded-md bg-amber-50 p-3">
          <p className="label text-amber-800">Missing information</p>
          <ul className="list-disc pl-5 text-sm text-amber-900">{f.missing_information.map((c, i) => <li key={i}>{c}</li>)}</ul>
        </div>
      )}
      {f.related_case_law.map((c, i) => (
        <div key={i} className="mt-3 rounded-md border border-violet-200 bg-violet-50/60 p-3 text-sm">
          <p className="font-semibold text-violet-900">
            {c.court} · {c.case_id}
            {c.decision_date && <span className="font-normal text-violet-700"> · {c.decision_date}</span>}
          </p>
          <p className="mt-1"><span className="font-semibold">Holding:</span> {c.relevant_holding}</p>
          {c.practical_implication && <p className="mt-1"><span className="font-semibold">Practical effect:</span> {c.practical_implication}</p>}
          {c.applicability_limitations && <p className="mt-1"><span className="font-semibold">Limits:</span> {c.applicability_limitations}</p>}
          {c.source_url && <p className="mt-1 text-xs"><ExtLink href={c.source_url}>Official text</ExtLink></p>}
        </div>
      ))}
      {(f.evidence_excerpt || f.follow_up_actions.length > 0) && (
        <button className="mt-3 text-xs font-semibold text-brand-600" onClick={() => setOpen(!open)}>
          {open ? "Hide details" : "Evidence excerpt & follow-up"}
        </button>
      )}
      {open && (
        <div className="mt-2 space-y-2 text-sm">
          {f.evidence_excerpt && <blockquote className="border-l-2 border-slate-300 pl-3 text-slate-600 italic">{f.evidence_excerpt}</blockquote>}
          {f.follow_up_actions.length > 0 && (
            <ul className="list-disc pl-5 text-slate-700">{f.follow_up_actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
          )}
        </div>
      )}
    </Card>
  );
}

export function Findings({ resp, jurisdictions }: { resp: AnalyzeResponse | null; jurisdictions: Jurisdiction[] }) {
  const [filter, setFilter] = useState<string>("ALL");
  const [showEvidence, setShowEvidence] = useState(false);
  const name = (c: string) => (c === "EU" ? "EU-wide" : jurisdictions.find((j) => j.code === c)?.name ?? c);
  const findings = resp?.output?.findings ?? [];
  const groups = useMemo(() => {
    const g = new Map<string, Finding[]>();
    for (const f of [...findings].sort((a, b) => (a.jurisdiction === "EU" ? -1 : b.jurisdiction === "EU" ? 1 : a.jurisdiction.localeCompare(b.jurisdiction)))) {
      if (!g.has(f.jurisdiction)) g.set(f.jurisdiction, []);
      g.get(f.jurisdiction)!.push(f);
    }
    return g;
  }, [findings]);

  if (!resp) return <Empty title="No research run yet">Fill in the company profile and run the research first.</Empty>;
  const m = resp.meta;
  const supported = findings.filter((f) => f.status === "supported").length;

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_300px]">
      <div className="grid content-start gap-4">
        {resp.failure && (
          <Card className="border-rose-200 bg-rose-50">
            <p className="font-semibold text-rose-800">The analysis did not complete: {resp.failure.replace(/_/g, " ")}</p>
            {resp.failure_detail && <p className="mt-1 text-sm text-rose-700">{resp.failure_detail}</p>}
          </Card>
        )}
        {!resp.output && resp.raw_text && (
          <Card>
            <p className="label">Unstructured model output</p>
            <pre className="whitespace-pre-wrap text-sm">{resp.raw_text}</pre>
          </Card>
        )}
        {findings.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {["ALL", ...groups.keys()].map((k) => (
              <button
                key={k}
                onClick={() => setFilter(k)}
                className={`rounded-full px-3 py-1 text-sm ${filter === k ? "bg-slate-900 text-white" : "bg-white text-slate-700 ring-1 ring-slate-300"}`}
              >
                {k === "ALL" ? `All (${findings.length})` : `${name(k)} (${groups.get(k)!.length})`}
              </button>
            ))}
          </div>
        )}
        {[...groups.entries()]
          .filter(([k]) => filter === "ALL" || filter === k)
          .map(([k, fs]) => (
            <section key={k} className="grid gap-3">
              <h3 className="text-sm font-bold uppercase tracking-wide text-slate-500">{name(k)}</h3>
              {PILLARS.map((pl) => {
                const inPillar = fs.filter((f) => pillarOf(f.topic) === pl.id);
                if (!inPillar.length) return null;
                return (
                  <div key={pl.id} className="grid gap-3">
                    <p className="text-xs font-semibold text-slate-400">{pl.label}</p>
                    {inPillar.map((f, i) => <FindingCard key={i} f={f} />)}
                  </div>
                );
              })}
            </section>
          ))}
        {resp.output && findings.length === 0 && <Empty title="The model returned no findings" />}
        {resp.output && resp.output.unresolved_questions.length > 0 && (
          <Card>
            <p className="label">Unresolved questions</p>
            <ul className="list-disc pl-5 text-sm">{resp.output.unresolved_questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
          </Card>
        )}
      </div>

      <aside className="grid content-start gap-4">
        <Card>
          <p className="label">Run summary</p>
          <dl className="grid grid-cols-2 gap-y-1 text-sm">
            <dt className="text-slate-500">Findings</dt><dd>{findings.length} ({supported} supported)</dd>
            <dt className="text-slate-500">Retrieval</dt><dd>{m.rag ? `on · ${resp.evidence.length} sources` : "off"}</dd>
            <dt className="text-slate-500">Model</dt><dd className="truncate" title={m.model}>{m.model}</dd>
            <dt className="text-slate-500">Prompt</dt><dd>{m.prompt_variant} {m.prompt_version}</dd>
            <dt className="text-slate-500">Latency</dt><dd>{m.latency_ms != null ? `${(m.latency_ms / 1000).toFixed(1)} s` : "–"}</dd>
            <dt className="text-slate-500">Tokens</dt><dd>{m.prompt_tokens ?? "–"} in / {m.output_tokens ?? "–"} out</dd>
            {m.index_snapshot && (<><dt className="text-slate-500">Index</dt><dd className="truncate font-mono text-xs" title={m.index_snapshot}>{m.index_snapshot}</dd></>)}
          </dl>
          {m.warnings.length > 0 && (
            <ul className="mt-3 space-y-1 text-xs text-amber-800">{m.warnings.map((w, i) => <li key={i}>⚠ {w}</li>)}</ul>
          )}
        </Card>
        {resp.evidence.length > 0 && (
          <Card>
            <button className="flex w-full items-center justify-between" onClick={() => setShowEvidence(!showEvidence)}>
              <span className="label mb-0">Retrieved official sources ({resp.evidence.length})</span>
              <span className="text-xs text-brand-600">{showEvidence ? "Hide" : "Show"}</span>
            </button>
            <ul className="mt-3 space-y-3 text-sm">
              {resp.evidence.map((e) => (
                <li key={e.evidence_id}>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge>{e.evidence_id}</Badge> <SourceBadge type={e.source_type} /> <Badge>{e.jurisdiction}</Badge>
                  </div>
                  <p className="mt-1 font-medium leading-snug"><ExtLink href={e.url}>{e.title}</ExtLink></p>
                  {showEvidence && <p className="mt-1 line-clamp-6 text-xs text-slate-600">{e.text}</p>}
                </li>
              ))}
            </ul>
          </Card>
        )}
      </aside>
    </div>
  );
}
