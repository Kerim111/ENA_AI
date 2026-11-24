"""Thin Ollama client for chat + embeddings, plus a fake client for tests and mock mode."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from backend.app.config import Settings, get_settings


class LLMError(Exception):
    def __init__(self, kind: str, detail: str):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind  # matches schemas.FailureType
        self.detail = detail


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    done_reason: str | None
    model_digest: str | None = None
    warnings: list[str] = field(default_factory=list)


class LLM(Protocol):
    model: str

    def chat(self, prompt: str, *, json_schema: dict | None, options: dict) -> LLMResult: ...

    def digest(self) -> str | None: ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.s.check_local_llm()
        self.model = self.s.model
        self._http = httpx.Client(base_url=self.s.ollama_url, timeout=self.s.timeout_s)
        self._digest: str | None = None

    # -- model identity, logged with every run
    def digest(self) -> str | None:
        if self._digest is None:
            try:
                tags = self._http.get("/api/tags").json().get("models", [])
                for m in tags:
                    if m.get("name") == self.model or m.get("model") == self.model:
                        self._digest = m.get("digest")
            except httpx.HTTPError:
                return None
        return self._digest

    def chat(self, prompt: str, *, json_schema: dict | None, options: dict) -> LLMResult:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,  # Qwen3 thinking mode off: reproducible, comparable token budgets
            "options": options,
        }
        if json_schema is not None:
            body["format"] = json_schema
        t0 = time.perf_counter()
        try:
            r = self._http.post("/api/chat", json=body)
        except httpx.TimeoutException as e:
            raise LLMError("timeout", str(e)) from e
        except httpx.HTTPError as e:
            raise LLMError("model_unavailable", str(e)) from e
        if r.status_code != 200:
            raise LLMError("model_unavailable", f"HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        latency = int((time.perf_counter() - t0) * 1000)
        prompt_tokens = data.get("prompt_eval_count")
        warnings = []
        num_ctx = options.get("num_ctx")
        if prompt_tokens and num_ctx and prompt_tokens >= num_ctx - 64:
            warnings.append(f"context_possibly_truncated: prompt_tokens={prompt_tokens} num_ctx={num_ctx}")
        return LLMResult(
            text=data.get("message", {}).get("content", ""),
            prompt_tokens=prompt_tokens,
            output_tokens=data.get("eval_count"),
            latency_ms=latency,
            done_reason=data.get("done_reason"),
            model_digest=self.digest(),
            warnings=warnings,
        )


class OllamaEmbedder:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.s.check_local_llm()
        self.model = self.s.embed_model
        self._http = httpx.Client(base_url=self.s.ollama_url, timeout=self.s.timeout_s)

    def embed(self, texts: list[str]) -> list[list[float]]:
        r = self._http.post("/api/embed", json={"model": self.model, "input": texts})
        if r.status_code != 200:
            raise LLMError("model_unavailable", f"embed HTTP {r.status_code}: {r.text[:300]}")
        return r.json()["embeddings"]


class FakeLLM:
    """Deterministic stand-in for tests and RELOC_MOCK=1. Never used for evaluation."""

    model = "fake-llm"

    def __init__(self, payload: dict | None = None, text: str | None = None):
        self.payload = payload
        self.text = text
        self.last_prompt: str | None = None

    def digest(self) -> str | None:
        return "fake"

    def chat(self, prompt: str, *, json_schema: dict | None, options: dict) -> LLMResult:
        self.last_prompt = prompt
        if json_schema is None:
            text = self.text or "MOCK free-text brief. Nothing here is verified."
        else:
            text = json.dumps(self.payload or MOCK_OUTPUT)
        return LLMResult(text=text, prompt_tokens=len(prompt) // 4, output_tokens=len(text) // 4,
                         latency_ms=1, done_reason="stop", model_digest="fake")


MOCK_OUTPUT = {
    "findings": [
        {
            "jurisdiction": "EU",
            "topic": "legal_transfer_costs",
            "cost_effect": "cost",
            "recurrence": "one_off",
            "claim": "MOCK: Member states must allow online formation of private limited companies.",
            "source_type": "legislation",
            "source_title": "Directive (EU) 2019/1151 (digital tools and processes in company law)",
            "source_url": "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32019L1151",
            "evidence_id": "E1",
            "effective_date": "2019-07-31",
            "evidence_excerpt": "MOCK excerpt",
            "applicability_conditions": ["National transposition must be checked"],
            "status": "unverified",
            "related_case_law": [
                {
                    "court": "CJEU",
                    "case_id": "C-106/16 Polbud",
                    "decision_date": "2017-10-25",
                    "relevant_holding": "MOCK: cross-border conversion is covered by freedom of establishment.",
                    "practical_implication": "MOCK",
                    "applicability_limitations": "MOCK",
                    "source_url": "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62016CJ0106",
                }
            ],
            "missing_information": ["MOCK: planned legal form"],
            "follow_up_actions": ["MOCK: confirm with local counsel"],
        }
    ],
    "dossier_checklist": ["MOCK checklist item"],
    "unresolved_questions": ["MOCK question for counsel"],
}
