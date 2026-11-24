import type {
  AnalyzeRequest, AnalyzeResponse, Health, Indicator, Jurisdiction, ViabilityRequest, ViabilityResponse,
} from "./types";

async function call<T>(path: string, init?: RequestInit, as: "json" | "text" = "json"): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`;
    try {
      const body = await r.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return (as === "json" ? r.json() : r.text()) as Promise<T>;
}

export const api = {
  health: () => call<Health>("/api/health"),
  jurisdictions: () => call<Jurisdiction[]>("/api/jurisdictions"),
  indicators: () => call<Indicator[]>("/api/indicators"),
  analyze: (req: AnalyzeRequest, rag: boolean) =>
    call<AnalyzeResponse>(`/api/analyze?rag=${rag}`, { method: "POST", body: JSON.stringify(req) }),
  viabilityWeights: () =>
    call<{ weights: Record<string, number>; pillars: Record<string, string[]> }>("/api/viability/weights"),
  viability: (req: ViabilityRequest) =>
    call<ViabilityResponse>("/api/viability", { method: "POST", body: JSON.stringify(req) }),
  dossier: (analysis: AnalyzeResponse, viability: ViabilityResponse | null, format: "md" | "html") =>
    call<string>(`/api/dossier?format=${format}`, { method: "POST", body: JSON.stringify({ analysis, viability }) }, "text"),
};
