"""Multi-part content files: guide.py + guide_2.py + guide_3.py ..., v2.py + v2_2.py ...

There is one layout. The first file (guide.py / v2.py) ends with a loader block that runs its
parts in order, in its own namespace, e.g. the end of Elias's guide.py:

    import os as _os
    for _part in ("guide_2.py", "guide_3.py"):
        with open(_os.path.join(_os.path.dirname(__file__), _part), encoding="utf-8") as _f:
            exec(compile(_f.read(), _part, "exec"))

The engine runs only the first file (render.run_content) and never runs part files itself, so a
part can't run twice. Because the engine can't see which parts the tail will load, it checks the
next best thing before building: every part file next to the first file must be named in it.
"""
import re
from pathlib import Path


class MissingPartError(Exception):
    """A part file exists but the first file's loader block doesn't name it."""


def part_files(first):
    """The part files next to `first` (e.g. guide.py -> guide_2.py, guide_3.py, ...), in numeric
    order (guide_10.py comes after guide_2.py)."""
    first = Path(first)
    pat = re.compile(rf"^{re.escape(first.stem)}_(\d+){re.escape(first.suffix)}$")
    found = []
    for p in first.parent.iterdir():
        m = pat.match(p.name)
        if m and p.is_file():
            found.append((int(m.group(1)), p))
    return [p for _, p in sorted(found)]


def mentions(source, filename):
    """True if `filename` appears in `source` as a whole name (guide_2.py doesn't count inside
    guide_22.py or my_guide_2.py)."""
    return re.search(rf"(?<![\w.-]){re.escape(filename)}(?![\w])", source) is not None


def validate_parts(first):
    """Raise MissingPartError if a part file next to `first` isn't named in `first`."""
    first = Path(first)
    parts = part_files(first)
    if not parts:
        return []
    source = first.read_text(encoding="utf-8")
    missing = [p.name for p in parts if not mentions(source, p.name)]
    if missing:
        raise MissingPartError(
            f"{first.name} doesn't load {', '.join(missing)}: every part next to it must be listed in "
            f"its loader block (the tail at the end of {first.name}), or the part would be silently "
            f"left out. Add {' and '.join(repr(m) for m in missing)} to the loader block's list, "
            f"or remove the file.")
    return parts
