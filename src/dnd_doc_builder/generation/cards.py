"""T1: library cards written by Claude (`claude card`).

A card is the mapper's card (name, rules_id, src, min_level, uses from the rules data; text and tip
from Claude) plus

    verified: generated
    generated: {by, task: card, grounded_in, inputs_sha256, text_sha256, prompt_version}

`inputs_sha256` is 3a's (task `card`: the grounded_in entries only); `text_sha256` covers the card
without its `generated`; `prompt_version` names the style guide's version and a hash of everything
else the model is told (task files, output contract, validators, slots), so tuning a prompt never
marks a card stale. check-library must pass before a card is written: a failure fails the attempt
(it's sent back like a validator message). SRD cards go to the committed library
(src/dnd_doc_builder/library/features/<owner>.yaml); cards of private sources to the private library
(<resources>/private/library/features/). Without --write a card goes to .cache/generation/cards/.
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from ..content_yaml import dump, load
from ..paths import REPO_DIR, resources_dir
from . import mapper as M
from .pack import SLOTS, STATIC, STYLE, style_version
from .validators import Message

LIBRARY = Path(__file__).resolve().parents[1] / "library"          # the committed library (SRD cards)
CACHE = REPO_DIR / ".cache" / "generation" / "cards"
HEADER = ("# Library cards for SRD 5.2.1 rules entries, written by `dnd-doc-builder claude card` (Phase 3b).\n"
          "# The card text is ours, grounded in the SRD 5.2.1 rules data (CC-BY-4.0); see LICENSE-SRD.\n")
GUIDE_HEADER = ("# A library guide section for an SRD 5.2.1 rules entry, written by `dnd-doc-builder claude "
                "library-guide` (Phase 3b).\n# The text is ours, grounded in the SRD 5.2.1 rules data (CC-BY-4.0); see "
                "LICENSE-SRD.\n")
PRIVATE_HEADER = "# Private library cards, written by `dnd-doc-builder claude card` (Phase 3b). Never committed.\n"


def private_library() -> Path:
    return resources_dir() / "private" / "library"


def prompt_version() -> str:
    """`style-<n>+<hash>`: the style guide's version and a hash of every other prompt file."""
    h = hashlib.sha256()
    for p in [*sorted(STATIC.glob("*.md")), SLOTS, STYLE]:
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return f"style-{style_version()}+{h.hexdigest()[:12]}"


def owner_file(rules, rules_id: str) -> str:
    from ..rules.check import resolve_rules_id
    e, _ = resolve_rules_id(rules, rules_id)
    return f"{e.id}.yaml"


def stamp(card: dict, rules, grounded_in, model: str, notes=None, task: str = "card",
          request_sha256: str | None = None) -> dict:
    """A card (or library guide section, task library-guide) with its stamp. The reviewer's notes
    (notes.py) are recorded as review_notes, outside inputs_sha256."""
    from ..characters.sections import inputs_hash, text_hash
    body = {k: v for k, v in card.items() if k not in ("generated", "verified")}
    ids = sorted(set(grounded_in) | {card["rules_id"]})
    return {**body, "verified": "generated",
            "generated": {"by": model, "task": task, "grounded_in": ids,
                          "inputs_sha256": inputs_hash(task, {}, None, rules, ids),
                          "text_sha256": text_hash(body), "prompt_version": prompt_version(),
                          **({"review_notes": list(notes)} if notes else {}),
                          **({"request_sha256": request_sha256} if request_sha256 else {})}}


def library_section_check(rules, rules_id: str):
    """A validators.Context.card_check for library guide sections: the file loads as the base
    guide's include expects (blocks.LibrarySection, every block a guide block)."""
    from .. import blocks as B
    from ..content_yaml import ContentError

    def check(out):
        data = M.to_library_section(out, rules, rules_id)
        try:
            sec = B.parse_doc(data, B.LibrarySection, "library section")
            for i, b in enumerate(sec.blocks):
                B.parse_block(b, B.GUIDE_BLOCKS, f"blocks[{i}]")
        except ContentError as e:
            return [Message("V4", "library section", "doesn't load", str(e))]
        return []
    return check


