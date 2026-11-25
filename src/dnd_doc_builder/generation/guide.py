"""T2: a character's generated sections (`claude guide <slug>`).

It fills the base guide's named slots and v2's roleplay slot (guide/slots/<x>.yaml, v2/slots/<x>.yaml)
and writes the per-character v2 sections (v2/combat-modes.yaml, your-turn.yaml, concentration.yaml),
each added to v2/_doc.yaml with `add:` after its base section (`extends: base`). Writing follows D7
(characters.sections.write_generated): hand-written files are never touched; a locked one (edited by
hand since it was written) only with --force, which also asks y/N; stale and current generated ones
are rewritten. Each section is checked by V1-V6 (V5: a draft build with it in place; V6: the claim
check). Without --write the files go to .cache/generation/<slug>/ and the folder isn't changed.
"""
from __future__ import annotations

from pathlib import Path

from ..content_yaml import dump, load
from ..paths import REPO_DIR
from . import mapper as M

CACHE = REPO_DIR / ".cache" / "generation"
GUIDE_SLOTS = ("guide.intro", "guide.glance", "guide.combat", "guide.outside-combat", "guide.spells",
               "guide.build-paths", "guide.tips", "guide.summary")
V2_SECTIONS = ("v2.combat-modes", "v2.your-turn", "v2.concentration")


def slots_for(subject, ch) -> list[str]:
    """The slots `claude guide` writes for a character: every guide slot, v2 roleplay for a fixture
    (a real character's roleplay is the player's own text: only with --section), and the v2 sections
    (concentration only for a caster with a concentration spell)."""
    out = list(GUIDE_SLOTS) + (["v2.roleplay"] if subject.fixture else []) + ["v2.combat-modes", "v2.your-turn"]
    if has_concentration(subject):
        out.append("v2.concentration")
    return out


def has_concentration(subject) -> bool:
    from . import pack as P
    *_, (d, c, rules, r, ch) = P.character_layer(subject)
    return bool([s for s in P._spell_ids(c, rules) if (e := P._entry(rules, s)) is not None and e.duration.concentration])


def path_of(folder: Path, slot: str, spec: dict) -> Path:
    doc, name = slot.split(".", 1)
    if spec.get("title"):                                   # an own v2 section
        return folder / doc / f"{spec['section']}.yaml"
    return folder / doc / "slots" / f"{name}.yaml"


def write(folder: Path, slot: str, spec: dict, data: dict, character, resolution, rules, force: bool) -> str:
    """Write one generated section (D7) and, for an own v2 section, its _doc.yaml entry. Returns the
    previous state (new, hand-written, locked, stale, generated-current)."""
    from ..characters.sections import write_generated
    path = path_of(folder, slot, spec)
    refuse_hand_written(path, character, resolution, rules)
    prev = write_generated(path, data, character, resolution, rules, force=force)
    if spec.get("title"):
        dp = folder / spec["doc"] / "_doc.yaml"
        d = load(dp).data
        adds = list(d.get("add") or [])
        mine = {"file": path.name, "after": spec["after"]}
        at = next((i for i, a in enumerate(adds) if a.get("file") == path.name), None)
        # after another own section that isn't added yet: after its own anchor, in order
        names = [a["file"][:-5] for a in adds]
        if spec["after"] not in names and spec["after"] not in base_sections(spec["doc"]):
            mine["after"] = "end"
        if at is None:
            adds.append(mine)                           # new: at the end
        else:
            adds[at] = mine                             # rewritten: keeps its place (others may follow it)
        d["add"] = adds
        dp.write_bytes(dump(d).encode("utf-8"))
    return prev.state if prev else "new"


def state(path: Path, character, resolution, rules) -> str:
    from ..characters.sections import state_of
    return state_of(path, character, resolution, rules).state if path.exists() else "new"


def refuse_hand_written(path: Path, character, resolution, rules):
    from ..characters.sections import LockedError
    if state(path, character, resolution, rules) == "hand-written":
        raise LockedError(f"{path}: hand-written; never replaced (D7), not even with --force")


def base_sections(doc: str) -> list[str]:
    from ..characters.layouts import BASE, DOC_FILE
    return [Path(x).stem for x in load(BASE / doc / DOC_FILE).data["sections"]]


def stamped(out, spec, slot, subject, g, note, model):
    """The section file's data: its blocks with `generated` (3a's stamp plus prompt_version,
    review_note and request_sha256); inputs_sha256 covers the playbook it was written from (D16)."""
    from ..characters.resolve import resolve
    from ..characters.models import CharacterFile
    from ..characters.sections import TASKS, stamp
    from . import pack as P
    from .cards import prompt_version
    *_, (d, c, rules, r, ch) = P.character_layer(subject)
    blocks = M.to_section(out, spec)
    task = slot if slot in TASKS else slot
    data = stamp(blocks, model, task, out.grounded_in, d, resolve(c, rules, check_fields=False), rules,
                 playbook=P.playbook_body(subject))
    data["generated"]["prompt_version"] = prompt_version()
    if note:                                    # the reviewer's notes, oldest first (notes.py)
        data["generated"]["review_notes"] = list(note)
    data["generated"]["request_sha256"] = g.result.key
    return data, d, resolve(c, rules, check_fields=False), rules
