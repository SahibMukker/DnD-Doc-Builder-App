"""The API ledger: `.cache/api-ledger.jsonl` (gitignored), one JSON line per call that reached the
API or was refused by a cap. It holds counts and identifiers only, never prompt or response text,
and never the key:

    time phase step run command task target model mode attempt outcome request_id
    input_tokens cache_creation_input_tokens cache_read_input_tokens output_tokens thinking_tokens cost_usd

outcome: ok | validation_failed | refused_by_cap | refused_by_consent | refusal | max_tokens | error.
`step` comes from $DND_GEN_STEP (the 3b step being run; default "-"). `run` is one command run's id
(every call of one `claude ...` invocation; the per-command cap is per run). Lines written before
run ids existed group by command and minute (run_of).
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

from ..paths import REPO_DIR

LEDGER = REPO_DIR / ".cache" / "api-ledger.jsonl"
OUTCOMES = ("ok", "validation_failed", "refused_by_cap", "refused_by_consent", "refusal", "max_tokens", "error")
FIELDS = ("time", "phase", "step", "run", "command", "task", "target", "model", "mode", "attempt", "outcome", "request_id",
          "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens",
          "thinking_tokens", "cost_usd")
TOKENS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def ledger_path() -> Path:
    return Path(os.environ.get("DND_GEN_LEDGER") or LEDGER)


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def line(**kw) -> dict:
    """A ledger line with exactly FIELDS (anything else is refused, so no text can slip in)."""
    extra = set(kw) - set(FIELDS)
    if extra:
        raise ValueError(f"ledger: unknown fields {sorted(extra)}")
    if kw.get("outcome") not in OUTCOMES:
        raise ValueError(f"ledger: outcome {kw.get('outcome')!r}")
    d = {f: kw.get(f) for f in FIELDS}
    d["time"] = d["time"] or now()
    d["step"] = d["step"] or os.environ.get("DND_GEN_STEP") or "-"
    for t in TOKENS + ("thinking_tokens",):
        d[t] = int(d[t] or 0)
    d["cost_usd"] = float(d["cost_usd"] or 0.0)
    return d


def append(d: dict, path=None):
    path = Path(path or ledger_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(d, sort_keys=False, ensure_ascii=False) + "\n")


def read(path=None) -> list[dict]:
    path = Path(path or ledger_path())
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def phase_total(phase: str, since: str, path=None) -> float:
    """USD spent in the phase: lines of that phase on or after `since` (YYYY-MM-DD)."""
    return round(sum(x["cost_usd"] for x in read(path) if x.get("phase") == phase and x["time"][:10] >= since), 6)


def totals(lines, by: str | None = None) -> list[dict]:
    """[{group, calls, the four token kinds, thinking_tokens, cost_usd, cache_hit_rate}], by task | command | step."""
    groups: dict = {}
    for x in lines:
        g = groups.setdefault(x.get(by) if by else "all", {"calls": 0, **{t: 0 for t in TOKENS}, "thinking_tokens": 0,
                                                            "cost_usd": 0.0})
        g["calls"] += 1
        for t in TOKENS + ("thinking_tokens",):
            g[t] += int(x.get(t) or 0)
        g["cost_usd"] += float(x.get("cost_usd") or 0)
    out = []
    for name in sorted(groups, key=str):
        g = groups[name]
        cached = g["cache_read_input_tokens"]
        all_in = g["input_tokens"] + g["cache_creation_input_tokens"] + cached
        out.append({"group": name, **g, "cost_usd": round(g["cost_usd"], 6),
                    "cache_hit_rate": round(cached / all_in, 3) if all_in else 0.0})
    return out


def run_of(x: dict) -> str:
    return x.get("run") or f"{x['command']}@{x['time'][:16]}"


def largest_run(lines):
    """(run, command, calls, USD) of the costliest single run, or None."""
    runs: dict = {}
    for x in lines:
        r = runs.setdefault(run_of(x), [x["command"], 0, 0.0])
        r[1] += 1
        r[2] += float(x.get("cost_usd") or 0)
    if not runs:
        return None
    k = max(runs, key=lambda k: runs[k][2])
    return (k, runs[k][0], runs[k][1], round(runs[k][2], 6))


def spend_lines(lines, by=None) -> list[str]:
    head = f"{'group' if by else '':<22}{'calls':>6}{'input':>10}{'cache wr':>10}{'cache rd':>10}{'output':>9}" \
           f"{'thinking':>10}{'USD':>10}{'hit rate':>10}"
    out = [head]
    for g in totals(lines, by) + ([*totals(lines)] if by else []):
        name = g["group"] if g["group"] != "all" or not by else "TOTAL"
        out.append(f"{str(name)[:21]:<22}{g['calls']:>6}{g['input_tokens']:>10}{g['cache_creation_input_tokens']:>10}"
                   f"{g['cache_read_input_tokens']:>10}{g['output_tokens']:>9}{g['thinking_tokens']:>10}"
                   f"{g['cost_usd']:>10.4f}{g['cache_hit_rate']:>10.1%}")
    return out
