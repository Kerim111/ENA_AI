"""Versioned prompt templates. Files are named <variant>.<version>.txt.

To change a prompt: copy it to a new version file, update ACTIVE_VERSIONS, and log the
change in eval/prompt_changelog.md. Never edit a version that has been used in a logged run.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

PROMPT_DIR = Path(__file__).parent / "prompts"

ACTIVE_VERSIONS = {"baseline": "v1", "structured": "v3", "optimized": "v4"}
# Variants that request JSON output matching schemas.ModelOutput.
JSON_VARIANTS = {"structured", "optimized"}
VARIANTS = tuple(ACTIVE_VERSIONS)


@dataclass(frozen=True)
class PromptTemplate:
    variant: str
    version: str
    text: str

    @property
    def template_hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()[:16]

    @property
    def wants_json(self) -> bool:
        return self.variant in JSON_VARIANTS

    def render(self, *, profile: str, jurisdictions: str, date: str, question: str, evidence: str) -> str:
        # str.replace, not str.format: profiles and evidence may contain braces.
        return (
            self.text.replace("{PROFILE}", profile)
            .replace("{JURISDICTIONS}", jurisdictions)
            .replace("{DATE}", date)
            .replace("{QUESTION}", question)
            .replace("{EVIDENCE_OR_EMPTY}", evidence)
        )


def load_prompt(variant: str, version: str | None = None) -> PromptTemplate:
    if variant not in ACTIVE_VERSIONS:
        raise ValueError(f"unknown prompt variant {variant!r}; choose from {VARIANTS}")
    version = version or ACTIVE_VERSIONS[variant]
    path = PROMPT_DIR / f"{variant}.{version}.txt"
    return PromptTemplate(variant=variant, version=version, text=path.read_text(encoding="utf-8"))
