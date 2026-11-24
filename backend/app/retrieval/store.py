"""On-disk index snapshots: data/index/<snapshot_id>/{chunks.jsonl, embeddings.npy, manifest.json}.

A snapshot is immutable. data/index/CURRENT names the snapshot the app and harness use.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


def normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.clip(norms, 1e-12, None)


def write_snapshot(index_dir: Path, chunks: list[dict], embeddings: np.ndarray, *, embed_model: str,
                   sources: list[dict], set_current: bool = True) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c["content_hash"].encode())
    h.update(embed_model.encode())
    snapshot_id = datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + h.hexdigest()[:10]
    out = index_dir / snapshot_id
    out.mkdir(parents=True, exist_ok=True)
    with (out / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False, default=str) + "\n")
    np.save(out / "embeddings.npy", normalize(embeddings))
    manifest = {
        "snapshot_id": snapshot_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "embed_model": embed_model,
        "n_chunks": len(chunks),
        "sources": sources,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False, default=str))
    if set_current:
        (index_dir / "CURRENT").write_text(snapshot_id)
    return snapshot_id


def read_snapshot(index_dir: Path, snapshot_id: str | None = None) -> tuple[str, list[dict], np.ndarray, dict]:
    if snapshot_id is None:
        cur = index_dir / "CURRENT"
        if not cur.exists():
            raise FileNotFoundError(f"No index built yet ({cur} missing). Run: uv run python -m ingest.build_index")
        snapshot_id = cur.read_text().strip()
    d = index_dir / snapshot_id
    chunks = [json.loads(line) for line in (d / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if line]
    emb = np.load(d / "embeddings.npy")
    manifest = json.loads((d / "manifest.json").read_text())
    return snapshot_id, chunks, emb, manifest
