"""Build a character's documents.

  official  the official 5E fillable sheet (fill_official.py + official.yaml)
  v2        the readable sheet, from the character's v2/ folder (YAML content, content_render.py)
  guide     the "Playing <name>" guide, from the character's guide/ folder

Default: every document whose source exists in the character folder. Python content (v2.py,
guide.py) is no longer run: a folder that still has it is an error (convert it with
tools/convert_1b, see its README).

v2 play state: if the folder has played_v2.pdf (the player's latest filled-in v2 sheet), or
carry_from names one, everything they typed or ticked is copied into the new v2 (carry_over.py).
reset_play (after a long rest or for a level-up) clears used slots / HP / death saves / Touch of
Destiny rolls; money and consumables are kept.

Output names: <Name>_Character_Sheet_Level<N>.pdf, <Name>_Character_Sheet_v2_Level<N>.pdf,
Playing_<Short>_<Subclass>_<Class>_Guide_Level<N>.pdf
"""
import contextlib
import os
import re
from pathlib import Path

from reportlab import rl_config

from . import content_render
from .carry_over import carry_over
from .common import Character
from .content_yaml import ContentError
from .fill_official import fill_official
from .limits import warn_oversized

DOCS = ("official", "v2", "guide")
PYTHON_CONTENT = re.compile(r"^(v2|guide)(_\d+)?\.py$")


class PythonContentError(ContentError):
    """A character folder that still holds Python content (v2.py / guide.py)."""


def names(ch):
    base = ch.name.replace(" ", "_")
    c = ch.classes[0]
    sub = (c.get("subclass") or "").replace(" ", "_")
    return {
        "official": f"{base}_Character_Sheet_Level{ch.level}.pdf",
        "v2": f"{base}_Character_Sheet_v2_Level{ch.level}.pdf",
        "guide": f"Playing_{ch.short}_{sub + '_' if sub else ''}{c['class']}_Guide_Level{ch.level}.pdf",
    }


def check_no_python_content(folder):
    found = sorted(p for p in os.listdir(folder) if PYTHON_CONTENT.match(p))
    if found:
        raise PythonContentError(
            f"{folder}: {', '.join(found)} is Python content, which the engine no longer runs. Convert it to "
            f"YAML (v2/ and guide/ folders) with tools/convert_1b (see tools/convert_1b/README.md), then "
            f"remove the .py files.")


def source_file(ch, doc):
    """What a document is built from: official.yaml, or the v2/ / guide/ content folder."""
    if doc == "official":
        return os.path.join(ch.folder, "official.yaml")
    return os.path.join(ch.folder, doc)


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


def run_yaml_content(folder, doc, ch, out):
    """Build v2 / the guide from a YAML content folder (content_render.py)."""
    with invariant_mode():
        if doc == "v2":
            content_render.build_v2(ch, folder, out)
        else:
            content_render.build_guide(ch, folder, out)


def consts_sidecar(pdf) -> Path:
    """`<pdf>.consts.json`: the {{const(N)}} numbers the PDF prints (check_math skips exactly those)."""
    return Path(str(pdf) + ".consts.json")


def write_consts_sidecar(pdf, log: dict):
    import json
    entries = sorted(log.values(), key=lambda x: (x["where"], x["before"], x["value"]))
    p = consts_sidecar(pdf)
    if entries:
        p.write_text(json.dumps({"consts": entries}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                     newline="\n")
    elif p.exists():
        p.unlink()


def refuse_pending_rulings(folder) -> None:
    """D21 (3c step 7): a non-draft build needs no pending ruling (`blocks: playbook` or `build`); a
    draft build is allowed. Raised before anything is written."""
    from .content_yaml import ContentError, load
    p = Path(folder) / "character.yaml"
    data = load(p).data if p.exists() else {}
    pending = [r for r in (data or {}).get("rulings") or [] if isinstance(r, dict) and r.get("status") == "pending"]
    if pending:
        raise ContentError(f"{folder}: {len(pending)} ruling(s) pending (D21): a non-draft build waits for them "
                           f"(build with --draft meanwhile):\n  " + "\n  ".join(
                               f"{r.get('about')}: asked of {r.get('by')}: {r.get('text')}" for r in pending))


def build_documents(folder, out_dir, docs=None, library_dirs=(), campaign_dirs=(), template=None,
                    carry_from=None, reset_play=False, log=print, private_rules=(), draft=False):
    """Build a character's documents into out_dir. Returns {doc: path written}.

    folder         the character folder (read only; nothing is written there)
    docs           any of DOCS; default: every document whose source exists
    library_dirs   rules library folders; campaign_dirs: folders holding <campaign>/campaign.yaml
    template       the official sheet to fill on top of (default: the folder's edited_sheet.pdf,
                   else the blank sheet)
    carry_from     the player's filled-in v2 (default: <folder>/played_v2.pdf if present)
    private_rules  private rules folders (the base layouts resolve the character: book entries)
    draft          base layouts: placeholders for missing cards / empty slots instead of failing
    """
    check_no_python_content(folder)
    from .paths import guard_write
    guard_write(out_dir, folder)
    ch = Character(folder, library_dirs=library_dirs, campaign_dirs=campaign_dirs)
    if not draft:
        refuse_pending_rulings(folder)
    from .characters.layouts import context_for, uses_base
    if uses_base(folder):
        from .rules.loader import load_rules
        rules = load_rules(private=private_rules, campaign=ch.campaign_folder(), character=ch.folder)
        ctx = context_for(ch, rules, draft=draft)
        if not draft:
            # every missing card / empty slot, before any document is written
            ctx.missing = []
            for d in ("v2", "guide"):
                if (docs is None or d in docs) and os.path.isdir(os.path.join(ch.folder, d)):
                    content_render.stories_only(ch, os.path.join(ch.folder, d), d)
            ctx.check(ch.folder)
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
            log(f"skip {d}: no {os.path.basename(src)} in {ch.folder}")
            continue
        out = out_dir / nm[d]
        ch.const_log = {}
        if d == "official":
            fill_official(ch, out, template=template, log=log)
        else:
            run_yaml_content(src, d, ch, out)
            log(f"wrote {out}")
            played = carry_from or os.path.join(ch.folder, "played_v2.pdf")
            if d == "v2" and os.path.exists(played):
                carry_over(str(out), str(played), reset=reset_play, character=ch.folder, log=log)
        write_consts_sidecar(out, ch.const_log)
        written[d] = out
    return written
