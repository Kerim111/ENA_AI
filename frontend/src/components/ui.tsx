import type { ReactNode } from "react";
import type { SourceType } from "../types";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>{children}</div>;
}

const TONES = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  red: "bg-rose-50 text-rose-700 ring-rose-200",
  blue: "bg-sky-50 text-sky-700 ring-sky-200",
  purple: "bg-violet-50 text-violet-700 ring-violet-200",
  teal: "bg-teal-50 text-teal-700 ring-teal-200",
  orange: "bg-orange-50 text-orange-700 ring-orange-200",
  slate: "bg-slate-100 text-slate-600 ring-slate-200",
} as const;

export type Tone = keyof typeof TONES;

export function Badge({ tone = "slate", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${TONES[tone]}`}>
      {children}
    </span>
  );
}

const SOURCE_TONE: Record<SourceType, [Tone, string]> = {
  legislation: ["blue", "Legislation"],
  judgment: ["purple", "Court decision"],
  guidance: ["teal", "Admin guidance"],
  incentive_program: ["orange", "Incentive programme"],
};

export function SourceBadge({ type }: { type?: SourceType | null }) {
  if (!type) return <Badge>Source type not stated</Badge>;
  const [tone, label] = SOURCE_TONE[type];
  return <Badge tone={tone}>{label}</Badge>;
}

export function Spinner() {
  return <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <Card className="py-12 text-center">
      <p className="font-semibold text-slate-700">{title}</p>
      {children && <div className="mt-2 text-sm text-slate-500">{children}</div>}
    </Card>
  );
}

export function ExtLink({ href, children }: { href?: string | null; children?: ReactNode }) {
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noreferrer noopener" className="break-all text-brand-600 underline-offset-2 hover:underline">
      {children ?? href}
    </a>
  );
}
