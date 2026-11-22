"""`dnd-doc-builder characters ...`: schema | resolve | choices | new | level-up (Phase 3a)."""
from __future__ import annotations

import sys


def _write(text, out):
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {out}")
    else:
        sys.stdout.write(text)


def cmd_characters(a):
    if a.characters_command == "schema":
        from ..schema import character_schema_text
        _write(character_schema_text(), a.out)
        return 0
    raise SystemExit(f"unknown characters command {a.characters_command!r}")


def add_parsers(sub):
    p = sub.add_parser("characters", help="characters from rules: schema | resolve | choices | new | level-up")
    csub = p.add_subparsers(dest="characters_command", required=True)
    sp = csub.add_parser("schema", help="write character.yaml's JSON Schema")
    sp.add_argument("--out", help="output file (default: print it)")
    p.set_defaults(func=cmd_characters)
    return csub
