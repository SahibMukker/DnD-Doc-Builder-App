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

from ..content_yaml import load
from . import checks3c as CK
from . import consent as C

from ..characters.playbook import FIELDS, Body, NextGain, PartyPlay, Skip, Step, lines
from .schema import GenBlock, GenOutput, _inline


class PlaybookOut(Body):
    # 3c: required in a reply (a 3b playbook file has none of them; Body gives them defaults)
    hold_back: list[Step]
    party_play: list[PartyPlay]
    skipped: list[Skip]
    next_level_plan: list[NextGain]
    grounded_in: list[str]
    reviewer_notes: str


SCHEMA = _inline(PlaybookOut.model_json_schema())


class LegacyOut(Body):
    """A 3b reply (before hold_back, party_play, skipped, next_level_plan): only for reading the
    committed replays of playbooks written then (Wren's)."""
    grounded_in: list[str]
    reviewer_notes: str


def parse(text, legacy: bool = False):
    """(PlaybookOut, None) or (None, why). legacy: a 3b reply (LegacyOut), for its replay test."""
    if not text:
        return None, "the reply has no text"
    try:
        data = json.loads(text)
    except ValueError as e:
        return None, f"the reply isn't JSON ({e})"
    try:
        return (LegacyOut if legacy else PlaybookOut).model_validate(data), None
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5])
        return None, f"the reply doesn't match the playbook schema ({errs})"


def body(out: PlaybookOut) -> dict:
    return out.model_dump(mode="json", by_alias=True, exclude_unset=True, exclude={"grounded_in", "reviewer_notes"})


ID_FIELDS = (".choice", ".picks", ".level", ".slot_level", ".rules_id", ".gain", ".with")


def text_fields(out: PlaybookOut) -> list[tuple[str, str]]:
    """(field, text) of every prose field (not the choice keys, picks, gains or names: those are ids)."""
    return [(loc, t) for loc, t in lines(body(out)) if not loc.endswith(ID_FIELDS)]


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
ACTION_WORDS = re.compile(r"\b(?:bonus action|magic action|reaction|as an action|take an action)\b", re.IGNORECASE)


def _name_of(rules, rid: str) -> str | None:
    from ..rules.check import resolve_rules_id, rules_option
    try:
        e, f = resolve_rules_id(rules, rid)
        o = rules_option(rules, rid)
    except KeyError:
        return None
    return (o or f or e).name


def coverage(c, rules, r) -> dict:
    """{rules_id: [names]}: what the playbook must plan or skip (3c): every feature with uses, every
    campaign boon, every species trait with uses or an action (Bonus Action, Magic action, Reaction).
    A boon's names include the part names play_intent.must_use gives it."""
    from ..characters.models import must_use_parts
    out: dict[str, list[str]] = {}
    for u in r.uses:
        out.setdefault(u["rid"], []).append(u["name"])
    for f in r.features:
        if f.origin == "boon":
            out.setdefault(f.rid, []).append(f.name)
        elif f.origin == "species" and f.rid not in out:
            from ..rules.check import resolve_rules_id
            try:
                _, ft = resolve_rules_id(rules, f.rid)
            except KeyError:
                continue
            text = " ".join(str(x) for x in (getattr(ft, "text", None) or []))
            if ft is not None and (ft.uses is not None or ACTION_WORDS.search(text)):
                out[f.rid] = [f.name]
    for b in (c.build.boons if c.build else []):
        out.setdefault(b, [])
        name = _name_of(rules, b)
        if name and name not in out[b]:
            out[b].append(name)
    for item in (c.play_intent.must_use if c.play_intent else []):
        rid, part = must_use_parts(item)
        if part and rid in out and part not in out[rid]:
            out[rid].append(part)
    # 3c round 2: every cantrip the character knows (its own and granted ones)
    names = [x.name for x in c.spellcasting.cantrips] if c.spellcasting is not None else []
    for n in names + [f"x:x:{x}" for x in r.cantrips]:
        e = rules.get("spell", n.split(":")[2]) if n.startswith("x:x:") else rules.by_name("spell", n)
        if e is not None and e.level == 0:
            out.setdefault(f"{e.source}:spell:{e.id}", []).append(e.name)
    return {k: list(dict.fromkeys(v)) for k, v in out.items()}


