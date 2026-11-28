"""D21, the playbook gate (Phase 3c step 7): what a character's playbook and sections wait for.

Missing outside items are recorded, never guessed (D21), and the playbook and the sections are written
from what is settled. Before `claude playbook` or `claude guide` sends anything, `waits()` lists:

  - ruling       a pending `rulings` entry. `blocks: playbook` (the default) holds the playbook, the
                 sections and the non-draft builds; `blocks: build` only the non-draft builds (a ruling
                 that explains how a stored value came about, or a number the playbook doesn't plan on:
                 the gating refinement)
  - memory       a rules entry the character's pack uses that is still `verified: memory` (a stub from
                 memory, not checked against its book or document)
  - story        story.status: proposed (D19: no playbook from a proposed story)
  - play_intent  play_intent.status: proposed (D19: the player confirms it first)

A proposed pick is recorded as a pending ruling (by: player or dm), so it gates as a ruling.
`claude ready <slug>` prints the list (no call); the commands refuse while anything holds the playbook.
"""
from __future__ import annotations

from dataclasses import dataclass

PLAYBOOK, BUILD = "playbook", "build"


@dataclass(frozen=True)
class Wait:
    what: str          # ruling | memory | story | play_intent
    about: str         # the rules_id, choice key or field
    text: str
    blocks: str        # playbook | build

    def line(self) -> str:
        return f"[{self.what}] {self.about}: {self.text}"


def _entry(rules, rid: str):
    """The rules entry a pack id names (a feature id names its entry: book:subclass:drake/companion)."""
    parts = rid.split("/", 1)[0].split(":")
    if len(parts) != 3:
        return None
    src, kind, id_ = parts
    e = rules.get(kind, id_)
    return e if e is not None and e.source == src else None


def memory_entries(rules, rules_ids) -> list:
    """The `verified: memory` entries among a pack's rules ids, each once, in id order."""
    seen, out = set(), []
    for rid in sorted(rules_ids):
        e = _entry(rules, rid)
        if e is None or getattr(e, "verified", None) != "memory":
            continue
        key = f"{e.source}:{e.kind}:{e.id}"
        if key not in seen:
            seen.add(key)
            out.append((key, e))
    return out


def waits(subject) -> list[Wait]:
    """Everything a character's playbook, sections or non-draft builds wait for (D21, D19). No call."""
    from . import pack as P
    pk = P.character_pack(subject, "playbook")
    *_, (d, c, rules, r, ch) = P.character_layer(subject, with_playbook=False)
    out = []
    for x in c.rulings:
        if x.status == "pending":
            out.append(Wait("ruling", x.about, f"asked of {x.by}{' on ' + x.date if x.date else ''}: {x.text}",
                            x.blocks))
    for key, e in memory_entries(rules, pk.rules_ids):
        where = getattr(e, "ref", None) or (f"{e.source} p. {e.page}" if getattr(e, "page", None) else e.source)
        out.append(Wait("memory", key, f"{e.name} is verified: memory: check it against {where}", PLAYBOOK))
    story = d.get("story") if isinstance(d.get("story"), dict) else None
    if story and story.get("status") == "proposed":
        out.append(Wait("story", "story", "proposed: the player confirms it (status: approved)", PLAYBOOK))
    if c.play_intent is not None and c.play_intent.status == "proposed":
        out.append(Wait("play_intent", "play_intent", "proposed: the player confirms it (status: approved)", PLAYBOOK))
    return out


def playbook_waits(subject) -> list[Wait]:
    return [w for w in waits(subject) if w.blocks == PLAYBOOK]


def refuse_unless_ready(subject, what: str) -> None:
    """Raise before any call while anything holds the playbook and the sections (D21)."""
    from .client import GenerationError
    held = playbook_waits(subject)
    if held:
        raise GenerationError(f"{subject.slug}: {len(held)} item(s) hold the {what} (D21, D19; "
                              f"`claude ready {subject.slug}` lists them): " + "; ".join(w.line() for w in held))


def report(subject) -> tuple[list[str], bool]:
    """`claude ready`: (lines, ready for the playbook)."""
    ws = waits(subject)
    pb = [w for w in ws if w.blocks == PLAYBOOK]
    builds = [w for w in ws if w.what == "ruling"]
    lines = [f"{subject.slug}: the playbook and sections wait for {len(pb)} item(s)" + (":" if pb else "")]
    lines += [f"  {w.line()}" for w in pb]
    only = [w for w in builds if w.blocks == BUILD]
    lines.append(f"non-draft builds also wait for {len(only)} ruling(s) that don't hold the playbook"
                 + (":" if only else ""))
    lines += [f"  {w.line()}" for w in only]
    lines.append("draft builds: allowed" + (f" ({len(builds)} ruling(s) pending)" if builds else ""))
    return lines, not pb
