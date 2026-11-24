"""Command line: `dnd-doc-builder <command> ...` (or `python -m dnd_doc_builder <command> ...`).

  render         build a character's documents
  fill-official  fill only the official sheet, or --diff it against the player's edited sheet
  carry-over     copy what the player typed into their v2 into a freshly built one
  check-math     list the derived numbers and flag stale DCs / spell attacks in the PDFs
  validate       check a character's content (schema, Markdown-lite, templates, sizes, rules names); no PDFs
  check-library  compare a library's spell / feature cards with the SRD rules data (changes nothing)
  schema         write the content format's JSON Schema
  format         rewrite every YAML file in a folder in the canonical form (--check: only list them)
  rules          the rules data (SRD 5.2.1 + --private layers): validate | show <kind> <id> | search <text> | schema
  characters     characters from rules: schema | resolve | choices | new | level-up
  content        a character's sections: status (hand-written / generated-current / stale / locked)
  claude         the Claude layer (Phase 3b): check | spend

Library and campaign folders are passed explicitly (--library / --campaigns, repeatable): the
engine's only built-in rules content is the SRD 5.2.1 rules data (`rules`).
"""
import argparse
import os
import sys

from . import check_math
from .carry_over import carry_over
from .common import Character
from .fill_official import diff_official, fill_official, official_name
from .render import DOCS, build_documents


def _content_args(p):
    p.add_argument("folder", help="the character folder (character.yaml, official.yaml, v2/, guide/)")
    p.add_argument("--library", action="append", default=[], metavar="DIR",
                   help="a rules library folder (repeatable; later wins)")
    p.add_argument("--campaigns", action="append", default=[], metavar="DIR",
                   help="a folder holding <campaign>/campaign.yaml (repeatable; first match wins)")


def cmd_render(a):
    docs = [d for d in a.docs.split(",") if d] if a.docs else None
    build_documents(a.folder, a.out, docs=docs, library_dirs=a.library, campaign_dirs=a.campaigns,
                    template=a.template, carry_from=a.carry_from, reset_play=a.reset_play,
                    private_rules=a.private, draft=a.draft)


def cmd_fill_official(a):
    ch = Character(a.folder, library_dirs=a.library, campaign_dirs=a.campaigns)
    if a.diff:
        tpl, diffs = diff_official(ch, template=a.template)
        for d in diffs:
            print(d)
        print(f"{len(diffs)} differences (template: {os.path.basename(tpl)})")
        return
    fill_official(ch, a.out or os.path.join(os.getcwd(), official_name(ch)), template=a.template)


def cmd_carry_over(a):
    carry_over(a.new, a.old, reset=a.reset, character=a.character, out=a.out)


def cmd_check_math(a):
    ch = Character(a.folder, library_dirs=a.library, campaign_dirs=a.campaigns)
    print("\n".join(check_math.report(ch, a.pdfs)))


def cmd_validate(a):
    from .validate import validate
    rep = validate(a.folder, library_dirs=a.library, campaign_dirs=a.campaigns, private_rules=a.private)
    print("\n".join(rep.lines()))
    return 0 if rep.ok else 1


def cmd_check_library(a):
    from .rules.check import check_library
    print("\n".join(check_library(a.library, private=a.private, campaign=a.campaign)))
    return 0


def cmd_schema(a):
    from .schema import schema_text
    text = schema_text()
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {a.out}")
    else:
        sys.stdout.write(text)


def cmd_rules(a):
    from .content_yaml import ContentError
    from .rules import check
    from .rules.loader import RulesError
    if a.rules_command == "schema":
        from .schema import rules_schema_text
        text = rules_schema_text()
        if a.out:
            with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"wrote {a.out}")
        else:
            sys.stdout.write(text)
        return 0
    if a.rules_command == "validate":
        rep = check.validate_rules(private=a.private, campaign=a.campaign)
        print("\n".join(rep.lines()))
        return 0 if rep.ok else 1
    try:
        lines = (check.show_lines(a.kind, a.id, private=a.private, campaign=a.campaign) if a.rules_command == "show"
                 else check.search_lines(a.text, private=a.private, campaign=a.campaign))
    except (RulesError, ContentError, KeyError) as e:
        print(f"error: {e.args[0] if isinstance(e, KeyError) else e}")
        return 1
    print("\n".join(lines))
    return 0


