"""Where the engine finds its files.

Shipped with the package: fonts (Carlito / Caladea, SIL OFL) and the official sheet's field map.
Not shipped: the blank official sheet (Wizards' form) and every library / campaign / character
folder. Those are read by path, from the resources folder or from folders the caller passes in.
"""
import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
FONTS_DIR = PACKAGE_DIR / "assets" / "fonts"
OFFICIAL_MAP = PACKAGE_DIR / "official_map.json"

# The repo root, when running from a source checkout (src/dnd_doc_builder -> repo).
REPO_DIR = PACKAGE_DIR.parents[1]

BLANK_SHEET_IN_RESOURCES = Path("01-skill") / "assets" / "official_sheet_blank.pdf"


def resources_dir() -> Path:
    """The resources folder: $DND_RESOURCES, else ../dnd-app-resources next to the repo."""
    env = os.environ.get("DND_RESOURCES")
    return Path(env).resolve() if env else (REPO_DIR.parent / "dnd-app-resources").resolve()


def blank_sheet() -> Path:
    """The blank official 5E sheet (Wizards' form: read by path, never committed)."""
    return resources_dir() / BLANK_SHEET_IN_RESOURCES


# ---------------------------------------------------------------- the write guard (3c)
CACHE_DIR = REPO_DIR / ".cache"


class WriteRefused(PermissionError):
    """A write from a real character's data that would land outside .cache/ or the character's own folder."""


def _under(t: Path, root: Path) -> bool:
    root = root.resolve()
    return t == root or root in t.parents


def is_real_character(folder) -> bool:
    """A folder in the resources folder (a real player's character), not a fixture or a temp folder."""
    return folder is not None and _under(Path(folder).resolve(), resources_dir())


def guard_write(target, character_folder=None, real=None) -> Path:
    """Refuse, before anything is written, a file or folder written from a real character's data
    (replays, packs, candidates, generated text, builds) unless it resolves under the repo's .cache/
    or under that character's own folder. `real` defaults to: the character folder is a real one.
    Returns the resolved target."""
    t = Path(target).resolve()
    if real is None:
        real = is_real_character(character_folder)
    if not real:
        return t
    allowed = [CACHE_DIR] + ([Path(character_folder)] if character_folder is not None else [])
    if not any(_under(t, a) for a in allowed):
        raise WriteRefused(f"refused: {t} is outside .cache/" + (f" and {Path(character_folder).resolve()}"
                                                                if character_folder is not None else "")
                           + " (a real character's data is written only there)")
    return t


def cache_tempdir(prefix: str = "tmp-"):
    """A TemporaryDirectory under .cache/tmp/: for scratch copies of a real character's data."""
    import tempfile
    d = CACHE_DIR / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=d, prefix=prefix)
