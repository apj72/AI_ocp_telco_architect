from __future__ import annotations

import os
import secrets
import shutil
from dataclasses import dataclass


SUPPORTED_PROVIDERS = ("codex", "claude", "openai")
CLAUDE_HOOK_TOKEN = secrets.token_urlsafe(32)


@dataclass(frozen=True)
class ArchitectConfig:
    provider: str
    model: str
    openai_model: str
    claude_model: str
    claude_command: str
    max_output_tokens: int
    codex_model: str = ""

    @classmethod
    def from_env(cls, provider: str | None = None,
                 model: str | None = None) -> "ArchitectConfig":
        selected = (provider or os.environ.get("AI_PROVIDER", "codex")).strip().lower()
        if selected not in SUPPORTED_PROVIDERS:
            raise ValueError(
                f"Unsupported AI provider '{selected}'. Choose: {', '.join(SUPPORTED_PROVIDERS)}"
            )
        openai_model = os.environ.get("OPENAI_MODEL", "gpt-5.5")
        claude_model = os.environ.get("CLAUDE_MODEL", "")
        codex_model = os.environ.get("CODEX_MODEL", "")
        selected_model = model or {"openai": openai_model, "claude": claude_model,
                                   "codex": codex_model}[selected]
        return cls(
            provider=selected,
            model=selected_model,
            openai_model=openai_model,
            claude_model=claude_model,
            claude_command=os.environ.get("CLAUDE_COMMAND", "claude"),
            max_output_tokens=int(os.environ.get("OPENAI_MAX_OUTPUT_TOKENS", "1800")),
            codex_model=codex_model,
        )

    def availability(self) -> tuple[bool, str]:
        if self.provider == "openai":
            if os.environ.get("OPENAI_API_KEY"):
                return True, "OPENAI_API_KEY configured"
            return False, "OPENAI_API_KEY is not configured"
        command = (os.environ.get("CODEX_COMMAND", "codex") if self.provider == "codex"
                   else self.claude_command)
        if shutil.which(command):
            return True, f"{command} found in PATH (CLI login required)"
        return False, f"{command} not found in PATH"


def provider_catalog() -> list[dict]:
    """Return safe provider capabilities; never expose credentials."""
    rows = []
    for provider in SUPPORTED_PROVIDERS:
        config = ArchitectConfig.from_env(provider=provider)
        available, reason = config.availability()
        rows.append({
            "id": provider,
            "label": {"codex": "Codex", "claude": "Claude Code",
                      "openai": "OpenAI API (legacy)"}[provider],
            "available": available,
            "reason": reason,
            "default_model": config.model,
            "configured_model": config.model,
        })
    return rows
