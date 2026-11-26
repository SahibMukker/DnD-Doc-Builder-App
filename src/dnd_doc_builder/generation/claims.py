"""V6, the claim check (D15): a second call, on the same pack, that checks the rules claims of a
generated guide section, v2 section or library guide section (not cards).

The request has the pack's system layers (so it reads the same cache) and one user message: the
instructions in claims.md and the section as numbered lines. The reply (CLAIM_SCHEMA, flat like D10):

    {"claims": [{"location": "[3]", "claim": str, "verdict": supported | contradicted | unsupported,
                 "quote": str}], "reviewer_notes": str}

- contradicted, with a quote that is in the pack: an error (V6), sent back on the retry with the quote;
- contradicted with a quote the pack doesn't hold, or unsupported: a warning for the reviewer;
- supported with a quote the pack doesn't hold: a warning (the check's own grounding failed).
A claim-check reply that isn't the schema is a warning too: V6 never fails a section on its own error.
Ledgered as task `claim-check`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from .schema import _inline

HERE = Path(__file__).resolve().parent
TASK = HERE / "claims.md"


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    location: str
    claim: str
    verdict: Literal["supported", "contradicted", "unsupported"]
    quote: str


class ClaimReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    claims: list[Claim]
    reviewer_notes: str


CLAIM_SCHEMA = _inline(ClaimReport.model_json_schema())


def section_lines(blocks) -> list[str]:
    """A section's blocks as numbered plain lines: [n] text (bullets as items, tables as rows)."""
    out = []

    def add(t):
        out.append(f"[{len(out) + 1}] {t}")
    for b in blocks:
        k, v = next(iter(b.items())) if isinstance(b, dict) else (b, None)
        if k in ("para", "h3", "subhead", "bar"):
            add(v if isinstance(v, str) else (v.get("text") or v.get("title") or ""))
        elif k in ("bullets", "numbered", "checklist"):
            for x in v:
                add(f"- {x}")
        elif k == "table":
            add(" | ".join(v.get("header") or []))
            for r in v["rows"]:
                add(" | ".join(r if isinstance(r, list) else r.get("cells", [])))
        elif k == "callout":
            add((f"{v['title']}: " if isinstance(v, dict) and v.get("title") else "") +
                (v["text"] if isinstance(v, dict) else v))
        elif k == "section":
            add(f"{v.get('title')} ({v.get('sub', '')})")
    return out


def request(client, pack, blocks) -> dict:
    text = TASK.read_text(encoding="utf-8").strip() + "\n\n# The section\n" + "\n".join(section_lines(blocks)) + "\n"
    return client.request("claim-check", pack.system(client.cfg.cache_ttl, task=False), [{"role": "user", "content": text}],
                          CLAIM_SCHEMA)


def _norm(s: str) -> str:
    s = s.replace("’", "'").replace("“", '"').replace("”", '"').replace("*", "")
    return re.sub(r"\s+", " ", s).strip().lower()


def parse(text) -> tuple[ClaimReport | None, str | None]:
    try:
        return ClaimReport.model_validate(json.loads(text or "")), None
    except (ValueError, ValidationError) as e:
        return None, f"{type(e).__name__}"


def messages(report: ClaimReport, pack_text: str) -> list:
    from .validators import Message
    hay = _norm(pack_text)
    out = []
    for c in report.claims:
        found = bool(c.quote.strip()) and _norm(c.quote) in hay
        loc = f"claim {c.location}"
        if c.verdict == "contradicted":
            if found:
                out.append(Message("V6", loc, repr(c.claim), f"the pack says otherwise: \"{c.quote.strip()}\"",
                                   code="contradicted"))
            else:
                out.append(Message("V6", loc, repr(c.claim), "flagged as contradicted, but its quote isn't in the pack: "
                                                             "check it by hand", "warning", "contradicted-unquoted"))
        elif c.verdict == "unsupported":
            out.append(Message("V6", loc, repr(c.claim), "the pack doesn't support this claim", "warning", "unsupported"))
        elif not found:
            out.append(Message("V6", loc, repr(c.claim), "marked supported, but the quote isn't in the pack", "warning",
                               "unquoted"))
    return out


WORDS_PER_CLAIM = 40     # fewer claims than one per this many words of rules content: the check didn't run

# 3c, style guide v5: "never" / "always" in advice only for a rule
ABSOLUTE = re.compile(r"\b(?:never|always|do not|don['’]t)\b", re.IGNORECASE)    # round 2: bans too
SENTENCE = re.compile(r"(?<=[.!?])\s+")
CONTENT = re.compile(r"[a-z0-9']+")
STOP = frozenset("a an the and or of to in on at for with you your it its is are be by as from that this when".split())
OVERLAP = 0.4            # share of a supported claim's words a sentence holds to count as grounding it