def refuse_live_library_write(mode: str, dest: Path, write: bool) -> None:
    """3c: a text written into the committed library must replay from its stored request (the replay tests
    and `claude status` read it), and only --mode record saves one. So `--write` there in live mode is
    refused before any call; the private library takes any mode."""
    from ..paths import _under
    from .client import GenerationError
    if write and mode == "live" and _under(Path(dest).resolve(), LIBRARY):
        raise GenerationError(f"{dest}: --write into the committed library needs --mode record (a live run saves "
                              f"no replay, and every committed card replays from its stored request)")


def guide_destination(rules_id: str, shareable: bool, write: bool) -> Path:
    name = rules_id.split(":")[2]
    if not write:
        return CACHE.parent / "guide" / f"{rules_id.replace(':', '_')}.yaml"
    return (LIBRARY if shareable else private_library()) / "guide" / f"{name}.yaml"


def check_library_card(card: dict, rules_id: str, private=(), campaign=None) -> list[str]:
    """check-library's line for this card alone (in a scratch library), or the problem."""
    from ..rules.check import check_library
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "features").mkdir()
        (Path(d) / "features" / "card.yaml").write_bytes(dump({"features": [card]}).encode("utf-8"))
        lines = check_library(d, private=private, campaign=campaign)
    mine = [x for x in lines[:-1]]
    return [x for x in mine if not x.rstrip().endswith(("matches", "matches (rules_id)"))]


def campaign_of(rules):
    """The campaign folder of the rules' campaign layer (3c: a campaign boon's card is checked with it)."""
    return next((layer.path.parent for layer in rules.layers if layer.name == "campaign"), None)


def card_check(rules, rules_id: str, private=()):
    """A validators.Context.card_check: check-library on the mapped card."""
    def check(out):
        card = M.to_card(out, rules, rules_id)
        bad = check_library_card(card, rules_id, private, campaign_of(rules))
        return [Message("V4", "card", "check-library", x) for x in bad]
    return check


def is_spell(rules_id: str) -> bool:
    return rules_id.split(":")[1:2] == ["spell"] and "/" not in rules_id


def is_feat(rules_id: str) -> bool:
    return rules_id.split(":")[1:2] == ["feat"] and "/" not in rules_id


def destination(rules_id: str, shareable: bool, rules, write: bool) -> Path:
    """Where a card goes: a spell to spells.yaml, a feat to features/feats.yaml (as Elias's library
    files them), a feature or option to features/<owner>.yaml; without --write, .cache."""
    if not write:
        return CACHE / f"{rules_id.replace(':', '_').replace('/', '_')}.yaml"
    base = LIBRARY if shareable else private_library()
    if is_spell(rules_id):
        return base / "spells.yaml"
    if is_feat(rules_id):
        return base / "features" / "feats.yaml"
    return base / "features" / owner_file(rules, rules_id)


SPELL_HEADER = ("# Spell cards for SRD 5.2.1 spells, written by `dnd-doc-builder claude cards` (Phase 3c).\n"
                "# Level, school, casting time, range, duration and components come from the SRD 5.2.1 rules data;\n"
                "# the description is ours, grounded in it (CC-BY-4.0); see LICENSE-SRD.\n")
PRIVATE_SPELL_HEADER = "# Private spell cards, written by `dnd-doc-builder claude cards` (Phase 3c). Never committed.\n"


def write_spell_card(path: Path, card: dict, shareable: bool) -> None:
    """Put `card` into a spells file, replacing the card with the same rules_id; by level, then name."""
    path = Path(path)
    data = load(path).data if path.exists() else None
    data = data or {"spells": []}
    cards = [c for c in data.get("spells") or [] if c.get("rules_id") != card["rules_id"]] + [card]
    cards.sort(key=lambda c: (c.get("level", 0), c.get("name", "")))
    data["spells"] = cards
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump(data, SPELL_HEADER if shareable else PRIVATE_SPELL_HEADER).encode("utf-8"))


def check_library_spell(card: dict, private=()) -> list[str]:
    """check-library's line for this spell card alone (in a scratch library), or the problem."""
    from ..rules.check import check_library
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "spells.yaml").write_bytes(dump({"spells": [card]}).encode("utf-8"))
        lines = check_library(d, private=private)
    return [x for x in lines[:-1] if not x.rstrip().endswith("matches")]


