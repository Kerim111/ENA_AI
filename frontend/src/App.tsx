import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { DossierPanel } from "./components/DossierPanel";
import { Findings } from "./components/Findings";
import { ProfileForm } from "./components/ProfileForm";
import { EMPTY_VIABILITY, Viability, type ViabilityForm } from "./components/Viability";
import { Badge, Card } from "./components/ui";
import { EMPTY_REQUEST } from "./examples";
import type { AnalyzeRequest, AnalyzeResponse, Health, Jurisdiction, ViabilityResponse } from "./types";

const TABS = ["Company profile", "Findings", "Viability & costs", "Dossier"] as const;
type Tab = (typeof TABS)[number];

export default function App() {
  const [tab, setTab] = useState<Tab>("Company profile");
  const [health, setHealth] = useState<Health | null>(null);
  const [jurisdictions, setJurisdictions] = useState<Jurisdiction[]>([]);
  const [vForm, setVForm] = useState<ViabilityForm>(EMPTY_VIABILITY);
  const [viability, setViability] = useState<ViabilityResponse | null>(null);
  const [request, setRequest] = useState<AnalyzeRequest>(EMPTY_REQUEST);
  const [rag, setRag] = useState(true);
  const [resp, setResp] = useState<AnalyzeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    Promise.all([api.health(), api.jurisdictions()])
      .then(([h, j]) => { setHealth(h); setJurisdictions(j); })
      .catch(() => setError("Cannot reach the API. Start it with: uv run uvicorn backend.app.main:app --reload"));
  }, []);

  const run = async () => {
    setLoading(true);
    setError(null);
    setElapsed(0);
    const t0 = Date.now();
    timer.current = window.setInterval(() => setElapsed(Math.round((Date.now() - t0) / 1000)), 1000);
    try {
      const r = await api.analyze(request, rag);
      setResp(r);
      setTab("Findings");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      window.clearInterval(timer.current);
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4">
          <div>
            <h1 className="text-lg font-bold tracking-tight">EU Company Relocation Assistant</h1>
            <p className="text-xs text-slate-500">Evidence-grounded pre-feasibility research · course prototype</p>
          </div>
          {health && (
            <div className="flex flex-wrap items-center gap-1.5">
              {health.mock ? <Badge tone="amber">Mock mode: fake findings</Badge> : <Badge tone="green">{health.model}</Badge>}
              {health.index_snapshot ? <Badge>index {health.index_snapshot}</Badge> : <Badge tone="amber">no index built</Badge>}
            </div>
          )}
        </div>
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4">
          {TABS.map((t, i) => {
            const disabled = (t === "Findings" || t === "Dossier") && !resp;
            return (
              <button
                key={t}
                disabled={disabled}
                onClick={() => setTab(t)}
                className={`whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition disabled:opacity-40 ${
                  tab === t ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                <span className="mr-1.5 font-mono text-xs text-slate-400">{i + 1}</span>
                {t}
              </button>
            );
          })}
        </nav>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6">
        {error && <Card className="mb-5 border-rose-200 bg-rose-50 text-sm text-rose-800">{error}</Card>}
        {tab === "Company profile" && (
          <ProfileForm
            value={request} onChange={setRequest} jurisdictions={jurisdictions}
            rag={rag} onRagChange={setRag} onSubmit={run} loading={loading} elapsed={elapsed}
          />
        )}
        {tab === "Findings" && <Findings resp={resp} jurisdictions={jurisdictions} />}
        {tab === "Viability & costs" && jurisdictions.length > 0 && (
          <Viability
            form={vForm} onFormChange={setVForm} result={viability} onResult={setViability}
            jurisdictions={jurisdictions} resp={resp}
            profileOrigin={request.profile.current_jurisdiction} profileDestinations={request.jurisdictions}
          />
        )}
        {tab === "Dossier" && <DossierPanel resp={resp} viability={viability} />}
      </main>

      <footer className="mx-auto max-w-7xl px-4 pb-8 text-xs text-slate-500">
        Informational research aid. Not legal, tax or investment advice; does not determine eligibility, tax liability or the best
        country. Findings must be reviewed by qualified local professionals.
      </footer>
    </div>
  );
}