def cmd_format(a):
    from .content_yaml import ContentError, format_tree
    try:
        changed = format_tree(a.folder, check=a.check)
    except ContentError as e:
        print(f"error: {e}")
        return 1
    for p in changed:
        print(("not canonical: " if a.check else "rewrote ") + str(p))
    print(f"{len(changed)} file(s) {'not canonical' if a.check else 'rewritten'}")
    return 1 if a.check and changed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dnd-doc-builder")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("render", help="build a character's documents")
    _content_args(p)
    p.add_argument("--docs", default="", help=f"comma-separated, any of {','.join(DOCS)} (default: all)")
    p.add_argument("--out", default=os.getcwd(), help="output folder (default: current folder)")
    p.add_argument("--template", help="official sheet to fill on top of (default: edited_sheet.pdf, else blank)")
    p.add_argument("--carry-from", help="the player's filled-in v2 PDF (default: <folder>/played_v2.pdf)")
    p.add_argument("--reset-play", action="store_true", help="long rest / level-up: clear used resources")
    p.add_argument("--private", action="append", default=[], metavar="DIR",
                   help="a private rules folder (repeatable): base layouts resolve the character with it")
    p.add_argument("--draft", action="store_true",
                   help="base layouts: placeholders for missing cards and empty slots instead of failing")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("fill-official", help="fill the official sheet, or --diff it")
    _content_args(p)
    p.add_argument("--out", help="output file")
    p.add_argument("--template", help="sheet to fill on top of (default: edited_sheet.pdf, else blank)")
    p.add_argument("--diff", action="store_true", help="list differences between the template and the data; write nothing")
    p.set_defaults(func=cmd_fill_official)

    p = sub.add_parser("carry-over", help="copy play state from an old v2 into a new one")
    p.add_argument("new")
    p.add_argument("old")
    p.add_argument("--reset", action="store_true")
    p.add_argument("--character")
    p.add_argument("--out")
    p.set_defaults(func=cmd_carry_over)

    p = sub.add_parser("check-math", help="list derived numbers; flag stale DCs / spell attacks in the PDFs")
    _content_args(p)
    p.add_argument("--pdfs", default=os.getcwd(), help="folder with the rendered PDFs (default: current folder)")
    p.set_defaults(func=cmd_check_math)

    p = sub.add_parser("validate", help="check a character's content without building PDFs")
    _content_args(p)
    p.add_argument("--private", action="append", default=[], metavar="DIR",
                   help="a private rules folder to resolve names in (repeatable), e.g. dnd-app-resources/private/rules")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("check-library", help="compare library spell / feature cards with the SRD rules data")
    p.add_argument("library", help="a library folder (spells*.yaml, features/*.yaml)")
    p.add_argument("--private", action="append", default=[], metavar="DIR", help="a private rules folder (repeatable)")
    p.add_argument("--campaign", metavar="DIR", help="a campaign folder: its rules/ folder is the campaign layer")
    p.set_defaults(func=cmd_check_library)

    p = sub.add_parser("schema", help="write the content format's JSON Schema")
    p.add_argument("--out", help="output file (default: print it)")
    p.set_defaults(func=cmd_schema)

    p = sub.add_parser("rules", help="the rules data: validate | show | search | schema")
    rsub = p.add_subparsers(dest="rules_command", required=True)
    for name, hlp in (("validate", "load every rules layer and report every problem"),
                      ("show", "print one entry"), ("search", "find entries by name, id or text"),
                      ("schema", "write the rules data's JSON Schema")):
        rp = rsub.add_parser(name, help=hlp)
        if name != "schema":
            rp.add_argument("--private", action="append", default=[], metavar="DIR",
                            help="a private rules folder (repeatable; later wins), e.g. dnd-app-resources/private/rules")
            rp.add_argument("--campaign", metavar="DIR",
                            help="a campaign folder: its rules/ folder is the campaign layer (after --private)")
        if name == "show":
            rp.add_argument("kind")
            rp.add_argument("id")
        if name == "search":
            rp.add_argument("text")
        if name == "schema":
            rp.add_argument("--out", help="output file (default: print it)")
    p.set_defaults(func=cmd_rules)

    from .characters.cli import add_parsers as add_character_parsers
    add_character_parsers(sub)

    from .generation.cli import add_parsers as add_claude_parsers     # imports no SDK until a live call
    add_claude_parsers(sub)

    p = sub.add_parser("format", help="rewrite YAML files in the canonical form")
    p.add_argument("folder")
    p.add_argument("--check", action="store_true", help="list files that aren't canonical; change nothing")
    p.set_defaults(func=cmd_format)

    a = ap.parse_args(argv)
    return a.func(a) or 0


if __name__ == "__main__":
    sys.exit(main())
