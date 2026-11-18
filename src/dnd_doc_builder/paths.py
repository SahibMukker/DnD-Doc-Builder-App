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
