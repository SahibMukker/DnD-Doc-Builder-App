"""`dnd-doc-builder characters ...`: schema | resolve | choices | new | level-up, and
`dnd-doc-builder content status` (Phase 3a).

A character is named by its folder, or by its slug in a `--characters` folder. `--private` with
no folder means the resources folder's private/rules/; `--campaign NAME` (or the character's own
`campaign:`) is looked up in the `--campaigns` folders, and its rules/ folder is the campaign layer.
"""
from __future__ import annotations

import sys
from pathlib import Path

from ..paths import resources_dir


def _write(text, out):
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {out}")
    else:
        sys.stdout.write(text)


def find_character(slug, characters=()) -> Path:
    p = Path(slug)
    if (p / "character.yaml").exists():
        return p
    for base in characters:
        if (Path(base) / slug / "character.yaml").exists():
            return Path(base) / slug
    raise SystemExit(f"no character {slug!r} (a folder with character.yaml, or a slug in --characters)")


def campaign_folder(name, campaigns=()):
    if not name:
        return None
    if (Path(name) / "campaign.yaml").exists():
        return Path(name)
    for base in campaigns:
        if (Path(base) / name / "campaign.yaml").exists():
            return Path(base) / name
    raise SystemExit(f"no campaign {name!r} in --campaigns {', '.join(map(str, campaigns)) or '(none given)'}")


def load_for(a, folder):
    """(CharacterFile, rules) for a character folder and the command's layer options."""
    from ..content_yaml import load
    from ..rules.loader import load_rules
    from .models import CharacterFile
    c = CharacterFile.model_validate(load(folder / "character.yaml").data)
    camp = campaign_folder(a.campaign or c.campaign, a.campaigns) if (a.campaign or a.campaigns) else None
    rules = load_rules(private=a.private, campaign=camp, character=folder)
    return c, rules


def cmd_characters(a):
    from ..content_yaml import dump
    if a.characters_command == "schema":
        from ..schema import character_schema_text
        _write(character_schema_text(), a.out)
        return 0
    if a.characters_command in ("resolve", "choices"):
        from .resolve import ResolveError, choices_lines, resolve, text_lines, to_data
        folder = find_character(a.character, a.characters)
        c, rules = load_for(a, folder)
        try:
            r = resolve(c, rules, level=a.level)
        except ResolveError as e:
            print(f"error: {e}")
            return 1
        if a.characters_command == "choices":
            print("\n".join(choices_lines(r)))
            return 0
        if a.format == "yaml":
            sys.stdout.write(dump(to_data(r)))
        else:
            print("\n".join(text_lines(r, c.name)))
        return 1 if r.conflicts else 0
    if a.characters_command == "new":
        from .create import cmd_new
        return cmd_new(a)
    if a.characters_command == "level-up":
        from .levelup import cmd_level_up
        return cmd_level_up(a)
    raise SystemExit(f"unknown characters command {a.characters_command!r}")


def _layer_args(p):
    p.add_argument("--characters", action="append", default=[], metavar="DIR",
                   help="a folder of character folders, to name a character by slug (repeatable)")
    p.add_argument("--private", action="append", default=[], nargs="?", metavar="DIR",
                   const=str(resources_dir() / "private" / "rules"),
                   help="a private rules folder (repeatable; no DIR: the resources folder's private/rules)")
    p.add_argument("--campaigns", action="append", default=[], metavar="DIR",
                   help="a folder holding <campaign>/campaign.yaml (repeatable)")
    p.add_argument("--campaign", metavar="NAME", help="the campaign (default: the character's campaign:)")