def must_use(c, rules) -> list[tuple[str, str, list[str]]]:
    """[(item, rules_id, names)] of play_intent.must_use: a part's name, else the entry's."""
    from ..characters.models import must_use_parts
    out = []
    for item in (c.play_intent.must_use if c.play_intent else []):
        rid, part = must_use_parts(item)
        out.append((item, rid, [part] if part else [x for x in [_name_of(rules, rid)] if x]))
    return out


def facts(subject) -> dict:
    """What the form check needs from the character: its slot levels, the next choices, and (3c) the
    coverage set, the must_use items, the party's names and the next level's gains."""
    from . import pack as P
    *_, (d, c, rules, r, ch) = P.character_layer(subject, with_playbook=False)
    slots = sorted(int(k) for k, v in ((r.spellcasting or {}).get("slots") or {}).items() if v)
    coming = P.next_choices(c, rules, r.level)
    nxt = P.next_level(subject, d, rules, r)
    camp = P._load(subject)[5]
    names = []
    if camp is not None:
        camp_data = load(camp / "campaign.yaml").data or {}
        fixture_camp = P.FIXTURES.resolve() in camp.resolve().parents
        reg = None if fixture_camp else C.load_register()
        blocked = [] if fixture_camp else C.withheld_names(
            [p.get("character") for p in camp_data.get("party") or [] if p.get("character") and
             ((s := C.slug_for(p["character"], reg)) is None or "api" not in reg.characters[s].scope)], reg)
        camp_data, _ = P.leave_out(camp_data, blocked)
        names = [m["name"] for m in P.party_members(subject, camp_data, reg)]
    return {"slot_levels": slots,
            "choices": {(x["level"], x["key"]): (x["choose"], [o["rules_id"] for o in x["options"] if "rules_id" in o])
                        for x in coming},
            "coverage": coverage(c, rules, r), "must_use": must_use(c, rules), "party": names,
            "features": sorted({f.rid for f in r.features}),
            "concentration": [n for n, _ in CK.concentration_spells(c, r, rules, nxt)],
            "concentration_now": [n for n, e in CK.concentration_spells(c, r, rules) if e.level > 0],
            "options": {g["gain"]: [o["name"] for o in g.get("options", [])] for g in (nxt or {}).get("gains", [])
                        if g.get("options")},
            "gains": [g["gain"] for g in (nxt or {}).get("gains", [])],
            "notes": [(n["about"], n["text"]) for n in P.player_notes_on(P.hold_back_secrets(d)[0], coming)],
            "option_names": {o["rules_id"]: o["name"] for x in coming for o in x["options"] if "rules_id" in o}}


def _norm(s: str) -> str:
    return " ".join(s.replace("’", "'").lower().split())


def _covered(rid: str, names, grounded, text: str) -> bool:
    """Named by rules_id in grounded_in (itself, its entry, or one of its features / options) and by
    one of its names in a field's text."""
    entry = rid.split("/")[0]
    ids = any(g == rid or g == entry or g.startswith(rid + "/") or rid.startswith(g + "/") for g in grounded)
    return ids and any(_norm(n) in text for n in names)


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
        for about, text in f.get("notes", []):      # 3c: a player's note about this choice
            if about != nc.choice:
                continue
            names = [_norm(f.get("option_names", {}).get(p_, p_.rsplit("/", 1)[-1].replace("-", " ")))
                     for p_ in nc.picks]
            if not any(n_ and n_ in _norm(text) for n_ in names) and "note" not in _norm(nc.reason):
                msgs.append(Message("V4", f"{loc}.picks", ", ".join(nc.picks),
                                    f"the player's note says {text!r}: follow it, or say in the reason why not"))
    for lv, k in sorted(set(want) - seen):
        msgs.append(Message("V4", "next_choices", f"level {lv} {k!r} missing", "one entry for each choice the pack lists "
                                                                             "at the next choice levels"))
    return msgs + structure_3c(f, out)


