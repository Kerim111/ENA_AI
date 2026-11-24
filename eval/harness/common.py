from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from pathlib import Path

import yaml

from backend.app.config import ROOT
from backend.app.schemas import EvalCase, GoldKey


def load_cases(directory: Path) -> list[EvalCase]:
    files = sorted(list(directory.glob("*.yaml")) + list(directory.glob("*.yml")))
    return [EvalCase.model_validate(yaml.safe_load(f.read_text(encoding="utf-8"))) for f in files]


def load_gold(gold_dir: Path, case_id: str) -> GoldKey:
    for ext in ("yaml", "yml"):
        p = gold_dir / f"{case_id}.{ext}"
        if p.exists():
            return GoldKey.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
    raise FileNotFoundError(f"no gold key for {case_id} in {gold_dir}")


def sha(obj) -> str:
    data = obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(data.encode()).hexdigest()[:16]


def git_info() -> dict:
    def run(*cmd):
        try:
            return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None
    return {"commit": run("git", "rev-parse", "HEAD"), "dirty": bool(run("git", "status", "--porcelain"))}


def hardware_info() -> dict:
    info = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version()}
    try:
        info["cpu"] = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True,
                                     text=True).stdout.strip() or None
        mem = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip()
        info["memory_gb"] = round(int(mem) / 2**30) if mem else None
    except FileNotFoundError:
        pass
    return info


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
