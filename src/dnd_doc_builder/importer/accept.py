"""`characters import <slug> --accept`: the signed-off candidate becomes the character's folder (D4).

It refuses unless:
- corrections.yaml is signed off (`signed_off: {by, date}`);
- every row the review sheet flags unresolved id, unverified quote, low confidence or conflict has a
  correction or an accept (open choices and pending rulings may stay: D21 draft items);
- the candidate validates as character.yaml (the model docs/character.schema.json is generated from);
- the character's folder has no character.yaml yet (D7: a hand-edited folder is never overwritten).

It writes character.yaml and the base layout files (v2/, guide/, official.yaml) into
<resources>/content-1b/characters/<slug>/, and accepted.yaml (date, sign-off, sha256) next to the
candidate in .cache/import/<slug>/. Nothing else.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

from ..content_yaml import dump, load
from ..paths import guard_write, resources_dir
from .review import BLOCKING, load_corrections

HEADER = ("# Imported by `dnd-doc-builder characters import` from the player's documents and accepted after the\n"
          "# owner's field-by-field sign-off (.cache/import/<slug>/review.md). Every number is derived. Edit it by\n"
          "# hand, or level up with `dnd-doc-builder characters level-up`.")


class AcceptRefused(RuntimeError):
    pass


def character_folder(slug: str) -> Path:
    return resources_dir() / "content-1b" / "characters" / slug


def blocking_rows(import_folder) -> list[dict]:
    """The flagged rows with neither a correction nor an accept."""
    rows = (load(Path(import_folder) / "provenance.yaml").data or {}).get("rows") or []
    return [r for r in rows if any(f in BLOCKING for f in r.get("flags") or []) and not r.get("correction")]


def accept(slug: str, import_folder, dest=None, log=print) -> Path:
    from ..characters.layouts import write_base_layout_files
    from ..characters.models import CharacterFile
    src = Path(import_folder)
    corr = load_corrections(src)
    sign = corr.get("signed_off") or {}
    if not (sign.get("by") and sign.get("date")):
        raise AcceptRefused(f"{src / 'corrections.yaml'}: not signed off (signed_off: {{by, date}})")
    left = blocking_rows(src)
    if left:
        raise AcceptRefused("these flagged rows have no correction or accept: "
                            + "; ".join(f"{r['path']} ({', '.join(r['flags'])})" for r in left))
    cand = load(src / "candidate.yaml").data
    CharacterFile.model_validate(cand)                 # raises on anything character.yaml can't hold
    dest = Path(dest) if dest is not None else character_folder(slug)
    guard_write(dest / "character.yaml", dest, real=True)
    if (dest / "character.yaml").exists():
        raise AcceptRefused(f"{dest / 'character.yaml'} exists: an accepted (or hand-edited) character is never "
                            "overwritten (D7); edit it by hand, or move it away first")
    dest.mkdir(parents=True, exist_ok=True)
    text = dump(cand, HEADER.replace("<slug>", slug))
    (dest / "character.yaml").write_bytes(text.encode("utf-8"))
    write_base_layout_files(dest, cand)
    rec = {"slug": slug, "accepted": dt.date.today().isoformat(), "signed_off": sign, "folder": str(dest),
           "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    (src / "accepted.yaml").write_bytes(dump(rec).encode("utf-8"))
    log(f"accepted {slug}: {dest} (character.yaml, v2/, guide/, official.yaml)")
    return dest