def _words(s: str) -> set:
    return {w for w in CONTENT.findall(_norm(s)) if w not in STOP}


def absolutes(rep: ClaimReport, blocks) -> list:
    """V4 warnings (style v5): a sentence with "never" or "always" that no supported claim on its line
    grounds is advice stated as a rule: it should give the default and its exception."""
    from .validators import Message
    by_line: dict[str, list[set]] = {}
    for c in rep.claims:
        if c.verdict == "supported":
            by_line.setdefault(c.location.strip(), []).append(_words(c.claim))
    out = []
    for line in section_lines(blocks):
        num, _, text = line.partition("] ")
        loc = num + "]"
        if text.startswith("hold_back["):        # the playbook's "when not to spend": bans by design
            continue
        for sent in SENTENCE.split(text):
            if not ABSOLUTE.search(sent):
                continue
            sw = _words(sent)
            if any(cw and len(cw & sw) / len(cw) >= OVERLAP for cw in by_line.get(loc, [])):
                continue
            out.append(Message("V4", f"line {loc}", repr(sent.strip()[:90]),
                               "\"never\", \"always\" and bans (\"do not cast X\") in advice are for what a rule "
                               "forbids or requires: give the default and the exception that changes it", "warning",
                               "absolute"))
    return out


def content_words(blocks) -> int:
    """Words of rules content: the section's lines without its bar and headings."""
    n = 0
    for b in blocks:
        k, v = next(iter(b.items())) if isinstance(b, dict) else (b, None)
        if k in ("section", "bar", "h3", "subhead"):
            continue
        n += sum(len(re.sub(r"^\[\d+\] (- )?", "", l).split()) for l in section_lines([b]))
    return n


def sparse(rep, blocks) -> bool:
    return len(rep.claims) < content_words(blocks) / WORDS_PER_CLAIM


def run_check(client, pack, blocks):
    """(report or None, why, how many calls): the claim check, re-run once with the line-by-line
    instruction when it returns too few claims to have read the section."""
    from .validators import Message
    meta = pack.meta(task=False)
    meta.task = "claim-check"
    ok = lambda t: [] if parse(t)[0] else [Message("V6", "reply", "not the claim schema", "the check failed", "warning")]
    req = request(client, pack, blocks)
    r = client.call(req, meta, validate=ok)
    rep, why = parse(r.text)
    if rep is not None and sparse(rep, blocks):
        words = content_words(blocks)
        nudge = (f"You returned {len(rep.claims)} claims for {words} words of rules content: too few, so the section "
                 f"wasn't checked. Go through it line by line; every line that states a rule gives at least one claim. "
                 f"Return the whole report again.")
        req2 = dict(req, messages=list(req["messages"]) + [{"role": "assistant", "content": r.text},
                                                            {"role": "user", "content": nudge}])
        r = client.call(req2, meta, attempt=2, validate=ok)
        rep, why = parse(r.text)
        if rep is not None and sparse(rep, blocks):
            return rep, "sparse", 2
    return rep, why or r.outcome, 1 if r.request_id is None else 1


def checker(client, pack, to_blocks):
    """A validators.Context.claim_check: runs V6 on a reply's mapped blocks (to_blocks(out))."""
    from .validators import Message

    def check(out):
        blocks = to_blocks(out)
        rep, why, _ = run_check(client, pack, blocks)
        check.reports.append((rep, blocks))
        if rep is None:
            return [Message("V6", "claim check", "no report", f"the claim check failed ({why}): "
                                                               "review the section by hand", "warning")]
        if why == "sparse":
            return [Message("V6", "claim check", f"{len(rep.claims)} claims for {content_words(blocks)} words",
                            "the claim check didn't read the section (too few claims, twice): it counts as not run",
                            code="claims-sparse")]
        return messages(rep, pack_text(pack)) + absolutes(rep, blocks)
    check.reports = []                     # (report or None, blocks) per call: the commands print the counts
    return check


def summary(check) -> str:
    """The last claim check's counts, for the commands' output."""
    if not getattr(check, "reports", None):
        return "V6: not run (an earlier check failed)"
    rep, blocks = check.reports[-1]
    if rep is None:
        return "V6: no report"
    n = {v: sum(c.verdict == v for c in rep.claims) for v in ("supported", "contradicted", "unsupported")}
    return (f"V6: {len(rep.claims)} claims for {content_words(blocks)} words (supported {n['supported']}, "
            f"contradicted {n['contradicted']}, unsupported {n['unsupported']})")


def pack_text(pack) -> str:
    """Everything the pack says (the claim check may quote any layer but the section), but the
    playbook: it holds decisions, not rules, so a quote from it supports nothing."""
    from .pack import PLAYBOOK_HEAD
    from .validators import _chunks
    return "\n".join(c for l in pack.layers if l.name != "section" for c in _chunks(l.text)
                     if not c.startswith(PLAYBOOK_HEAD))
