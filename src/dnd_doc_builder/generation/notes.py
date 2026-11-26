"""Reviewer's notes that build up (step 12d). Every generated text (section, playbook, card, library
guide section) keeps `generated.review_notes`, a list of {date, text}, oldest first. `--note TEXT`
(repeatable) adds to it, `--drop-note N` removes the Nth (1-based, before the new ones are added),
`--clear-notes` empties it; every regeneration sends all of them in the section layer, so a ruling
holds until the reviewer drops it. Notes are outside inputs_sha256 and text_sha256.

The old single `review_note` (before step 12d) is read as a one-note list (`existing`); every committed
and private file was migrated in step 12d, each note dated from its accepted call's replay.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path


def today() -> str:
    return dt.date.today().isoformat()


def existing(gen: dict | None) -> list[dict]:
    """The notes of a `generated` mapping (the pre-12d `review_note` as a one-note list, undated)."""
    if not gen:
        return []
    if gen.get("review_notes"):
        return [dict(n) for n in gen["review_notes"]]
    if gen.get("review_note"):
        return [{"date": "", "text": gen["review_note"]}]
    return []


def update(prev: list[dict], add=(), clear: bool = False, drop=()) -> list[dict]:
    """The list after one command: cleared, then the dropped ones (1-based) removed, then `add` appended."""
    notes = [] if clear else list(prev)
    bad = [n for n in drop if not 1 <= n <= len(notes)]
    if bad:
        raise ValueError(f"--drop-note {bad[0]}: there are {len(notes)} note(s)")
    notes = [n for i, n in enumerate(notes, 1) if i not in set(drop)]
    return notes + [{"date": today(), "text": t.strip()} for t in add if t and t.strip()]


def section_text(notes: list[dict]) -> str:
    """The section layer's lines for the notes (empty without notes)."""
    if not notes:
        return ""
    lines = ["Reviewer's notes on earlier versions, oldest first. Every one still holds: follow all of them."]
    lines += [f"{i}. {n['text']}" for i, n in enumerate(notes, 1)]
    return "\n".join(lines) + "\n"


def put(gen: dict, notes: list[dict]) -> dict:
    """`generated` with the notes list (and no legacy review_note)."""
    gen.pop("review_note", None)
    gen.pop("review_notes", None)
    if notes:
        gen["review_notes"] = notes
    return gen


def of_file(path, rules_id: str | None = None) -> list[dict]:
    """The notes stored in a generated file: a section or playbook file, a library guide section, or
    (with rules_id) one card of a features file. [] if the file isn't there or isn't generated."""
    from ..content_yaml import load
    p = Path(path)
    if not p.exists():
        return []
    data = load(p).data
    if not isinstance(data, dict):
        return []
    for key in ("features", "spells"):                 # one card of a features or spells file
        if rules_id is not None and key in data:
            card = next((c for c in data.get(key) or [] if c.get("rules_id") == rules_id), None)
            return existing((card or {}).get("generated"))
    return existing(data.get("generated"))


def args(a) -> dict:
    """The notes arguments of a command (argparse namespace)."""
    return {"add": a.note or [], "clear": a.clear_notes, "drop": a.drop_note or []}


def add_arguments(p):
    p.add_argument("--note", action="append", metavar="TEXT",
                   help="add a reviewer's note (repeatable); every earlier note is sent too (generated.review_notes)")
    p.add_argument("--drop-note", action="append", type=int, metavar="N", help="remove the Nth earlier note (1-based)")
    p.add_argument("--clear-notes", action="store_true", help="start the notes list again")
