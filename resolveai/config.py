"""Central configuration. Every threshold that drives auto-resolve vs. escalate lives here."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("RESOLVEAI_DATA_DIR", ROOT / "data"))


def _now() -> datetime:
    # A fixed "today" keeps the seeded data and the eval deterministic.
    raw = os.environ.get("RESOLVEAI_TODAY", "2026-12-16")
    return datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)


@dataclass
class Settings:
    db_path: Path = field(default_factory=lambda: DATA_DIR / "resolveai.db")
    checkpoint_path: Path = field(default_factory=lambda: DATA_DIR / "checkpoints.db")
    log_path: Path = field(default_factory=lambda: DATA_DIR / "events.jsonl")

    # Public demo: a private sandbox per visitor and one-click sign-in (see demo.py)
    demo: bool = field(default_factory=lambda: os.environ.get("RESOLVEAI_DEMO", "") in ("1", "true"))

    # LLM
    llm_backend: str = field(default_factory=lambda: os.environ.get("RESOLVEAI_LLM", "auto"))  # auto|claude|ollama|mock
    ollama_host: str = field(default_factory=lambda: os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: os.environ.get("RESOLVEAI_OLLAMA_MODEL", "qwen2.5:1.5b"))
    ollama_timeout: float = field(default_factory=lambda: float(os.environ.get("RESOLVEAI_OLLAMA_TIMEOUT", "180")))
    model: str = field(default_factory=lambda: os.environ.get("RESOLVEAI_MODEL", "claude-opus-5-5"))
    effort: str = field(default_factory=lambda: os.environ.get("RESOLVEAI_EFFORT", "medium"))
    price_in_per_mtok: float = 4.00   # Claude Opus 5.5
    price_out_per_mtok: float = 20.00

    # Auto-resolution vs. human escalation rules
    auto_refund_limit: float = 250.00        # refunds above this always go to a human
    fraud_escalate_score: float = 0.60       # fraud score at/above this escalates
    max_refunds_90d: int = 3                 # this many prior refunds in 90 days escalates
    min_confidence: float = 0.70             # model confidence below this escalates

    # Loop / retry guards
    max_agent_steps: int = 8                 # LLM turns in the evidence-gathering loop
    max_tool_calls: int = 12                 # total tool calls per case
    max_tool_retries: int = 2                # retries per tool call on transient failure
    max_duplicate_calls: int = 1             # identical (tool, args) repeats tolerated before loop is declared

    # Fault injection (for testing retry logic); 0 in normal operation
    fault_rate: float = field(default_factory=lambda: float(os.environ.get("RESOLVEAI_FAULT_RATE", "0")))
    fault_seed: int = 7

    @property
    def now(self) -> datetime:
        return _now()


settings = Settings()