def add_parsers(sub):
    p = sub.add_parser("characters", help="characters from rules: schema | resolve | choices | new | level-up")
    csub = p.add_subparsers(dest="characters_command", required=True)
    sp = csub.add_parser("schema", help="write character.yaml's JSON Schema")
    sp.add_argument("--out", help="output file (default: print it)")
    sp = csub.add_parser("resolve", help="features, grants, spellcasting, open choices and conflicts")
    sp.add_argument("character", help="a character folder, or a slug in --characters")
    _layer_args(sp)
    sp.add_argument("--level", type=int, help="resolve at another level (default: the character's)")
    sp.add_argument("--format", choices=("text", "yaml"), default="text")
    sp = csub.add_parser("choices", help="the whole choice catalogue (answered and open)")
    sp.add_argument("character")
    _layer_args(sp)
    sp.add_argument("--level", type=int, help="the catalogue at another level (default: the character's)")
    sp = csub.add_parser("new", help="create a character folder from an answers file")
    sp.add_argument("slug")
    sp.add_argument("--answers", required=True, help="the answers file (YAML)")
    sp.add_argument("--out", default=".", help="the folder to create <slug>/ in (default: current folder)")
    _layer_args(sp)
    sp = csub.add_parser("import", help="read a character's existing PDFs into a candidate and a review sheet (3c)")
    sp.add_argument("slug")
    sp.add_argument("--plan", help="the import plan (YAML: files, readers, pages per area, notes)")
    sp.add_argument("--accept", action="store_true",
                    help="copy the signed-off candidate into content-1b/characters/<slug>/ (D4; nothing is sent)")
    sp.add_argument("--mode", choices=("live", "record", "replay"), default=None,
                    help="live (default), record, or replay (the recorded replies: no new calls)")
    sp.add_argument("--cap", type=float, default=None, metavar="USD")
    sp.add_argument("--areas", type=int, nargs="+", metavar="N",
                    help="call only these areas (with --mode live or record); replay the others")
    sp.set_defaults(func=cmd_import)
    sp = csub.add_parser("level-up", help="plan (and with --apply, make) a level-up: diff + confirm")
    sp.add_argument("character")
    sp.add_argument("--to", type=int, required=True, dest="to_level")
    sp.add_argument("--answers", help="answers for the new choices (YAML)")
    sp.add_argument("--apply", action="store_true", help="write the change (needs every new choice answered)")
    sp.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    sp.add_argument("--force", action="store_true", help="also rewrite locked sections")
    _layer_args(sp)
    p.set_defaults(func=cmd_characters)

    p = sub.add_parser("content", help="a character's sections: status (hand-written / generated-current / stale / locked)")
    ssub = p.add_subparsers(dest="content_command", required=True)
    sp = ssub.add_parser("status", help="each section and slot file's state")
    sp.add_argument("character", help="a character folder, or a slug in --characters")
    sp.add_argument("--notes", action="store_true", help="also show each generated text's reviewer's notes")
    _layer_args(sp)
    p.set_defaults(func=cmd_content)
    return csub


def cmd_content(a):
    from .resolve import resolve
    from .sections import status
    folder = find_character(a.character, a.characters)
    c, rules = load_for(a, folder)
    r = resolve(c, rules, check_fields=False)
    from ..content_yaml import load
    rows = status(folder, load(folder / "character.yaml").data, r, rules)    # the inputs: character.yaml as written
    width = max([len(str(x.path.relative_to(folder))) for x in rows] + [10])
    for x in rows:
        print(f"{str(x.path.relative_to(folder)).replace(chr(92), '/'):<{width}}  {x.state}"
              + (f"  ({x.task})" if x.task else "") + ("  prompt drift" if x.prompt_drift else ""))
        if getattr(a, "notes", False):
            for i, n in enumerate(x.notes or [], 1):
                print(f"    note {i} [{n['date']}]: {n['text']}")
    counts = {}
    for x in rows:
        counts[x.state] = counts.get(x.state, 0) + 1
    print(", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "no section files")
    return 0


def cmd_import(a):
    """`characters import <slug> --plan FILE`: the candidate, provenance, gate log and review sheet in
    .cache/import/<slug>/; nothing else is written (D4)."""
    from ..generation.client import CapExceeded, Client, GenerationError
    from ..generation.consent import ConsentError
    from ..importer.run import OUT, run_import
    if a.accept:
        from ..importer.accept import AcceptRefused, accept
        try:
            accept(a.slug, OUT / a.slug)
        except (AcceptRefused, ValueError) as e:
            print(f"error: {e}")
            return 1
        return 0
    if not a.plan:
        print("error: --plan is required (or --accept)")
        return 1
    try:
        client = Client("characters import", mode=a.mode, cap=a.cap)
        run_import(a.slug, a.plan, client, areas=set(a.areas) if a.areas else None)
    except (ConsentError, CapExceeded, GenerationError) as e:
        print(f"error: {e}")
        return 1
    return 0
