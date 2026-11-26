"""Generated sections: their hashes, their state, and the lock (hand edits win).

A section file (v2/ or guide/, or a named slot in <doc>/slots/) is a YAML list of blocks, or

    generated:                      # metadata: never printed
      by: claude-<model> | test     # who wrote it
      task: guide.combat            # what was asked for (TASKS below)
      grounded_in: [rules_ids]      # the rules entries it was written from
      inputs_sha256: <hex>          # the inputs, when it was written (below)
      text_sha256: <hex>            # its blocks, when it was written
    blocks: [...]

**text_sha256**: sha256 of the blocks in canonical YAML (content_yaml.dump), so reformatting the
file doesn't change it but any edit to the text does.

**inputs_sha256**: sha256 of canonical JSON (sorted keys, no spaces) of
    {"task": task,
     "character": {field: value} for the task's character.yaml fields (TASKS), as the file holds them,
     "resolver": {name: value} for the task's resolver outputs (resolver_outputs),
     "rules": {rules_id: the entry (or feature) as data} for every grounded_in rules_id,
     "playbook": the character's playbook decisions (characters/playbook.py), for a guide.* / v2.* task
                 when the folder has a playbook (D16: editing it marks those sections stale)}
A task not in TASKS uses DEFAULT_TASK.

State (`dnd-doc-builder content status <slug>`):
    hand-written       no `generated`
    locked             text_sha256 differs from the blocks now: edited by hand since it was written
    stale              inputs_sha256 differs from the inputs now: the character or the rules changed
    generated-current  neither
A locked or hand-written section is never rewritten without force (write_generated).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..content_yaml import ContentError, dump, load

HEX = r"^[0-9a-f]{64}$"


class ReviewNote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    text: str = Field(min_length=1)


class Generated(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    by: str = Field(min_length=1)
    task: str = Field(min_length=1)
    grounded_in: list[str] = []
    inputs_sha256: str = Field(pattern=HEX)
    text_sha256: str = Field(pattern=HEX)
    prompt_version: str | None = None    # 3b: the prompt it was written with (generation.cards.prompt_version)
    review_notes: list[ReviewNote] = []  # 3b: the reviewer's notes, oldest first (generation/notes.py); not in inputs_sha256
    request_sha256: str | None = Field(default=None, pattern=HEX)   # 3b: the accepted call's request (its replay key)
    status: Literal["proposed", "approved"] | None = None   # 3c: a playbook's approval (outside both hashes)


# What each task reads. character: top-level character.yaml fields; resolver: resolver_outputs.
DEFAULT_TASK = {"character": ["build", "classes", "abilities", "choices", "rulings"],
                "resolver": ["level", "features", "choices"]}
TASKS = {
    "card": {"character": [], "resolver": []},          # a library card: its rules entry only
    "library-guide": {"character": [], "resolver": []}, # a library guide section: its rules entries only
    "guide.intro": {"character": ["name", "short_name", "build", "classes", "story"], "resolver": ["level", "features"]},
    "guide.glance": {"character": ["build", "classes", "abilities", "ac", "equipment"],
                     "resolver": ["level", "features", "spellcasting"]},
    "guide.combat": {"character": ["build", "classes", "abilities", "choices", "equipment", "spellcasting"],
                     "resolver": ["level", "features", "spellcasting", "uses"]},
    "guide.outside-combat": {"character": ["build", "classes", "abilities", "choices", "spellcasting"],
                             "resolver": ["level", "features", "grants"]},
    "guide.spells": {"character": ["build", "classes", "spellcasting"], "resolver": ["level", "spellcasting"]},
    "guide.build-paths": {"character": ["build", "classes", "abilities", "choices"],
                          "resolver": ["level", "features", "choices"]},
    "guide.tips": {"character": ["build", "classes", "abilities", "choices", "spellcasting", "equipment"],
                   "resolver": ["level", "features", "uses"]},
    "guide.summary": {"character": ["build", "classes", "abilities", "choices", "spellcasting", "equipment"],
                      "resolver": ["level", "features", "spellcasting", "uses"]},
    "v2.roleplay": {"character": ["name", "short_name", "story", "build"], "resolver": []},
    "v2.combat-modes": {"character": ["build", "classes", "abilities", "ac", "equipment"],
                        "resolver": ["level", "features"]},
    "v2.your-turn": {"character": ["build", "classes", "abilities", "choices", "spellcasting", "equipment"],
                     "resolver": ["level", "features", "spellcasting", "uses"]},
    "v2.concentration": {"character": ["build", "classes", "abilities", "spellcasting"],
                         "resolver": ["level", "spellcasting"]},
    "playbook": {"character": ["build", "classes", "abilities", "choices", "ac", "equipment", "spellcasting"],
                 "resolver": ["level", "features", "choices", "spellcasting", "uses"]},
}


def uses_playbook(task: str) -> bool:
    """D16: the guide and v2 sections are written from the playbook (cards and library texts aren't)."""
    return task.startswith(("guide.", "v2."))


def resolver_outputs(r) -> dict:
    """The resolver's outputs a task can depend on, as plain data."""
    return {
        "level": r.level,
        "features": sorted([f.level, f.rid] for f in r.features),
        "choices": sorted([c.key, c.answer] for c in r.choices if c.answer is not None),
        "spellcasting": ({**{k: v for k, v in r.spellcasting.items() if k != "slots"},
                          "slots": {str(k): v for k, v in r.spellcasting["slots"].items()},
                          "always_prepared": sorted(r.always_prepared)} if r.spellcasting else None),
        "uses": sorted([u["rid"], u["count"], u["recharge"]] for u in r.uses),
        "grants": {"skills": sorted(r.skills), "saves": sorted(r.saves), "armour": sorted(r.armour),
                   "weapons": sorted(r.weapons), "tools": sorted(r.tools), "languages": sorted(r.languages),
                   "expertise": sorted(r.expertise)},
    }


def _canonical_json(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def text_hash(blocks) -> str:
    return hashlib.sha256(dump(blocks).encode("utf-8")).hexdigest()


def rules_data(rules, rules_id):
    """A rules entry (or one of its features, or a feature's option) as data, for the inputs hash;
    None if it's gone."""
    from ..rules.check import resolve_rules_id, rules_option
    try:
        e, f = resolve_rules_id(rules, rules_id)
        o = rules_option(rules, rules_id)
    except KeyError:
        return None
    return (o or f or e).model_dump(by_alias=True, exclude_none=True, mode="json")


def inputs(task, character: dict, resolution, rules, grounded_in, playbook=None) -> dict:
    spec = TASKS.get(task, DEFAULT_TASK)
    out_r = resolver_outputs(resolution) if resolution is not None else {}
    out = {"task": task,
           "character": {k: character.get(k) for k in spec["character"]},
           "resolver": {k: out_r.get(k) for k in spec["resolver"]},
           "rules": {rid: rules_data(rules, rid) for rid in sorted(grounded_in)}}
    if playbook is not None and uses_playbook(task):        # absent without one: 3a's hashes are unchanged
        out["playbook"] = playbook
    return out


def inputs_hash(task, character, resolution, rules, grounded_in, playbook=None) -> str:
    return hashlib.sha256(_canonical_json(inputs(task, character, resolution, rules, grounded_in, playbook))
                          .encode("utf-8")).hexdigest()


def character_folder(path) -> Path | None:
    """The character folder a section file is in (the nearest parent with a character.yaml)."""
    for p in Path(path).resolve().parents:
        if (p / "character.yaml").exists():
            return p
    return None


def playbook_for(path):
    """The playbook decisions of the character a section file belongs to, or None."""
    from .playbook import body_of
    folder = character_folder(path)
    return body_of(folder) if folder is not None else None


# ---------------------------------------------------------------- reading a section file
def split(data, where):
    """(blocks, Generated or None) of a loaded section file."""
    if data is None:
        return [], None
    if isinstance(data, list):
        return data, None
    if isinstance(data, dict) and "blocks" in data and set(data) <= {"generated", "blocks"}:
        gen = data.get("generated")
        try:
            meta = Generated.model_validate(gen) if gen is not None else None
        except Exception as e:  # pydantic ValidationError
            raise ContentError(f"{where}: generated: {e}") from None
        if not isinstance(data["blocks"], list):
            raise ContentError(f"{where}: blocks: a YAML list of blocks")
        return data["blocks"], meta
    raise ContentError(f"{where}: a section file is a YAML list of blocks (or {{generated, blocks}})")


@dataclass
class SectionState:
    path: Path
    state: str               # hand-written | generated-current | stale | locked
    task: str | None = None
    prompt_drift: bool = False   # written with another prompt_version than today's (information; never regenerates)
    notes: list = None           # the reviewer's notes it was written with ({date, text}, oldest first)


def state_of(path, character: dict, resolution, rules) -> SectionState:
    blocks, meta = split(load(path).data, str(path))
    if meta is None:
        return SectionState(Path(path), "hand-written")
    drift = meta.prompt_version is not None and meta.prompt_version != current_prompt_version()
    notes = [n.model_dump() for n in meta.review_notes]
    if text_hash(blocks) != meta.text_sha256:
        return SectionState(Path(path), "locked", meta.task, drift, notes)
    pb = playbook_for(path) if uses_playbook(meta.task) else None
    if inputs_hash(meta.task, character, resolution, rules, meta.grounded_in, pb) != meta.inputs_sha256:
        return SectionState(Path(path), "stale", meta.task, drift, notes)
    return SectionState(Path(path), "generated-current", meta.task, drift, notes)


def current_prompt_version() -> str:
    from ..generation.cards import prompt_version
    return prompt_version()


def section_paths(folder) -> list[Path]:
    """Every section and slot file of a character folder (v2/, guide/, their slots/)."""
    folder = Path(folder)
    out = []
    for doc in ("v2", "guide"):
        for sub in (folder / doc, folder / doc / "slots"):
            if sub.is_dir():
                out += sorted(p for p in sub.glob("*.yaml") if p.name != "_doc.yaml")
    return out


def status(folder, character: dict, resolution, rules) -> list[SectionState]:
    """Every section's state, and the playbook's (D16) first if the folder has one."""
    from .playbook import path_of, state_of as playbook_state
    pb = path_of(folder)
    head = [playbook_state(pb, character, resolution, rules)] if pb.exists() else []
    return head + [state_of(p, character, resolution, rules) for p in section_paths(folder)]


# ---------------------------------------------------------------- writing
class LockedError(ContentError):
    """A section that a person wrote or edited: not overwritten without force."""


def stamp(blocks, by, task, grounded_in, character, resolution, rules, playbook=None) -> dict:
    """A section file's data with its `generated` metadata (3b's writer; the tests' helper).
    `playbook`: the decisions it was written from (D16), for a guide.* / v2.* task."""
    return {"generated": {"by": by, "task": task, "grounded_in": sorted(grounded_in),
                          "inputs_sha256": inputs_hash(task, character, resolution, rules, grounded_in, playbook),
                          "text_sha256": text_hash(blocks)},
            "blocks": blocks}


def write_generated(path, data, character, resolution, rules, force=False):
    """Write a generated section, unless the file there is hand-written or locked (force: write
    anyway). Returns the previous state, or None for a new file."""
    path = Path(path)
    prev = None
    if path.exists():
        prev = state_of(path, character, resolution, rules)
        if prev.state in ("hand-written", "locked") and not force:
            raise LockedError(f"{path}: {prev.state}; not overwritten (hand edits win: pass --force to replace it)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump(data).encode("utf-8"))
    return prev
