import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { AnalyzeResponse, ViabilityResponse } from "../types";
import { Card, Empty } from "./ui";

function download(filename: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function DossierPanel({ resp, viability }: { resp: AnalyzeResponse | null; viability: ViabilityResponse | null }) {
  const [html, setHtml] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const frame = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    if (!resp) return;
    api.dossier(resp, viability, "html").then(setHtml).catch((e) => setError(String(e.message ?? e)));
  }, [resp, viability]);

  if (!resp) return <Empty title="No dossier yet">Run the research first; the dossier is built from its findings.</Empty>;
  const slug = resp.request.profile.name.replace(/[^\w]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "company";

  return (
    <div className="grid gap-4">
      <Card className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">Legal Review Dossier</h2>
          <p className="text-sm text-slate-500">A pre-review brief for local counsel and tax advisers. Not legal or tax advice.</p>
          <p className="mt-1 text-xs text-slate-500">
            {viability ? "Includes the viability and cost estimate (section 7)." : "Run the Viability & costs tab to add the cost estimate."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className="btn-ghost" onClick={async () => download(`dossier-${slug}.md`, await api.dossier(resp, viability, "md"), "text/markdown")}>
            Download Markdown
          </button>
          <button className="btn-ghost" onClick={() => download(`dossier-${slug}.html`, html, "text/html")} disabled={!html}>
            Download HTML
          </button>
          <button className="btn-primary" onClick={() => frame.current?.contentWindow?.print()} disabled={!html}>
            Print / save as PDF
          </button>
        </div>
      </Card>
      {error && <Card className="border-rose-200 bg-rose-50 text-sm text-rose-800">{error}</Card>}
      <Card className="p-0">
        <iframe ref={frame} title="Dossier preview" srcDoc={html} className="h-[75vh] w-full rounded-xl" />
      </Card>
    </div>
  );
}
