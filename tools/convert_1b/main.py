"""One-off Phase 1b converter: Elias's Python content + the skill library -> YAML content.

    .venv/Scripts/python.exe -m tools.convert_1b --resources ../dnd-app-resources --out ../dnd-app-resources/content-1b

Reads (never modifies) the skill zip and 02-elias-golden/live-data/. Writes:
  <out>/characters/elias-lumeri/  character.yaml, official.yaml, build_notes.md (copies) + v2/ + guide/
  <out>/library/                  spells.yaml, features/*.yaml with Markdown-lite text
  <out>/campaigns/sallow/         campaign.yaml, notes.md (copies) + library/ with Markdown-lite text
Text is not edited while converting (a misspelled name stays misspelled): every string is checked to parse to the
same ReportLab fragments as the original, and the tests compare the whole story.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import yaml

from dnd_doc_builder.common import Character
from dnd_doc_builder.content_yaml import load

from . import trace
from .sym import SymCharacter
from .text import Checker, ConvertError

SKILL_ZIP = Path("01-skill/dnd-character-docs-skill.zip")
LIVE = Path("02-elias-golden/live-data")
SLUG = "elias-lumeri"
COPIED = ("character.yaml", "official.yaml", "build_notes.md")
# What this tool rewrites. Everything else in content-1b is kept: library/guide/*.yaml (the library
# guide sections, converted by hand), level-shift-expected.yaml, snapshots/.
GENERATED = ("characters", "campaigns", "library/features")
GENERATED_GLOBS = ("library/spells*.yaml",)

# Step 5: in the guide's section 1 (stat tiles and the "at a glance" paragraph only), a hard-coded
# number that equals a derived value becomes a template. Rules use rules vocabulary only, and a
# number is replaced only if it equals the character's derived value.
#   tile rules: tile label -> template for the big number
TILE_RULES = {
    "Armour Class": "{{ac}}", "Hit Points": "{{hp}}", "Spell DC": "{{dc}}", "Spell Attack": "{{sgn(atk)}}",
    "Proficiency": "{{sgn(pb)}}", "Initiative": "{{sgn(initiative)}}", "Speed": "{{speed}}",
    **{n: f"{{{{score.{a}}}}}" for a, n in (("str", "Strength"), ("dex", "Dexterity"), ("con", "Constitution"),
                                          ("int", "Intelligence"), ("wis", "Wisdom"), ("cha", "Charisma"))},
}
#   text rules (tile sub-lines and the paragraph): pattern with one number group -> template
TEXT_RULES = [
    (r"\bAC (\d+)\b", "{{ac}}"),
    (r"\b(\d+) HP\b", "{{hp}}"),
    (r"\bspell DC (\d+)\b", "{{dc}}"),
    (r"\battack ([+-]\d+)\b", "{{sgn(atk)}}"),
    (r"\b(\d+d\d+) Hit Dice\b", "{{hit_dice}}"),
    (r"\bspeed (\d+) ft\b", "{{speed}}"),
]
MODIFIER_RULE = r"^([+-]\d+) modifier$"     # under an ability tile: that ability's modifier


# ---------------------------------------------------------------- YAML out
class Flow(list):
    pass


class Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def _str(d, s):
    return d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None)


Dumper.add_representer(Flow, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=True))
Dumper.add_representer(str, _str)

FLOW_KEYS = {"widths", "header", "rows", "cols", "tiles", "paths", "questions", "actions", "otherwise", "stages",
             "entries", "lines", "highlight_rows", "order", "features"}


def flowify(v, key=None):
    """Short lists (table rows, widths, pairs) in flow style so a table reads like a table."""
    if isinstance(v, dict):
        return {k: flowify(x, k) for k, x in v.items()}
    if isinstance(v, list):
        items = [flowify(x) for x in v]
        if key in FLOW_KEYS and all(not isinstance(x, (dict, list)) or isinstance(x, Flow) for x in items) \
                and key not in ("rows", "tiles", "paths", "questions", "actions", "stages", "entries"):
            return Flow(items)
        if key in ("rows", "tiles", "paths", "questions", "actions", "stages", "entries"):
            return [Flow(x) if isinstance(x, list) else x for x in items]
        return items
    return v


def dump(data, path: Path, header: str = ""):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.dump(flowify(data), Dumper=Dumper, sort_keys=False, allow_unicode=True, width=10 ** 9,
                     default_flow_style=False)
    path.write_text(header + text, encoding="utf-8", newline="\n")
    back = load(path).data
    if back != _plain(data):
        raise ConvertError(f"{path}: YAML round trip changed the data")


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ---------------------------------------------------------------- v2 / guide
def split_sections(blocks, starts, name_of):
    """Cut the block list into files: a file starts at each block for which starts() is true,
    together with the run of spacing / page-break blocks right before it."""
    spacing = lambda b: b == "page_break" or (isinstance(b, dict) and next(iter(b)) in ("space", "cond_page_break", "gap"))  # noqa: E731
    cuts = [0]
    for i, b in enumerate(blocks):
        if i and starts(b):
            j = i
            while j - 1 > cuts[-1] and spacing(blocks[j - 1]):
                j -= 1
            cuts.append(j)
    files = []
    for n, (a, z) in enumerate(zip(cuts, cuts[1:] + [len(blocks)])):
        part = blocks[a:z]
        files.append((f"{n:02d}-{name_of(part)}.yaml", part))
    return files


def convert_v2(live: Path, checker: Checker, out: Path):
    ns = trace.run(live / "v2.py", trace.v2_namespace(SymCharacter(checker.ch)))
    build = ns["story"]
    conv = trace.V2Converter(checker)
    blocks = conv.items(build, "v2.py story")
    is_bar = lambda b: isinstance(b, dict) and "bar" in b  # noqa: E731

    def name_of(part):
        for b in part:
            if is_bar(b):
                t = b["bar"] if isinstance(b["bar"], str) else b["bar"]["title"]
                return slug(t)
        return "page-one"

    files = split_sections(blocks, is_bar, name_of)
    for fn, part in files:
        dump(part, out / "v2" / fn)
    dump({"sections": [fn for fn, _ in files]}, out / "v2" / "_doc.yaml")
    return files


def convert_guide(live: Path, checker: Checker, out: Path, templates=True):
    ns = trace.run(live / "guide.py", trace.guide_namespace(SymCharacter(checker.ch)))
    story = ns["story"]
    conv = trace.GuideConverter(checker)
    cover, npt, pb = story[:3]
    assert cover.fn == "cover" and npt.fn == "NextPageTemplate" and npt.args == ("body",) and pb.fn == "PageBreak",         "the guide must start with cover(...), NextPageTemplate('body'), PageBreak()"
    blocks = [conv.item(x, f"guide story[{i + 3}]") for i, x in enumerate(story[3:])]
    if templates:
        apply_glance_templates(blocks, checker)
    is_section = lambda b: isinstance(b, dict) and "section" in b  # noqa: E731
    files = split_sections(blocks, is_section,
                           lambda part: slug(next(b["section"]["title"] for b in part if is_section(b))))
    for fn, part in files:
        dump(part, out / "guide" / fn)
    title, subtitle, line, colour = cover.args
    bg = ns["__captured__"]["build_guide"]
    assert set(bg.kw) == {"footer", "title", "author"}, bg
    doc = {"sections": [fn for fn, _ in files],
           "cover": {"title": checker.md(title, "cover title"), "subtitle": checker.md(subtitle, "cover subtitle"),
                     "line": checker.md(line, "cover line"), "colour": conv.colour(colour)},
           "title": checker.plain(trace._textval(bg.kw["title"]), "title"),
           "author": checker.plain(trace._textval(bg.kw["author"]), "author"),
           "footer": checker.plain(trace._textval(bg.kw["footer"]), "footer")}
    dump(doc, out / "guide" / "_doc.yaml")
    return files


def apply_glance_templates(blocks, checker: Checker):
    """Step 5 (see TILE_RULES / TEXT_RULES). Every change is proven to render the same."""
    ns = checker.ns
    sec, seen_para = None, False

    def value(tpl):
        return str(checker.ch.eval_template(tpl[2:-2], ns=ns))

    def text_rules(t, where):
        for pat, tpl in TEXT_RULES:
            def sub(m):
                if m.group(1) != value(tpl):
                    return m.group(0)
                checker.templated.append(f"{where}: {m.group(0)!r} -> {m.group(0).replace(m.group(1), tpl)!r}")
                return m.group(0).replace(m.group(1), tpl)
            t = re.sub(pat, sub, t)
        return t

    for b in blocks:
        if isinstance(b, dict) and "section" in b:
            sec = b["section"].get("number")
        if sec != 1 or not isinstance(b, dict):
            continue
        if "para" in b and isinstance(b["para"], str) and not seen_para:
            seen_para = True                      # the "at a glance" paragraph: the first one in section 1
            b["para"] = _swap(checker, b["para"], text_rules(b["para"], "at-a-glance paragraph"))
        if "stat_tiles" in b:
            tiles = []
            for label, big, sub in b["stat_tiles"]["tiles"]:
                w = f"stat tile {label!r}"
                nbig = big
                tpl = TILE_RULES.get(label)
                if tpl and big == value(tpl):
                    nbig = tpl
                    checker.templated.append(f"{w}: {big!r} -> {tpl!r}")
                nsub = text_rules(sub, w)
                abil = {v: k for k, v in (("str", "Strength"), ("dex", "Dexterity"), ("con", "Constitution"),
                                          ("int", "Intelligence"), ("wis", "Wisdom"), ("cha", "Charisma"))}.get(label)
                m = re.match(MODIFIER_RULE, nsub)
                if abil and m and m.group(1) == value(f"{{{{sgn(mod.{abil})}}}}"):
                    nsub = f"{{{{sgn(mod.{abil})}}}} modifier"
                    checker.templated.append(f"{w}: {sub!r} -> {nsub!r}")
                tiles.append([label, _swap(checker, big, nbig), _swap(checker, sub, nsub)])
            b["stat_tiles"]["tiles"] = tiles


def _swap(checker, old_md, new_md):
    """new_md, after proving it renders to the same fragments as old_md."""
    from reportlab.platypus import Paragraph
    from dnd_doc_builder import v2_lib
    from .text import frags
    if frags(Paragraph(checker.new(old_md), v2_lib.body)) != frags(Paragraph(checker.new(new_md), v2_lib.body)):
        raise ConvertError(f"templating changes the text: {old_md!r} -> {new_md!r}")
    return new_md


# ---------------------------------------------------------------- library
def library_header(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    head = []
    for ln in lines:
        if ln.startswith("#") or not ln.strip():
            head.append(ln)
        else:
            break
    return "".join(head) + "# Converted to Markdown-lite (Phase 1b).\n"


def convert_tree(v, checker, where):
    if isinstance(v, str):
        return checker.md(v, where)
    if isinstance(v, list):
        return [convert_tree(x, checker, f"{where}[{i}]") for i, x in enumerate(v)]
    if isinstance(v, dict):
        return {k: convert_tree(x, checker, f"{where}.{k}") for k, x in v.items()}
    return v


def convert_library_file(src: Path, dst: Path, checker: Checker):
    data = load(src).data
    dump(convert_tree(data, checker, src.name), dst, header=library_header(src))


def convert_library(skill: Path, out: Path, checker: Checker):
    lib = skill / "library"
    for p in sorted(lib.glob("spells*.yaml")) + sorted((lib / "features").glob("*.yaml")):
        convert_library_file(p, out / "library" / p.relative_to(lib), checker)
    camp = skill / "campaigns" / "sallow"
    dst = out / "campaigns" / "sallow"
    dst.mkdir(parents=True, exist_ok=True)
    for f in ("campaign.yaml", "notes.md"):
        shutil.copyfile(camp / f, dst / f)
    for p in sorted((camp / "library").rglob("*.yaml")):
        convert_library_file(p, dst / "library" / p.relative_to(camp / "library"), checker)


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(prog="convert_1b")
    ap.add_argument("--resources", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path, help="the content-1b folder to (re)write")
    ap.add_argument("--no-guide", action="store_true", help="convert v2 and the library only")
    ap.add_argument("--no-templates", action="store_true", help="skip the step-5 templating of derived numbers")
    a = ap.parse_args(argv)
    res, out = a.resources.resolve(), a.out.resolve()
    if out.name != "content-1b":
        sys.exit("--out must be a folder named content-1b")
    live = res / LIVE
    tmp = Path(tempfile.mkdtemp(prefix="convert_1b_"))
    try:
        with zipfile.ZipFile(res / SKILL_ZIP) as z:
            z.extractall(tmp)
        skill = tmp / "dnd-character-docs"
        for gen in GENERATED:
            if (out / gen).exists():
                shutil.rmtree(out / gen)
        for pattern in GENERATED_GLOBS:
            for f in out.glob(pattern):
                f.unlink()
        char_out = out / "characters" / SLUG
        char_out.mkdir(parents=True)
        for f in COPIED:
            shutil.copyfile(live / f, char_out / f)
        ch = Character(live, library_dirs=[skill / "library"], campaign_dirs=[skill / "campaigns"])
        checker = Checker(ch)
        checker.templated = []
        convert_library(skill, out, checker)
        n_lib = checker.count
        v2_files = convert_v2(live, checker, char_out)
        n_v2 = checker.count - n_lib
        guide_files = convert_guide(live, checker, char_out, templates=not a.no_templates) if not a.no_guide else []
        print(f"library: {n_lib} strings; v2: {n_v2} strings in {len(v2_files)} files; "
              f"guide: {checker.count - n_lib - n_v2} strings in {len(guide_files)} files")
        print("special handling:")
        for s in checker.special:
            print("  " + s)
        print("templated (step 5):")
        for s in checker.templated:
            print("  " + s)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
