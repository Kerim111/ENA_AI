"""Download enabled sources from ingest/sources.yaml into data/raw/.

    uv run python -m ingest.fetch            # fetch missing
    uv run python -m ingest.fetch --refresh  # re-fetch everything
    uv run python -m ingest.fetch --only cjeu-c-106-16-polbud

EU documents (celex:) go through the official CELLAR API (publications.europa.eu),
because eur-lex.europa.eu answers scripted requests with a bot challenge.
Each download gets a <id>.meta.json with sha256, final URL, content type and fetch time.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

from backend.app.config import ROOT

SOURCES = ROOT / "ingest" / "sources.yaml"
RAW = ROOT / "data" / "raw"
CELLAR = "https://publications.europa.eu/resource/celex/{celex}"
LANG3 = {"en": "eng", "cs": "ces", "sk": "slk", "de": "deu", "nl": "nld", "et": "est", "ga": "gle"}
UA = "eu-relocation-assistant/0.1 (university research prototype)"
# Pages that answer HTTP 200 but say "not found" (seen on financnisprava.cz and revenue.ie)
SOFT_404 = re.compile(r"404 - page not found|page not found</|stránka nenalezena|seite nicht gefunden|"
                      r"pagina niet gevonden|lehte ei leitud|stránka sa nenašla")


def load_sources(enabled_only: bool = True) -> list[dict]:
    data = yaml.safe_load(SOURCES.read_text(encoding="utf-8"))["sources"]
    return [s for s in data if s.get("enabled")] if enabled_only else data


def raw_path(src_id: str) -> Path | None:
    meta = RAW / f"{src_id}.meta.json"
    if not meta.exists():
        return None
    return RAW / json.loads(meta.read_text())["file"]


def _ext(content_type: str) -> str:
    ct = content_type.lower()
    if "pdf" in ct:
        return ".pdf"
    if "html" in ct or "xml" in ct:
        return ".html"
    return ".txt"


def fetch_one(src: dict, client: httpx.Client) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    if src.get("local_path"):
        p = ROOT / src["local_path"]
        dest = RAW / f"{src['id']}{p.suffix}"
        shutil.copyfile(p, dest)
        body, final_url, ctype = dest.read_bytes(), src["url"], "local/" + p.suffix.lstrip(".")
    else:
        if src.get("celex"):
            url = CELLAR.format(celex=src["celex"])
            headers = {"Accept": "application/xhtml+xml, text/html;q=0.9, application/pdf;q=0.5",
                       "Accept-Language": LANG3.get(src.get("language", "en"), "eng")}
        elif src.get("fetch_url"):
            url, headers = src["fetch_url"], {}
        else:
            raise ValueError("source needs celex, fetch_url or local_path")
        r = client.get(url, headers=headers)
        r.raise_for_status()
        if not r.content:
            raise ValueError(f"empty body (HTTP {r.status_code}); site may block scripts, download by hand")
        body, final_url, ctype = r.content, str(r.url), r.headers.get("content-type", "")
        head = body[:60_000].decode("utf-8", errors="ignore").lower()
        if SOFT_404.search(head):
            raise ValueError("page says 'not found' although HTTP 200 (soft 404); fix the URL")
        dest = RAW / f"{src['id']}{_ext(ctype)}"
        dest.write_bytes(body)
    meta = {
        "id": src["id"], "file": dest.name, "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body), "content_type": ctype, "final_url": final_url,
        "official_url": src["url"], "fetched_at": now,
    }
    (RAW / f"{src['id']}.meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    ok = failed = skipped = 0
    with httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": UA}) as client:
        for src in load_sources():
            if args.only and src["id"] not in args.only:
                continue
            if raw_path(src["id"]) and not args.refresh:
                skipped += 1
                continue
            try:
                m = fetch_one(src, client)
                ok += 1
                print(f"ok    {src['id']:45s} {m['bytes']:>9,d} B  {m['content_type']}")
            except Exception as e:
                failed += 1
                print(f"FAIL  {src['id']:45s} {e}")
            time.sleep(1)  # be polite to official servers
    print(f"\nfetched {ok}, skipped {skipped} (already present), failed {failed}")


if __name__ == "__main__":
    main()
