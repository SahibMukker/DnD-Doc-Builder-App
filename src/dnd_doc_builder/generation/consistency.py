"""V7, the consistency check: one call that reads all of a character's generated guide and v2 sections
together and lists where they contradict each other (positioning, healing order, which slots to save,
what the hands hold, default choices), and, when the character has a playbook (D16), every section
sentence that contradicts one of its decisions, naming the field. Findings go to the report and never
fail on their own: the reviewer decides which section is regenerated with a note.

The request has a pack's system layers for the character (the same cache as the sections) and one
user message: consistency.md and every section as numbered lines. The reply (flat, like D10):

    {"findings": [{"topic": str, "section_a": slot, "sentence_a": str, "section_b": slot | "playbook",
                   "sentence_b": str, "playbook_field": str, "why": str}], "reviewer_notes": str}

Each finding's sentences are checked against the sections they name (`verified`). Ledgered as task
`consistency`.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from ..content_yaml import load
from .claims import section_lines
from .schema import _inline

HERE = Path(__file__).resolve().parent
TASK = HERE / "consistency.md"


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    topic: str
    section_a: str
    sentence_a: str
    section_b: str
    sentence_b: str
    playbook_field: str          # "" between two sections; else the playbook line's field (section_b "playbook")
    why: str


class ConsistencyReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    findings: list[Finding]
    reviewer_notes: str


SCHEMA = _inline(ConsistencyReport.model_json_schema())


def sections(folder) -> list[tuple[str, list]]:
    """(slot, blocks) of every generated guide / v2 section of a character, in document order."""
    from ..characters.sections import split
    folder = Path(folder)
    out = []
    for p in sorted(folder.glob("guide/slots/*.yaml")) + sorted(folder.glob("v2/slots/*.yaml")) + \
            sorted(x for x in folder.glob("v2/*.yaml") if x.name != "_doc.yaml"):
        blocks, meta = split(load(p).data, str(p))
        if meta is not None:
            out.append((meta.task, blocks))
    return out


PLAYBOOK = "playbook"


def playbook_lines(body) -> list[str]:
    from ..characters.playbook import lines
    return [f"{f}: {t}" for f, t in lines(body)] if body else []


def request(client, pack, secs, playbook=None) -> dict:
    parts = [TASK.read_text(encoding="utf-8").strip(), "# The sections"]
    for slot, blocks in secs:
        parts.append(f"## {slot}\n" + "\n".join(section_lines(blocks)))
    if playbook:
        parts.append("# The playbook (field: decision)\n" + "\n".join(playbook_lines(playbook)))
    return client.request("consistency", pack.system(client.cfg.cache_ttl, task=False),
                          [{"role": "user", "content": "\n\n".join(parts) + "\n"}], SCHEMA)


def parse(text):
    try:
        return ConsistencyReport.model_validate(json.loads(text or "")), None
    except (ValueError, ValidationError) as e:
        return None, type(e).__name__


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("*", "")).strip().lower()


@dataclass
class Checked:
    finding: Finding
    verified: bool              # both sentences are in the sections they name


def verify(rep: ConsistencyReport, secs, playbook=None) -> list[Checked]:
    """Each finding, with whether its quotes are where it says (a playbook finding: its sentence is the
    named field's text)."""
    from ..characters.playbook import lines
    text = {slot: _norm(" ".join(section_lines(blocks))) for slot, blocks in secs}
    fields = {f: _norm(t) for f, t in lines(playbook)} if playbook else {}
    text[PLAYBOOK] = " ".join(fields.values())
    out = []
    for f in rep.findings:
        ok = all(_norm(s)[:80] in text.get(sec, "") for sec, s in ((f.section_a, f.sentence_a),
                                                                   (f.section_b, f.sentence_b)))
        if f.section_b == PLAYBOOK or f.playbook_field:
            ok = ok and f.section_b == PLAYBOOK and _norm(f.sentence_b)[:80] in fields.get(f.playbook_field, "")
        out.append(Checked(f, ok))
    return out


def check(client, subject, slot="guide.summary"):
    """(checked findings, report or None, why): V7 for a character's sections as they are in its folder."""
    from . import pack as P
    secs = sections(subject.folder)
    if len(secs) < 2:
        return [], None, "fewer than two generated sections"
    pk = P.character_pack(subject, slot)
    pb = P.playbook_body(subject)
    meta = pk.meta(task=False)
    meta.task = "consistency"
    r = client.call(request(client, pk, secs, pb), meta)
    rep, why = parse(r.text)
    if rep is None:
        return [], None, why or r.outcome
    return verify(rep, secs, pb), rep, None


def lines(checked, rep) -> list[str]:
    out = []
    for i, c in enumerate(checked, 1):
        f = c.finding
        b = f"playbook {f.playbook_field}" if f.section_b == PLAYBOOK else f.section_b
        out += [f"{i}. [{f.topic}] {f.why}" + ("" if c.verified else "  (a quoted sentence isn't in its section: check by hand)"),
                f"   {f.section_a}: \"{f.sentence_a}\"", f"   {b}: \"{f.sentence_b}\""]
    out.append(f"{len(checked)} finding(s)" + (f"; reviewer notes: {rep.reviewer_notes}" if rep and rep.reviewer_notes else ""))
    return out
