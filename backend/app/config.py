"""Runtime settings. Everything that affects model output is recorded in RunMeta.options."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://localhost:11434"))
    model: str = field(default_factory=lambda: _env("RELOC_MODEL", "qwen3:8b"))
    embed_model: str = field(default_factory=lambda: _env("RELOC_EMBED_MODEL", "bge-m3"))
    # Ollama's default context is small and silently truncates the prompt. Always set it.
    num_ctx: int = field(default_factory=lambda: int(_env("RELOC_NUM_CTX", "16384")))
    num_predict: int = field(default_factory=lambda: int(_env("RELOC_NUM_PREDICT", "8192")))
    temperature: float = field(default_factory=lambda: float(_env("RELOC_TEMPERATURE", "0.3")))
    top_p: float = field(default_factory=lambda: float(_env("RELOC_TOP_P", "0.8")))
    seed: int = field(default_factory=lambda: int(_env("RELOC_SEED", "42")))
    top_k_evidence: int = field(default_factory=lambda: int(_env("RELOC_TOP_K", "14")))
    max_evidence_chars: int = field(default_factory=lambda: int(_env("RELOC_MAX_EVIDENCE_CHARS", "1800")))
    index_dir: Path = field(default_factory=lambda: Path(_env("RELOC_INDEX_DIR", str(ROOT / "data" / "index"))))
    gold_dir: Path = field(default_factory=lambda: Path(_env("RELOC_GOLD_DIR", str(Path.home() / "study-private" / "gold"))))
    heldout_dir: Path = field(default_factory=lambda: Path(_env("RELOC_HELDOUT_DIR", str(Path.home() / "study-private" / "heldout"))))
    mock: bool = field(default_factory=lambda: _env("RELOC_MOCK", "0") == "1")
    timeout_s: float = field(default_factory=lambda: float(_env("RELOC_TIMEOUT_S", "900")))

    # Company profiles are sent to the LLM. Refuse non-local model hosts unless explicitly allowed.
    allow_remote_llm: bool = field(default_factory=lambda: _env("RELOC_ALLOW_REMOTE_LLM", "0") == "1")

    def check_local_llm(self) -> None:
        from urllib.parse import urlparse
        host = urlparse(self.ollama_url).hostname
        if host not in LOCAL_HOSTS and not self.allow_remote_llm:
            raise RuntimeError(f"OLLAMA_URL host {host!r} is not local; profiles would leave this machine. "
                               "Set RELOC_ALLOW_REMOTE_LLM=1 only with a documented processing agreement.")

    def model_options(self, seed: int | None = None) -> dict:
        return {
            "num_ctx": self.num_ctx,
            "num_predict": self.num_predict,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "seed": self.seed if seed is None else seed,
        }


def get_settings() -> Settings:
    return Settings()
