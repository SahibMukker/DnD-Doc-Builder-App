"""Command line: `dnd-doc-builder <command> ...` (or `python -m dnd_doc_builder <command> ...`).

  render         build a character's documents
  fill-official  fill only the official sheet, or --diff it against the player's edited sheet
  carry-over     copy what the player typed into their v2 into a freshly built one
  check-math     list the derived numbers and flag stale DCs / spell attacks in the PDFs

Library and campaign folders are passed explicitly (--library / --campaigns, repeatable): the
engine ships no rules content of its own yet.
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
    p.add_argument("folder", help="the character folder (character.yaml, official.yaml, v2.py, guide.py)")
    p.add_argument("--library", action="append", default=[], metavar="DIR",
                   help="a rules library folder (repeatable; later wins)")
    p.add_argument("--campaigns", action="append", default=[], metavar="DIR",
                   help="a folder holding <campaign>/campaign.yaml (repeatable; first match wins)")


def cmd_render(a):
    docs = [d for d in a.docs.split(",") if d] if a.docs else None
    build_documents(a.folder, a.out, docs=docs, library_dirs=a.library, campaign_dirs=a.campaigns,
                    template=a.template, carry_from=a.carry_from, reset_play=a.reset_play)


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

    a = ap.parse_args(argv)
    a.func(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
