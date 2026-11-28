"""One generation, with the retry policy.

  1. the request: the pack's system layers (cached) and section message, the D10 schema as JSON
     structured output, the task's model / max_tokens / effort / thinking (generation.yaml);
  2. the call validates the reply (validators.validate); every attempt is a ledger line;
  3. a validation failure is retried once (the task's `retries`), the error messages sent back
     after the first reply;
  4. still failing (or a refusal, or max_tokens): the raw replies and their messages go to
     `.cache/generation/failed/<UTC time>-<target>.json`, nothing is written, GenerationFailed.

The caller writes the mapped content (cards, slots, own sections) only from a Generated.
A Kind says what the reply is: SECTION (the D10 schema, validators.validate) or PLAYBOOK (D16).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..paths import REPO_DIR
from .client import GenerationError
from .schema import SCHEMA, GenOutput, parse_output
from .validators import errors, feedback, pack_gaps, validate

FAILED = REPO_DIR / ".cache" / "generation" / "failed"


class GenerationFailed(GenerationError):
    def __init__(self, msg, path, gaps=()):
        super().__init__(msg)
        self.path = path
        self.gaps = list(gaps)          # pack gaps: rules names the pack lacks (never retried)


@dataclass(frozen=True)
class Kind:
    schema: dict
    parse: object          # text -> (output, None) | (None, why)
    validate: object       # (ctx, text) -> messages
    fields: object         # output -> [(location, text)], for the retry diff


def _section_fields(out):
    from .validators import fields
    return [(loc, t) for loc, t, _ in fields(out)] + [("grounded_in", ", ".join(out.grounded_in))]


SECTION = Kind(SCHEMA, parse_output, validate, _section_fields)


def _playbook_kind() -> Kind:
    from . import playbook as PB
    return Kind(PB.SCHEMA, PB.parse, PB.validate, PB.fields_of)


@dataclass
class Generated:
    output: object                                     # GenOutput, or playbook.PlaybookOut
    result: object                                     # client.Result of the accepted attempt
    attempts: list = field(default_factory=list)       # every client.Result
    warnings: list = field(default_factory=list)       # the accepted reply's warnings
    kind: Kind = SECTION


def kind_for(pack) -> Kind:
    return _playbook_kind() if pack.task == "playbook" else SECTION


def request_for(client, pack):
    return client.request(pack.task, pack.system(client.cfg.cache_ttl), pack.messages(), kind_for(pack).schema)


def generate(client, pack, ctx, failed_dir=None) -> Generated:
    kind = kind_for(pack)
    req = request_for(client, pack)
    meta = pack.meta()
    retries = client.cfg.task(pack.task).retries
    check = lambda text: kind.validate(ctx, text)        # noqa: E731
    attempts = []
    r = client.call(req, meta, attempt=1, validate=check)
    attempts.append(r)
    n = 1
    while r.outcome == "validation_failed" and n <= retries and not pack_gaps(r.messages):
        n += 1
        req = dict(req, messages=list(req["messages"]) + [
            {"role": "assistant", "content": r.text or ""},
            {"role": "user", "content": feedback(r.messages)}])
        r = client.call(req, meta, attempt=n, validate=check)
        attempts.append(r)
    if r.outcome != "ok":
        path = write_failed(pack, attempts, failed_dir)
        gaps = pack_gaps(r.messages)
        if gaps:
            if any(m.code == "claims-sparse" for m in gaps):
                raise GenerationFailed(f"{pack.target}: the claim check didn't run (too few claims, twice), not "
                                       f"retried. Nothing was written; the reply is in {path}", path, gaps)
            raise GenerationFailed(f"{pack.target}: pack gap, not retried: " + "; ".join(m.what for m in gaps)
                                   + f". The pack must hold these entries. Nothing was written; the reply is in {path}",
                                   path, gaps)
        last = "; ".join(str(m) for m in errors(r.messages)[:3]) or r.outcome
        raise GenerationFailed(f"{pack.target}: {r.outcome} after {len(attempts)} attempt(s): {last}. Nothing was "
                               f"written; the replies and messages are in {path}", path)
    out, _ = kind.parse(r.text)
    return Generated(out, r, attempts, [m for m in r.messages if m.level == "warning"], kind)


def _lines(text, kind: Kind = SECTION) -> list[str]:
    """An attempt's output as one line per text field (for diffs)."""
    out, why = kind.parse(text)
    if out is None:
        return [f"(no output: {why})"]
    return [f"{loc}: {t}" for loc, t in kind.fields(out)]


def retry_diff(attempts, kind: Kind = SECTION) -> str:
    """What each retry changed: a unified diff of the text fields, attempt by attempt."""
    import difflib
    parts = []
    for i in range(1, len(attempts)):
        a, b = _lines(attempts[i - 1].text, kind), _lines(attempts[i].text, kind)
        d = list(difflib.unified_diff(a, b, f"attempt {i}", f"attempt {i + 1}", lineterm="", n=0))
        parts += d
    return "\n".join(parts)


def write_failed(pack, attempts, failed_dir=None) -> Path:
    failed_dir = Path(failed_dir or FAILED)
    from ..paths import guard_write
    guard_write(failed_dir, real=not pack.shareable)
    failed_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    p = failed_dir / f"{stamp}-{re.sub(r'[^A-Za-z0-9.@-]+', '_', pack.target)}.json"
    data = {"target": pack.target, "task": pack.task, "slot": pack.slot,
            "attempts": [{"attempt": i + 1, "outcome": a.outcome, "stop_reason": a.stop_reason,
                          "request_id": a.request_id, "text": a.text,
                          "messages": [m.to_data() for m in a.messages]} for i, a in enumerate(attempts)]}
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return p
