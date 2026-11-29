"""generation.yaml: per-task settings, the price table and the spend caps; the cost arithmetic.

    cost(usage, prices) = input_tokens × input
                        + cache writes (5 min × cache_write_5m, 1 h × cache_write_1h)
                        + cache_read_input_tokens × cache_read
                        + output_tokens × output              (prices per million tokens)

`usage` is the API's usage object as a dict. When it has no 5 min / 1 h breakdown
(`cache_creation`), every cache write is priced at the configured TTL's rate.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..content_yaml import load

CONFIG_PATH = Path(__file__).resolve().parent / "generation.yaml"
TASKS = ("card", "spell-card", "library-guide", "guide-section", "v2-section", "playbook", "import", "check")


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskConfig(_M):
    model: str
    max_tokens: int = Field(ge=1)
    effort: Literal["low", "medium", "high", "xhigh", "max"]
    thinking: Literal["adaptive", "between_tools"] = "adaptive"
    retries: int = Field(ge=0, le=3)


class Caps(_M):
    phase_usd: float = Field(gt=0)
    command_usd: float = Field(gt=0)
    run_floor_usd: float = Field(default=1.0, ge=0)      # 3c: what a run's worst case must leave of the phase
    phase_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class Prices(_M):
    date: str
    source: str
    input: float
    output: float
    cache_write_5m: float
    cache_write_1h: float
    cache_read: float


class Config(_M):
    phase: str
    caps: Caps
    cache_ttl: Literal["5m", "1h"] = "5m"
    tasks: dict[str, TaskConfig]
    slot_effort: dict[str, Literal["low", "medium", "high", "xhigh", "max"]] = {}   # a slot's own effort
    prices: dict[str, Prices]

    def task(self, name) -> TaskConfig:
        if name not in self.tasks:
            raise KeyError(f"generation.yaml has no task {name!r} (tasks: {', '.join(self.tasks)})")
        return self.tasks[name]

    def price(self, model) -> Prices:
        if model not in self.prices:
            raise KeyError(f"generation.yaml has no prices for {model!r}: add them before calling it")
        return self.prices[model]


def load_config(path=CONFIG_PATH) -> Config:
    cfg = Config.model_validate(load(path).data)
    missing = [t for t in TASKS if t not in cfg.tasks]
    if missing:
        raise ValueError(f"{path}: tasks missing: {', '.join(missing)}")
    for t in cfg.tasks.values():
        cfg.price(t.model)
    return cfg


def _n(usage, key) -> int:
    v = usage.get(key) if isinstance(usage, dict) else getattr(usage, key, None)
    return int(v or 0)


def cost(usage: dict, p: Prices, ttl: str = "5m") -> float:
    """USD for one call's usage (see the module doc)."""
    created = _n(usage, "cache_creation_input_tokens")
    split = usage.get("cache_creation") if isinstance(usage, dict) else None
    if split:
        w5, w1 = int(split.get("ephemeral_5m_input_tokens") or 0), int(split.get("ephemeral_1h_input_tokens") or 0)
        rest = max(0, created - w5 - w1)        # anything the breakdown doesn't place: the configured TTL
        w5, w1 = (w5 + rest, w1) if ttl == "5m" else (w5, w1 + rest)
    else:
        w5, w1 = (created, 0) if ttl == "5m" else (0, created)
    usd = (_n(usage, "input_tokens") * p.input + w5 * p.cache_write_5m + w1 * p.cache_write_1h
           + _n(usage, "cache_read_input_tokens") * p.cache_read + _n(usage, "output_tokens") * p.output) / 1e6
    return round(usd, 6)


def worst_case(input_tokens: int, max_tokens: int, p: Prices, ttl: str = "5m") -> float:
    """The most one call can cost: every input token at the dearer of the input and cache-write
    prices (a cache write costs more than plain input), and all of max_tokens as output (thinking
    is output and counts against max_tokens)."""
    per_in = max(p.input, p.cache_write_5m if ttl == "5m" else p.cache_write_1h)
    return round((input_tokens * per_in + max_tokens * p.output) / 1e6, 6)