def spell_card_check(rules, rules_id: str, private=()):
    """A validators.Context.card_check for spell cards: check-library on the mapped card, and the
    scaling part (a tip) exactly when the entry has one."""
    from ..rules.check import resolve_rules_id
    e, _ = resolve_rules_id(rules, rules_id)

    def check(out):
        card = M.to_spell_card(out, rules, rules_id)
        msgs = [Message("V4", "card", "check-library", x) for x in check_library_spell(card, private)]
        has_tip = any(b.kind == "tip" for b in out.blocks)
        if M.spell_has_higher(e) and not has_tip:
            msgs.append(Message("V4", "blocks", "no tip", "the spell scales (its higher-level or cantrip upgrade "
                                                         "text): say how, in one tip block"))
        if has_tip and not M.spell_has_higher(e):
            msgs.append(Message("V4", "blocks", "a tip", "the spell doesn't scale: leave the tip out"))
        return msgs
    return check


def missing_cards(subject, extra_libraries=()) -> tuple[list[str], list[str]]:
    """Every "card missing" placeholder of a draft build of the character (the v2 and guide stories,
    no PDF): (rules_ids, other placeholders, such as a spell the rules data can't name)."""
    import os
    from .. import content_render
    from ..characters.layouts import context_for, uses_base
    from ..common import Character
    from ..rules.loader import load_rules
    folder = Path(subject.folder)
    if not uses_base(folder):
        raise SystemExit(f"{folder.name}: not a base-layout character (cards are found from its base layouts)")
    libs = [*subject.library_dirs, *[x for x in extra_libraries if x not in subject.library_dirs]]
    ch = Character(folder, library_dirs=libs, campaign_dirs=subject.campaign_dirs)
    rules = load_rules(private=subject.private, campaign=ch.campaign_folder(), character=folder)
    ctx = context_for(ch, rules, draft=True)
    for d in ("v2", "guide"):
        if os.path.isdir(folder / d):
            content_render.stories_only(ch, str(folder / d), d)
    ids, other = [], []
    for m in ctx.missing:
        if m.startswith("card missing: ") and ":" in m[len("card missing: "):]:
            rid = m[len("card missing: "):]
            if rid not in ids:
                ids.append(rid)
        elif m.startswith("card missing"):
            other.append(m)
    return ids, other


def write_card(path: Path, card: dict, order: list, shareable: bool, source: str) -> None:
    """Put `card` into a features file, replacing the card with the same rules_id; cards in `order`'s
    order (the owner's rules_ids, by level), the others after them."""
    path = Path(path)
    data = load(path).data if path.exists() else None
    data = data or {"source": source, "features": []}
    cards = [c for c in data.get("features") or [] if c.get("rules_id") != card["rules_id"]] + [card]
    rank = {rid: i for i, rid in enumerate(order)}
    cards.sort(key=lambda c: (rank.get(c.get("rules_id"), len(rank)), c.get("name", "")))
    data["features"] = cards
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump(data, HEADER if shareable else PRIVATE_HEADER).encode("utf-8"))


def owner_order(rules, rules_id: str) -> tuple[str, list]:
    """(the owner's name, every feature / option rules_id of the owner in level order)."""
    from ..rules.check import resolve_rules_id
    from .pack import _rid
    e, _ = resolve_rules_id(rules, rules_id)
    out = []
    feats = list(getattr(e, "features", []) or []) + list(getattr(e, "traits", []) or [])
    lists = {}
    for f in sorted(feats, key=lambda f: (getattr(f, "level", 0), feats.index(f))):
        out.append(f"{_rid(e)}/{f.id}")
        for ch in getattr(f, "choices", []) or []:
            out += [f"{_rid(e)}/{f.id}/{o.id}" for o in ch.options]
            if ch.from_options:
                lists[ch.from_options] = f.id
        for o in getattr(e, "options", []) or []:
            if lists.get(o.list) == f.id:
                out.append(f"{_rid(e)}/{f.id}/{o.id}")
    return e.name, out