def structure_3c(f: dict, out: PlaybookOut) -> list:
    """3c's form checks: hold_back, party_play, coverage and must_use (planned in a field, or skipped
    with a reason), skipped only for what coverage asks, next_level_plan only for real gains."""
    from .validators import Message
    msgs = []
    text = _norm(" ".join(t for _, t in text_fields(out)))
    grounded = list(out.grounded_in)
    skipped = {s.rules_id for s in out.skipped}
    if not out.hold_back:
        msgs.append(Message("V4", "hold_back", "empty", "the playbook needs when not to heal or spend: at least one "
                                                        "step (an ally who is only scratched, a slot worth saving)"))
    party = {_norm(n): n for n in f.get("party", [])}
    for i, p in enumerate(out.party_play):
        if _norm(p.with_) not in party:
            msgs.append(Message("V4", f"party_play[{i}].with", p.with_,
                                "not a party member the pack names" + (f": one of {', '.join(party.values())}"
                                                                       if party else ": the pack names none, so "
                                                                                     "party_play is []")))
    cov = f.get("coverage", {})
    for rid, names in sorted(cov.items()):
        if rid in skipped or _covered(rid, names, grounded, text):
            continue
        msgs.append(Message("V4", "coverage", f"{rid} ({' / '.join(names) or rid})",
                            "plan it in some field (name it, and put its rules_id in grounded_in), or list it in "
                            "skipped with the reason"))
    mu = f.get("must_use", [])
    for item, rid, names in mu:
        if rid in skipped or _covered(rid, names, grounded, text):
            continue
        msgs.append(Message("V4", "must_use", item, "the player wants this planned (play_intent.must_use): name it in "
                                                     "a field and ground it, or skip it with the reason"))
    allowed_skip = set(cov) | {rid for _, rid, _ in mu} | set(f.get("features", []))
    for i, s in enumerate(out.skipped):
        if s.rules_id not in allowed_skip and not any(s.rules_id.startswith(x + "/") for x in allowed_skip):
            msgs.append(Message("V4", f"skipped[{i}].rules_id", s.rules_id,
                                "skipped is only for the character's own features, boons and traits, or a must_use "
                                "item: copy its rules_id from the resolver output"))
    gains = f.get("gains", [])
    seen = set()
    for i, g in enumerate(out.next_level_plan):
        if g.gain not in gains:
            msgs.append(Message("V4", f"next_level_plan[{i}].gain", g.gain,
                                "not one of the next level's gains: copy its `gain`" + (f" ({', '.join(gains)})"
                                                                                       if gains else "")))
        elif g.gain in seen:
            msgs.append(Message("V4", f"next_level_plan[{i}].gain", g.gain, "this gain is given twice"))
        seen.add(g.gain)
    if gains and not out.next_level_plan:
        msgs.append(Message("V4", "next_level_plan", "empty", "say what to do with the next level's gains that matter"))
    # 3c round 2: the prepared picks come from their options
    for gain, opts in f.get("options", {}).items():
        entry = next((x for x in out.next_level_plan if x.gain == gain), None)
        if entry is None:
            msgs.append(Message("V4", "next_level_plan", f"{gain} missing", "name the new prepared picks from that "
                                                                          "gain's options"))
        elif not any(_norm(o) in _norm(entry.decision) for o in opts):
            msgs.append(Message("V4", f"next_level_plan[{out.next_level_plan.index(entry)}].decision", gain,
                                "name the picks from the gain's options (by name)"))
    # 3c round 2: the Concentration plan names a default and the spell worth swapping in
    conc = f.get("concentration", [])
    now = f.get("concentration_now", [])
    cp = _norm(out.concentration_plan.decision + " " + out.concentration_plan.reason)
    named = [n for n in conc if _norm(n) in cp]
    missing = [n for n in now if _norm(n) not in cp]
    if len(conc) >= 2 and len(named) < 2:
        msgs.append(Message("V4", "concentration_plan", f"names {named or 'none'}",
                            "give the default Concentration spell and the one worth swapping in (and when): two of "
                            + ", ".join(conc)))
    elif missing:
        msgs.append(Message("V4", "concentration_plan", f"leaves out {', '.join(missing)}",
                            "rank every Concentration spell the character has prepared: the default, the swap, and the "
                            "one case each other one is for"))
    # 3c round 2: a step triggered by another creature's roll or turn is off_turn's
    for i, s in enumerate(out.healing_order):
        if CK.off_turn_trigger(s.step) or CK.OFF_TURN.search(CK._plain(s.step.split(":")[0])):
            msgs.append(Message("V4", f"healing_order[{i}].step", repr(s.step[:70]),
                                "its trigger is another creature's roll or turn: it belongs in off_turn"))
    if not gains and out.next_level_plan:
        msgs.append(Message("V4", "next_level_plan", "not empty", "the pack lists no next level: next_level_plan is []"))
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
