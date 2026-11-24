"""Extract text from data/raw/, chunk it with source metadata, embed, and write an index snapshot.

    uv run python -m ingest.build_index --dry-run   # chunk only, no Ollama needed
    uv run python -m ingest.build_index             # chunk + embed (needs Ollama with bge-m3)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
from bs4 import BeautifulSoup

from backend.app.config import get_settings
from backend.app.llm.ollama_client import OllamaEmbedder
from backend.app.retrieval.store import write_snapshot
from ingest.fetch import RAW, load_sources, raw_path

BLOCK_TAGS = ["p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "dt", "dd"]

META_FIELDS = ("source_type", "jurisdiction", "title", "url", "publisher", "language",
               "effective_from", "effective_to", "decision_date", "court", "case_id")


def extract_text(path: Path) -> str:
    if path.suffix == ".pdf":
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    raw = path.read_bytes()
    if path.suffix == ".html":
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style", "noscript", "head", "nav", "header", "footer", "aside"]):
            # (not <form>: ASP.NET sites wrap the whole page in one)
            tag.decompose()
        for tag in soup.select('[id*="cookie" i], [class*="cookie" i], [role="navigation"]'):
            # only small banners; some sites put a "cookie" class on the page wrapper
            if not tag.decomposed and len(tag.get_text(strip=True)) < 2500:
                tag.decompose()
        # Web guidance pages: keep only the main content. Legal texts usually have no <main>.
        main = soup.find("main") or soup.find("article") or soup.find(attrs={"role": "main"})
        if main is not None and len(main.get_text(strip=True)) > 300:
            soup = main
        # Line breaks only after block elements; inline tags (links, spans) stay in the sentence.
        for tag in soup.find_all(BLOCK_TAGS):
            tag.append("\n")
        for tag in soup.find_all(["td", "th"]):
            tag.append(" ")
        text = soup.get_text("")
    else:
        text = raw.decode("utf-8", errors="replace")
    lines = (re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines())
    return "\n".join(ln for ln in lines if ln)


def chunk_text(text: str, max_chars: int = 1400, overlap: int = 200) -> list[str]:
    """Greedy line-packing into ~max_chars chunks; the tail of each chunk is repeated as overlap."""
    chunks: list[str] = []
    cur = ""
    for line in text.splitlines():
        while len(line) > max_chars:  # very long paragraph: hard split
            head, line = line[:max_chars], line[max_chars:]
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(head)
        if len(cur) + len(line) + 1 > max_chars and cur:
            chunks.append(cur)
            cur = cur[-overlap:].split("\n", 1)[-1] if overlap else ""
        cur = f"{cur}\n{line}" if cur else line
    if cur.strip():
        chunks.append(cur)
    return [c.strip() for c in chunks if len(c.strip()) > 40]


def build_chunks(sources: list[dict]) -> tuple[list[dict], list[dict]]:
    chunks, manifest_sources = [], []
    for src in sources:
        p = raw_path(src["id"])
        if p is None or not p.exists():
            print(f"skip  {src['id']}: not fetched (run python -m ingest.fetch)")
            continue
        meta = json.loads((RAW / f"{src['id']}.meta.json").read_text())
        pieces = chunk_text(extract_text(p))
        for n, text in enumerate(pieces):
            chunks.append({
                "chunk_id": f"{src['id']}#{n:04d}",
                "doc_id": src["id"],
                **{f: src.get(f) for f in META_FIELDS},
                "text": text,
                "content_hash": hashlib.sha256(text.encode()).hexdigest()[:16],
            })
        manifest_sources.append({
            "id": src["id"], "sha256": meta["sha256"], "fetched_at": meta["fetched_at"],
            "url": src["url"], "metadata_verified": bool(src.get("metadata_verified")), "n_chunks": len(pieces),
        })
        print(f"chunk {src['id']:45s} {len(pieces):>5d} chunks")
    return chunks, manifest_sources


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="chunk only; do not embed or write a snapshot")
    ap.add_argument("--batch", type=int, default=32)
    args = ap.parse_args()
    s = get_settings()
    chunks, manifest_sources = build_chunks(load_sources())
    print(f"\n{len(chunks)} chunks from {len(manifest_sources)} sources")
    if args.dry_run or not chunks:
        return
    emb = OllamaEmbedder(s)
    vecs: list[list[float]] = []
    for i in range(0, len(chunks), args.batch):
        batch = chunks[i:i + args.batch]
        vecs += emb.embed([f"{c['title']}\n{c['text']}" for c in batch])
        print(f"\rembedded {len(vecs)}/{len(chunks)}", end="", flush=True)
    sid = write_snapshot(s.index_dir, chunks, np.asarray(vecs), embed_model=s.embed_model, sources=manifest_sources)
    print(f"\nsnapshot {sid} written to {s.index_dir / sid} and set as CURRENT")


if __name__ == "__main__":
    main()
