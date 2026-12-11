"""Bar chart (SVG, no dependencies) of invalid references per answer, RAG off vs on, per prompt variant.

    uv run python -m eval.harness.chart eval/runs/<run>   -> <run>/invalid_refs.svg
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

OFF, ON, INK, MUTED, GRID = "#b45309", "#2563eb", "#1f2937", "#6b7280", "#e5e7eb"


def render(summary: dict, title: str) -> str:
    variants = [v for v in ("baseline", "structured", "optimized")
                if f"{v}|rag=off" in summary["conditions"] or f"{v}|rag=on" in summary["conditions"]]
    vals = {(v, rag): (summary["conditions"].get(f"{v}|rag={rag}") or {}).get("invalid_refs", 0) /
            max(1, (summary["conditions"].get(f"{v}|rag={rag}") or {}).get("runs", 0)
                - (summary["conditions"].get(f"{v}|rag={rag}") or {}).get("failures", 0))
            for v in variants for rag in ("off", "on")}
    top = max([1.0, *vals.values()])
    step = 1 if top <= 6 else 2 if top <= 12 else 5
    top = (int(top / step) + 1) * step
    W, H, L, R, T, B = 640, 360, 56, 20, 56, 64
    pw, ph = W - L - R, H - T - B
    y = lambda x: T + ph - ph * x / top  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           f'<text x="{L}" y="24" font-size="16" font-weight="bold" fill="{INK}">{title}</text>',
           f'<text x="{L}" y="42" font-size="12" fill="{MUTED}">Invalid references per answer (fake case numbers, '
           f'non-existent or misnamed EU acts, dead links). Lower is better.</text>']
    t = 0
    while t <= top:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="{GRID}"/>'
                   f'<text x="{L - 8}" y="{y(t) + 4:.1f}" font-size="11" text-anchor="end" fill="{MUTED}">{t}</text>')
        t += step
    gw = pw / len(variants)
    bw = min(56, gw / 3)
    for i, v in enumerate(variants):
        cx = L + gw * (i + 0.5)
        for j, (rag, col) in enumerate((("off", OFF), ("on", ON))):
            x = cx + (j - 1) * bw - 2 + j * 4
            val = vals[(v, rag)]
            out.append(f'<rect x="{x:.1f}" y="{y(val):.1f}" width="{bw:.1f}" height="{y(0) - y(val):.1f}" fill="{col}" rx="2"/>'
                       f'<text x="{x + bw / 2:.1f}" y="{y(val) - 6:.1f}" font-size="12" text-anchor="middle" '
                       f'fill="{INK}">{val:.2f}</text>')
        out.append(f'<text x="{cx:.1f}" y="{H - B + 20}" font-size="13" text-anchor="middle" fill="{INK}">{v}</text>')
    lx = W - R - 190
    out += [f'<rect x="{lx}" y="{H - 26}" width="12" height="12" fill="{OFF}"/>',
            f'<text x="{lx + 18}" y="{H - 16}" font-size="12" fill="{INK}">RAG off</text>',
            f'<rect x="{lx + 90}" y="{H - 26}" width="12" height="12" fill="{ON}"/>',
            f'<text x="{lx + 108}" y="{H - 16}" font-size="12" fill="{INK}">RAG on</text>', "</svg>"]
    return "\n".join(out)


def main() -> None:
    run = Path(sys.argv[1])
    summary = json.loads((run / "autocheck_summary.json").read_text())
    title = sys.argv[2] if len(sys.argv) > 2 else f"qwen3:8b, {run.name}"
    (run / "invalid_refs.svg").write_text(render(summary, title))
    print(run / "invalid_refs.svg")


if __name__ == "__main__":
    main()
