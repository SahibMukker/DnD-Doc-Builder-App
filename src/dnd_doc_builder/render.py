"""Build a character's documents.

  official  the official 5E fillable sheet (fill_official.py + official.yaml)
  v2        the readable sheet (the character's v2/ YAML folder, else v2.py)
  guide     the "Playing <name>" guide (the character's guide/ YAML folder, else guide.py)

The YAML folders (content_render.py) are the content format from Phase 1b. The Python scripts
are the older format, kept for now as the reference the YAML path is tested against.

Default: every document whose source file exists in the character folder.

v2 play state: if the folder has played_v2.pdf (the player's latest filled-in v2 sheet), or
carry_from names one, everything they typed or ticked is copied into the new v2 (carry_over.py).
reset_play (after a long rest or for a level-up) clears used slots / HP / death saves / Touch of
Destiny rolls; money and consumables are kept.

Output names: <Name>_Character_Sheet_Level<N>.pdf, <Name>_Character_Sheet_v2_Level<N>.pdf,
Playing_<Short>_<Subclass>_<Class>_Guide_Level<N>.pdf
"""
import contextlib
import os
import runpy
import sys
from pathlib import Path

from reportlab import rl_config

from . import common, content_render, guide_lib, v2_lib
from .carry_over import carry_over
from .common import Character
from .fill_official import fill_official
from .limits import warn_oversized
from .parts import validate_parts

DOCS = ("official", "v2", "guide")

# Content scripts (v2.py, guide.py, library guide sections) import the layout kits by their old
# top-level names, e.g. `from guide_lib import *`. These aliases keep that working unchanged.
CONTENT_MODULE_ALIASES = {"common": common, "v2_lib": v2_lib, "guide_lib": guide_lib}


def names(ch):
    base = ch.name.replace(" ", "_")
    c = ch.classes[0]
    sub = (c.get("subclass") or "").replace(" ", "_")
    return {
        "official": f"{base}_Character_Sheet_Level{ch.level}.pdf",
        "v2": f"{base}_Character_Sheet_v2_Level{ch.level}.pdf",
        "guide": f"Playing_{ch.short}_{sub + '_' if sub else ''}{c['class']}_Guide_Level{ch.level}.pdf",
    }


def source_file(ch, doc):
    """What a document is built from: official.yaml; for v2 / guide the YAML content folder
    (v2/, guide/) when it exists, else the first file of the Python set (v2.py, guide.py)."""
    if doc == "official":
        return os.path.join(ch.folder, "official.yaml")
    folder = os.path.join(ch.folder, doc)
    return folder if os.path.isdir(folder) else os.path.join(ch.folder, f"{doc}.py")


def run_yaml_content(folder, doc, ch, out):
    """Build v2 / the guide from a YAML content folder (content_render.py)."""
    guide_lib.reset_state()
    with invariant_mode():
        if doc == "v2":
            content_render.build_v2(ch, folder, out)
        else:
            content_render.build_guide(ch, folder, out)


@contextlib.contextmanager
def content_environment(ch, script):
    """sys.path / sys.modules set up for running a content script, restored afterwards.

    Guide section modules can be imported by name (e.g. `import cleric`) from each library
    folder's guide/ (later folders win). Bytecode writing is off so that importing them never
    writes __pycache__ into a library or character folder (they may be read-only input).
    """
    old_path = sys.path[:]
    old_modules = {k: sys.modules.get(k) for k in CONTENT_MODULE_ALIASES}
    old_bytecode = sys.dont_write_bytecode
    sys.modules.update(CONTENT_MODULE_ALIASES)
    for base in ch.library_folders():
        g = os.path.join(base, "guide")
        if os.path.isdir(g):
            sys.path.insert(0, g)
    sys.path.insert(0, os.path.dirname(script))
    sys.dont_write_bytecode = True
    try:
        yield
    finally:
        sys.path[:] = old_path
        sys.dont_write_bytecode = old_bytecode
        for k, m in old_modules.items():
            if m is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = m


@contextlib.contextmanager
def invariant_mode():
    """ReportLab invariant mode: a fixed creation date and document ID, so two builds of the same
    data are byte-identical. (The official sheet is filled with pypdf, which is already
    deterministic.) Restored afterwards so the setting doesn't leak to other ReportLab users."""
    old = rl_config.invariant
    rl_config.invariant = 1
    try:
        yield
    finally:
        rl_config.invariant = old


def run_content(script, ch, out):
    """Run a character's v2.py / guide.py with `ch` and `OUT` defined.

    Only this first file is run, with __file__ set to its real path: a multi-part file's own
    loader block (its tail) finds and runs its parts. The engine never runs part files itself.
    Raises parts.MissingPartError if a part next to it isn't named in it (see parts.py)."""
    script = os.path.abspath(script)
    validate_parts(script)
    guide_lib.reset_state()
    with content_environment(ch, script), invariant_mode():
        runpy.run_path(script, init_globals={"ch": ch, "OUT": str(out)}, run_name="__content__")


def build_documents(folder, out_dir, docs=None, library_dirs=(), campaign_dirs=(), template=None,
                    carry_from=None, reset_play=False, log=print):
    """Build a character's documents into out_dir. Returns {doc: path written}.

    folder         the character folder (read only; nothing is written there)
    docs           any of DOCS; default: every document whose source file exists
    library_dirs   rules library folders; campaign_dirs: folders holding <campaign>/campaign.yaml
    template       the official sheet to fill on top of (default: the folder's edited_sheet.pdf,
                   else the blank sheet)
    carry_from     the player's filled-in v2 (default: <folder>/played_v2.pdf if present)
    """
    ch = Character(folder, library_dirs=library_dirs, campaign_dirs=campaign_dirs)
    warn_oversized(ch.folder, log=log)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nm = names(ch)
    wanted = list(DOCS) if docs is None else list(docs)
    unknown = [d for d in wanted if d not in DOCS]
    if unknown:
        raise ValueError(f"unknown document(s) {unknown}; choose from {', '.join(DOCS)}")
    written = {}
    for d in wanted:
        src = source_file(ch, d)
        if not os.path.exists(src):
            log(f"skip {d}: no source file in {ch.folder}")
            continue
        out = out_dir / nm[d]
        if d == "official":
            fill_official(ch, out, template=template, log=log)
        else:
            if os.path.isdir(src):
                run_yaml_content(src, d, ch, out)
            else:
                run_content(src, ch, out)
            log(f"wrote {out}")
            played = carry_from or os.path.join(ch.folder, "played_v2.pdf")
            if d == "v2" and os.path.exists(played):
                carry_over(str(out), str(played), reset=reset_play, character=ch.folder, log=log)
        written[d] = out
    return written
