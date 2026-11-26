"""`dnd-doc-builder validate <folder>`: check a character's content without building any PDF.

Checks, collecting every problem (not stopping at the first):
  - character.yaml loads; AC parts / modes, HP and Hit Dice pass check_math's data checks; its
    Paragraph text fields follow Markdown-lite (common.MARKDOWN_FIELDS)
    or plain text (common.PLAIN_FIELDS), and every template in them resolves for this character
  - official.yaml: every template resolves (its fields are plain and go to the official sheet)
  - the library (spells*.yaml, features/*.yaml, guide/*.yaml with their default slots) and the
    campaign's library: Markdown-lite and templates
  - the v2/ and guide/ content folders: _doc.yaml, the section list (listed = present), the schema
    of every block, Markdown-lite, templates, and the markup allowlists (the blocks are rendered
    to flowables, as a build does, but no PDF is written); guide section titles can't contain
    < > or & (they also go into the contents list)
  - file sizes: over 256 KB is an error (content files are refused); character data files over
    40 KB are warnings (limits.py)
  - Python content (v2.py, guide.py) in the folder is an error: convert it to YAML first
  - character.yaml's schema (characters/models.py), its build's rules_ids and the names that must
    agree with them, and its ability scores (base + increases, standard array / point buy / rolled
    ranges, the 20 cap): characters/check.py; then the resolver (characters/resolve.py):
    conflicts are errors, open choices and rulings needed are warnings
  - rules names: class, subclass, species, background, feats and spells in character.yaml are
    matched to rules entries by name (built-in SRD 5.2.1, private layers, the campaign's and the
    character's rules/ folders); a name that matches nothing is a warning (book content not in a
    private layer yet, or a typo). Warnings don't change the exit status.

Every message starts with the file, line and block where it can: "guide/03-x.yaml:41: block 6 ...".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import blocks as B
from . import content_render, guide_lib
from .common import MARKDOWN_FIELDS, PLAIN_FIELDS, TEMPLATE_RE, Character, field_values
from .content_yaml import MAX_CONTENT_BYTES, ContentError, load
from .include import _Fill
from .limits import oversized_files
from .render import PYTHON_CONTENT

# What a content problem raises: all ValueError subclasses (ContentError, MarkdownError,
# MarkupError, TemplateError, pydantic errors wrapped as ContentError).
PROBLEMS = (ValueError, KeyError, TypeError)


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self):
        return not self.errors

    def lines(self):
        out = [f"error: {e}" for e in self.errors] + [f"warning: {w}" for w in self.warnings]
        out.append(f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)")
        return out


def _msg(e: Exception) -> str:
    return str(e) if isinstance(e, (ValueError, TypeError)) else f"{type(e).__name__}: {e}"


_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def _keys(path: str) -> list:
    if " key " in path:                      # "skill_proficiencies key 'Medicine'"
        return [path.split(" key ")[0]]
    return [int(m.group(2)) if m.group(2) else m.group(1) for m in _PATH_TOKEN.finditer(path)]


def _templates(ch, text, where, rep):
    for m in TEMPLATE_RE.finditer(text):
        try:
            ch.eval_template(m.group(1), where)
        except PROBLEMS as e:
            rep.errors.append(_msg(e))


def _walk_strings(v, keys=()):
    if isinstance(v, str):
        yield keys, v
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _walk_strings(x, keys + (i,))
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _walk_strings(x, keys + (k,))


# ---------------------------------------------------------------- character data
def check_character_fields(ch: Character, rep: Report):
    path = Path(ch.folder) / "character.yaml"
    loaded = load(path)
    for kind, patterns in (("md", MARKDOWN_FIELDS), ("plain", PLAIN_FIELDS)):
        for pattern in patterns:
            for p, value in field_values(ch.d, pattern):
                where = f"character.yaml:{loaded.line_of(_keys(p))}: {p}"
                if not isinstance(value, str):
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        rep.errors.append(f"{where}: expected text, got {type(value).__name__}")
                    continue
                try:
                    ch.md(value, where) if kind == "md" else ch.plain(value, where)
                except PROBLEMS as e:
                    rep.errors.append(_msg(e))


def check_official(ch: Character, rep: Report):
    path = Path(ch.folder) / "official.yaml"
    if not path.exists():
        return
    loaded = load(path)
    if (loaded.data or {}).get("extends") == "base":
        from .characters.layouts import official_values
        if ch.layout is None:
            return                          # reported with the base layouts' context
        for keys, text in _walk_strings(official_values(ch, loaded.data)):
            if isinstance(text, str) and "{{" in text:
                _templates(ch, text, f"official.yaml (base): {'.'.join(map(str, keys))}", rep)
        return
    for keys, text in _walk_strings(loaded.data or {}):
        if "{{" in text:
            _templates(ch, text, f"official.yaml:{loaded.line_of(list(keys))}: {'.'.join(map(str, keys))}", rep)


# ---------------------------------------------------------------- library
def check_library(ch: Character, rep: Report):
    builtin = (Path(__file__).resolve().parent / "library").resolve()
    with ch.markdown_text():
        for base in ch.library_folders():
            base = Path(base)
            if base.resolve() == builtin:
                continue        # the built-in SRD library: its own tests check it (check-library, V4); cards
                                # of other classes needn't evaluate for this character
            files = sorted(base.glob("spells*.yaml")) + sorted((base / "features").glob("*.yaml"))
            for p in files:
                try:
                    loaded = load(p)
                except PROBLEMS as e:
                    rep.errors.append(_msg(e))
                    continue
                key = "spells" if p.name.startswith("spells") else "features"
                for i, entry in enumerate((loaded.data or {}).get(key, []) or []):
                    where = f"{p}:{loaded.line_of([key, i])}: {entry.get('name', '?') if isinstance(entry, dict) else '?'}"
                    try:
                        ch.render_tree(entry, where)
                    except PROBLEMS as e:
                        rep.errors.append(_msg(e))
            for p in sorted((base / "guide").glob("*.yaml")):
                check_library_section(ch, p, rep)


def check_library_section(ch: Character, path: Path, rep: Report):
    """A library guide section, with its default slots, rendered as a guide would."""
    try:
        loaded = load(path)
        sec = B.parse_doc(loaded.data, B.LibrarySection, str(path))
        items = _Fill(dict(sec.slots), str(path)).block_list(sec.blocks)
    except PROBLEMS as e:
        rep.errors.append(_msg(e))
        return
    r = content_render.GuideRenderer(ch)
    with guide_lib.build_state():
        for j, item in enumerate(items):
            where = f"{path} (default slots): block {j + 1}"
            try:
                name, model = B.parse_block(item, r.kinds, where)
                if name == "include":
                    raise ContentError(f"{where}: an included section can't include another one")
                r.render(name, model, where)
            except PROBLEMS as e:
                rep.errors.append(_msg(e))


# ---------------------------------------------------------------- content folders
def check_content(ch: Character, doc: str, rep: Report):
    folder = Path(ch.folder) / doc
    model = B.V2Doc if doc == "v2" else B.GuideDoc
    renderer = (content_render.V2Renderer if doc == "v2" else content_render.GuideRenderer)(ch)
    try:
        d, dp = content_render.read_doc(folder, model)
        files = content_render.doc_sections(folder, d, doc)
        if doc == "guide":
            from .characters.layouts import guide_settings
            d = guide_settings(folder, d)
    except PROBLEMS as e:
        rep.errors.append(_msg(e))
        return
    with ch.markdown_text(), guide_lib.build_state():
        if doc == "guide":
            w = f"{doc}/{dp.name}"
            for fld in ("title", "subtitle", "line"):
                _try(rep, lambda f=fld: ch.md(getattr(d.cover, f), f"{w} cover.{f}"))
            for fld in ("title", "author", "footer"):
                _try(rep, lambda f=fld: ch.plain(getattr(d, f), f"{w} {f}"))
        for path in files:
            try:
                loaded = load(path)
            except PROBLEMS as e:
                rep.errors.append(_msg(e))
                continue
            from .characters.sections import split
            try:
                data, meta = split(loaded.data, f"{doc}/{path.name}")
            except PROBLEMS as e:
                rep.errors.append(_msg(e))
                continue
            for i, item in enumerate(data):
                line = loaded.item_lines[i] if isinstance(loaded.data, list) else loaded.line_of(["blocks", i])
                where = f"{doc}/{path.name}:{line}: block {i + 1}"
                try:
                    name, m = B.parse_block(item, renderer.kinds, where)
                    renderer.render(name, m, where)
                except PROBLEMS as e:
                    rep.errors.append(_msg(e))


def _try(rep, fn):
    try:
        fn()
    except PROBLEMS as e:
        rep.errors.append(_msg(e))


# ---------------------------------------------------------------- sizes
def check_sizes(folder: Path, rep: Report):
    for rel, size in oversized_files(folder):
        rep.warnings.append(f"{rel}: {size:,} bytes, over the 40 KB limit for character data files "
                            f"(claude.ai projects can't save files over ~45 KB); split it")
    for p in sorted(folder.rglob("*.yaml")):
        if p.stat().st_size > MAX_CONTENT_BYTES:
            rep.errors.append(f"{p.relative_to(folder).as_posix()}: {p.stat().st_size:,} bytes, over the "
                              f"{MAX_CONTENT_BYTES // 1024} KB limit for content files")


def check_rules_names(ch: Character, rep: Report, private_rules=()):
    from .characters.check import check_file
    from .rules.check import resolve_names
    from .rules.loader import load_rules
    rules = load_rules(private=private_rules, campaign=ch.campaign_folder(), character=ch.folder, strict=False)
    rep.errors += [f"rules data: {p}" for p in rules.problems]
    loaded = load(Path(ch.folder) / "character.yaml")
    layers = ", ".join(layer.name for layer in rules.layers)
    for kind, name, keys, entry in resolve_names(ch.d, rules):
        if entry is None:
            rep.warnings.append(f"character.yaml:{loaded.line_of(keys)}: {kind} {name!r} isn't in the rules data "
                                f"({layers}): unresolved")
    errors, warnings = check_file(ch.folder, rules)       # the schema, build and ability scores
    rep.errors += errors
    rep.warnings += warnings
    if not errors and ch.d.get("build"):
        check_resolved(ch, rules, rep)
    return rules


def check_resolved(ch: Character, rules, rep: Report):
    """The resolver (characters/resolve.py): conflicts are errors; open choices and rulings
    needed are warnings. Skipped when the build names an entry that isn't in the rules data
    (that's already a warning)."""
    from .characters.models import CharacterFile
    from .characters.resolve import ResolveError, resolve
    try:
        r = resolve(CharacterFile.model_validate(ch.d), rules)
    except ResolveError:
        return
    rep.errors += [f"character.yaml: conflict {c}" for c in r.conflicts]
    rep.warnings += [f"character.yaml: open choice {c.key}: pick {c.choose} ({c.label})" for c in r.open]
    rep.warnings += [f"character.yaml: ruling needed: {x}" for x in r.rulings_needed]
    rep.warnings += [f"character.yaml: ruling pending: {x}" for x in r.rulings_pending]


def validate(folder, library_dirs=(), campaign_dirs=(), private_rules=()) -> Report:
    rep = Report()
    folder = Path(folder)
    if not (folder / "character.yaml").exists():
        rep.errors.append(f"{folder}: no character.yaml")
        return rep
    check_sizes(folder, rep)
    py = sorted(p.name for p in folder.glob("*.py") if PYTHON_CONTENT.match(p.name))
    if py:
        rep.errors.append(f"{folder}: Python content ({', '.join(py)}) is no longer supported; convert it to YAML "
                          f"(see tools/convert_1b/README.md)")
    try:
        ch = Character(folder, library_dirs=library_dirs, campaign_dirs=campaign_dirs)
    except PROBLEMS as e:
        rep.errors.append(f"character.yaml: {_msg(e)}")
        return rep
    if ch.d.get("campaign") and not ch.campaign:
        rep.warnings.append(f"character.yaml: campaign {ch.d['campaign']!r} not found in "
                            f"{', '.join(map(str, campaign_dirs)) or 'no --campaigns folder'}")
    from .check_math import check_ac, check_hit_dice, check_hp
    rep.errors += [f"character.yaml: {p}" for p in check_ac(ch) + check_hp(ch) + check_hit_dice(ch)]
    rules = []
    _try(rep, lambda: rules.append(check_rules_names(ch, rep, private_rules)))
    from .characters.layouts import context_for, uses_base
    if uses_base(folder):
        try:
            if not rules or rules[0] is None:
                raise ContentError("the rules data didn't load")
            context_for(ch, rules[0], draft=True)
        except PROBLEMS as e:
            rep.errors.append(f"base layouts: can't resolve the character ({_msg(e)}); pass --private / the campaign")
    with ch.markdown_text():
        _try(rep, lambda: check_character_fields(ch, rep))
    _try(rep, lambda: check_official(ch, rep))
    check_library(ch, rep)
    for doc in ("v2", "guide"):
        if (folder / doc).is_dir():
            check_content(ch, doc, rep)
    if ch.layout is not None:
        rep.warnings += [f"base layout: {m} (a normal build fails; --draft shows a placeholder)" for m in ch.layout.missing]
    return rep
