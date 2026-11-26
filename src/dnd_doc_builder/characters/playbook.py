"""A character's playbook (D16): `playbook.yaml` in the character folder, the tactical decisions every
generated guide and v2 section follows. Written first (`claude playbook <slug>`), then an input of the
sections: its text is in their packs and in their inputs_sha256, so an edit marks them stale.

    generated:                 # as a section's (characters/sections.py): by, task: playbook, grounded_in,
      ...                      # inputs_sha256, text_sha256, prompt_version, review_notes, request_sha256
    playbook:
      role: {decision, reason}
      position: {decision, reason}                      # the default place in a fight
      healing_order: [{step, reason}, ...]              # or the main resource order, for a non-healer
      slot_plan: [{slot_level, use, reason}, ...]       # one per slot level the character has; [] for none
      concentration_plan: {decision, reason}
      combat_mode: {default, switch_when, reason}
      off_turn: {decision, reason}                      # reaction use
      next_choices: [{level, choice, picks, reason}, ...]   # choice = the choice key; picks = rules_ids
      hold_back: [{step, reason}, ...]                  # 3c: when not to heal or spend (required, not empty)
      party_play: [{with, combo, reason}, ...]          # 3c: combos with party members who consented (api)
      skipped: [{rules_id, reason}, ...]                # 3c: limited-use features, boons, traits not planned
      next_level_plan: [{gain, decision, reason}, ...]  # 3c: what to do with each gain of the next level

Every decision has its one-line reason. The four 3c fields are required in a generated reply; a
playbook written before 3c (Wren's) has none of them and still loads.

Approval (3c): a generated playbook is `generated.status: proposed` until `claude playbook <slug>
--approve`; `claude guide` refuses a proposed one. A hand-written or hand-edited (locked) playbook is
the player's own decision and counts as approved; a 3b playbook without a status was approved at its
checkpoint and counts as approved too. A playbook without `generated` is the player's own
(hand-written); one whose text no longer matches its stamp was edited by hand (locked): both are
never replaced without --force, like sections (D7). State, as for sections: hand-written, locked,
stale, generated-current.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..content_yaml import ContentError, dump, load

FILE = "playbook.yaml"
TASK = "playbook"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=True)


class Decision(_M):
    decision: str
    reason: str


class Step(_M):
    step: str
    reason: str


class SlotUse(_M):
    slot_level: int
    use: str
    reason: str


class CombatMode(_M):
    default: str
    switch_when: str
    reason: str


class PartyPlay(_M):
    with_: str = Field(alias="with")   # a party member's name as the pack's party chunk gives it
    combo: str
    reason: str


class Skip(_M):
    rules_id: str
    reason: str


class NextGain(_M):
    gain: str                # one of the pack's next_level gains, copied (a rules_id, or slots:<level>, ...)
    decision: str
    reason: str


class NextChoice(_M):
    level: int
    choice: str              # the choice's key, as the pack lists it
    picks: list[str]         # the recommended option(s): rules_ids from the pack's options for that choice
    reason: str


class Body(_M):
    role: Decision
    position: Decision
    healing_order: list[Step]
    slot_plan: list[SlotUse]
    concentration_plan: Decision
    combat_mode: CombatMode
    off_turn: Decision
    next_choices: list[NextChoice]
    hold_back: list[Step] = []
    party_play: list[PartyPlay] = []
    skipped: list[Skip] = []
    next_level_plan: list[NextGain] = []


FIELDS = tuple(Body.model_fields)
NEW_FIELDS = ("hold_back", "party_play", "skipped", "next_level_plan")     # 3c


def path_of(folder) -> Path:
    return Path(folder) / FILE


def read(path) -> tuple[dict, object]:
    """(the playbook body as data, sections.Generated or None) of a playbook file."""
    from .sections import Generated
    data = load(path).data
    if not isinstance(data, dict) or "playbook" not in data or not set(data) <= {"generated", "playbook"}:
        raise ContentError(f"{path}: a playbook file is {{generated, playbook}} (playbook: the decisions)")
    try:
        Body.model_validate(data["playbook"])
    except ValidationError as e:
        raise ContentError(f"{path}: playbook: {e}") from None
    gen = data.get("generated")
    try:
        meta = Generated.model_validate(gen) if gen is not None else None
    except ValidationError as e:
        raise ContentError(f"{path}: generated: {e}") from None
    return data["playbook"], meta


def body_of(folder) -> dict | None:
    """The playbook's decisions (as data) if the folder has one: an input of the guide and v2 sections."""
    p = path_of(folder)
    if not p.exists():
        return None
    data = load(p).data
    return data.get("playbook") if isinstance(data, dict) else None


