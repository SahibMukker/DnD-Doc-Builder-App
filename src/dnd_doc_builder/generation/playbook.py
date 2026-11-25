"""D16: writing a character's playbook (`claude playbook <slug>`), the file characters/playbook.py
describes. Effort high (generation.yaml, task `playbook`).

The reply is flat JSON structured output (like D10): the playbook's eight fields, `grounded_in` and
`reviewer_notes`; every field required, `additionalProperties: false` throughout, no unions. SCHEMA
is derived from the pydantic models.

Checks: every decision and reason is one text field, so V1-V4 run on the reply as a list of
paragraphs (`as_output`: one `para` per field, the messages' locations renamed to the field, such as
`position.reason`), with the same template rules as sections. Then the playbook's own form (V4):
a healing / resource order; one slot_plan entry per spell slot level the character has, and none
for a level it hasn't; one next_choices entry per choice the pack lists at the next choice levels,
with exactly `choose` picks from that choice's options. Then V6, the claim check, on the labelled
lines. V5 doesn't apply (the playbook is never printed).
"""
from __future__ import annotations

import json
import re
from dataclasses import replace

from pydantic import ValidationError

from ..characters.playbook import FIELDS, Body, lines
from .schema import GenBlock, GenOutput, _inline


class PlaybookOut(Body):
    grounded_in: list[str]
    reviewer_notes: str


SCHEMA = _inline(PlaybookOut.model_json_schema())


def parse(text):
    """(PlaybookOut, None) or (None, why)."""
    if not text:
        return None, "the reply has no text"
    try:
        data = json.loads(text)
    except ValueError as e:
        return None, f"the reply isn't JSON ({e})"
    try:
        return PlaybookOut.model_validate(data), None
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5])
        return None, f"the reply doesn't match the playbook schema ({errs})"


def body(out: PlaybookOut) -> dict:
    return out.model_dump(mode="json", exclude={"grounded_in", "reviewer_notes"})


def text_fields(out: PlaybookOut) -> list[tuple[str, str]]:
    """(field, text) of every prose field (not the choice keys or picks: those are ids)."""
    return [(loc, t) for loc, t in lines(body(out)) if not loc.endswith((".choice", ".picks", ".level", ".slot_level"))]


def as_output(out: PlaybookOut) -> tuple[GenOutput, list[str]]:
    """The reply as a D10 output, one para per prose field (for V1-V4), and each block's field."""
    tf = text_fields(out)
    blocks = [GenBlock(kind="para", text=t, title="", items=[], header=[], rows=[]) for _, t in tf]
    return GenOutput(blocks=blocks, grounded_in=list(out.grounded_in), reviewer_notes=out.reviewer_notes), \
        [loc for loc, _ in tf]


def claim_blocks(out) -> list:
    """The playbook as content blocks for V6: one para per field, labelled with the field."""
    if isinstance(out, GenOutput):          # never: the playbook's checker is given the PlaybookOut
        raise TypeError("claim_blocks takes the playbook reply")
    return [{"para": f"{loc}: {t}"} for loc, t in text_fields(out)]


LOC = re.compile(r"^blocks\[(\d+)\](?:\.text)?")


def _relocate(m, locs):
    def sub(x):
        return LOC.sub(lambda g: locs[int(g.group(1))] if int(g.group(1)) < len(locs) else g.group(0), x)
    return replace(m, location=sub(m.location))


# ---------------------------------------------------------------- the playbook's own form
def facts(subject) -> dict:
    """What the form check needs from the character: its slot levels and the next choices."""
    from . import pack as P
    *_, (d, c, rules, r, ch) = P.character_layer(subject, with_playbook=False)
    slots = sorted(int(k) for k, v in ((r.spellcasting or {}).get("slots") or {}).items() if v)
    coming = P.next_choices(c, rules, r.level)
    return {"slot_levels": slots,
            "choices": {(x["level"], x["key"]): (x["choose"], [o["rules_id"] for o in x["options"] if "rules_id" in o])
                        for x in coming}}


def structure(f: dict, out: PlaybookOut) -> list:
    from .validators import Message
    msgs = []
    if not out.healing_order:
        msgs.append(Message("V4", "healing_order", "empty", "the playbook needs the healing order (or, for a "
                                                             "non-healer, the order the main resources are spent in)"))
    have = f["slot_levels"]
    got = [s.slot_level for s in out.slot_plan]
    for lv in sorted(set(got) - set(have)):
        msgs.append(Message("V4", "slot_plan", f"slot_level {lv}", "the character has no spell slots of that level"))
    for lv in have:
        if got.count(lv) != 1:
            msgs.append(Message("V4", "slot_plan", f"slot_level {lv} given {got.count(lv)} time(s)",
                                "one entry for each spell slot level the character has"))
    want = f["choices"]
    seen = set()
    for i, nc in enumerate(out.next_choices):
        key = (nc.level, nc.choice)
        loc = f"next_choices[{i}]"
        if key not in want:
            msgs.append(Message("V4", loc, f"level {nc.level} {nc.choice!r}", "not a choice the pack lists at the next "
                                                                            "choice levels: copy its level and key"))
            continue
        if key in seen:
            msgs.append(Message("V4", loc, f"level {nc.level} {nc.choice!r}", "this choice is given twice"))
        seen.add(key)
        choose, allowed = want[key]
        bad = [p for p in nc.picks if p not in allowed]
        if bad:
            msgs.append(Message("V4", f"{loc}.picks", ", ".join(bad), "not one of that choice's options in the pack: a "
                                                                     "pick is an option's rules_id"))
        if len(nc.picks) != choose:
            msgs.append(Message("V4", f"{loc}.picks", f"{len(nc.picks)} pick(s)", f"that choice takes {choose}"))
    for lv, k in sorted(set(want) - seen):
        msgs.append(Message("V4", "next_choices", f"level {lv} {k!r} missing", "one entry for each choice the pack lists "
                                                                             "at the next choice levels"))
    return msgs


def validate(ctx, text) -> list:
    """Every message for one playbook reply (V1-V4, the form check, then V6 if nothing failed)."""
    from . import validators as V
    out, why = parse(text)
    if out is None:
        return [V.Message("V4", "reply", "not the schema", why)]
    g, locs = as_output(out)
    hits, unknown = V.name_hits(ctx, g)
    msgs = V.v1(ctx, g, hits) + V.v2(ctx, hits, unknown) + V.invented_damage(ctx, g) + V.v3(ctx, g) + V.v4(ctx, g)
    msgs = [_relocate(m, locs) for m in msgs]
    if "facts" not in ctx._cache:
        ctx._cache["facts"] = facts(ctx.subject)
    msgs += structure(ctx._cache["facts"], out)
    if not V.errors(msgs) and ctx.claim_check is not None:
        msgs += ctx.claim_check(out)
    return msgs


def fields_of(out: PlaybookOut) -> list[tuple[str, str]]:
    """Every field as (location, text), for the retry diff."""
    return lines(body(out)) + [("grounded_in", ", ".join(out.grounded_in))]


def stamped(out: PlaybookOut, subject, model: str, note: str | None, request_sha256: str) -> tuple[dict, tuple]:
    """The playbook file's data (characters.playbook.stamp plus prompt_version, review_note,
    request_sha256), and (character data, resolution, rules) it was stamped against."""
    from ..characters.playbook import stamp
    from . import pack as P
    from .cards import prompt_version
    *_, (d, c, rules, r, ch) = P.character_layer(subject, with_playbook=False)
    data = stamp(body(out), model, out.grounded_in, d, r, rules)
    data["generated"]["prompt_version"] = prompt_version()
    if note:                                    # the reviewer's notes, oldest first (notes.py)
        data["generated"]["review_notes"] = list(note)
    data["generated"]["request_sha256"] = request_sha256
    return data, (d, r, rules)


__all__ = ["SCHEMA", "PlaybookOut", "parse", "validate", "as_output", "claim_blocks", "stamped", "FIELDS"]