def state_of(path, character: dict, resolution, rules):
    from .sections import SectionState, current_prompt_version, inputs_hash, text_hash
    body, meta = read(path)
    if meta is None:
        return SectionState(Path(path), "hand-written")
    drift = meta.prompt_version is not None and meta.prompt_version != current_prompt_version()
    notes = [n.model_dump() for n in meta.review_notes]
    if text_hash(body) != meta.text_sha256:
        return SectionState(Path(path), "locked", meta.task, drift, notes)
    if inputs_hash(meta.task, character, resolution, rules, meta.grounded_in) != meta.inputs_sha256:
        return SectionState(Path(path), "stale", meta.task, drift, notes)
    if meta.status == "proposed":                    # 3c: current, but not approved yet
        return SectionState(Path(path), "proposed", meta.task, drift, notes)
    return SectionState(Path(path), "generated-current", meta.task, drift, notes)


def current(path, character: dict, resolution, rules) -> tuple[bool, str]:
    """(usable by the section writers, its state): present, approved (3c) and not stale. A
    hand-written or a hand-edited (locked) playbook is the player's decision, so it counts as
    current and approved."""
    if not Path(path).exists():
        return False, "missing"
    st = state_of(path, character, resolution, rules).state
    return st not in ("stale", "proposed"), st


def approve(path) -> str:
    """Mark a generated playbook approved (`claude playbook --approve`): generated.status only, outside
    both hashes, so the playbook stays generated-current, not locked. Returns what it was."""
    path = Path(path)
    data = load(path).data
    read(path)                                       # it's a playbook file
    gen = data.get("generated")
    if gen is None:
        return "hand-written"                        # the player's own: approved already
    was = gen.get("status") or "approved"
    gen["status"] = "approved"
    path.write_bytes(dump(data).encode("utf-8"))
    return was


def stamp(body: dict, by: str, grounded_in, character: dict, resolution, rules) -> dict:
    from .sections import inputs_hash, text_hash
    return {"generated": {"by": by, "task": TASK, "grounded_in": sorted(grounded_in),
                          "inputs_sha256": inputs_hash(TASK, character, resolution, rules, grounded_in),
                          "text_sha256": text_hash(body), "status": "proposed"},
            "playbook": body}


def write(path, data: dict, character: dict, resolution, rules, force: bool = False):
    """Write a generated playbook unless the one there is hand-written or locked (force: anyway).
    Returns the previous state, or None for a new file."""
    from .sections import LockedError
    path = Path(path)
    prev = None
    if path.exists():
        prev = state_of(path, character, resolution, rules)
        if prev.state in ("hand-written", "locked") and not force:
            raise LockedError(f"{path}: {prev.state}; not overwritten (hand edits win: pass --force to replace it)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump(data).encode("utf-8"))
    return prev


def lines(body: dict) -> list[tuple[str, str]]:
    """(field, text) for every decision and reason, in order: the playbook as V7 and the packs read it."""
    out = []
    for f in FIELDS:
        if f not in body:                            # a 3b playbook has no 3c fields
            continue
        v = body[f]
        if isinstance(v, dict):
            for k, x in v.items():
                out.append((f"{f}.{k}", x))
        else:
            for i, item in enumerate(v):
                for k, x in item.items():
                    if k == "picks":
                        x = ", ".join(x)
                    out.append((f"{f}[{i}].{k}", str(x)))
    return out
