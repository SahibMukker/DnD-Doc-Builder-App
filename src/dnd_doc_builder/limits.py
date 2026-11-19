"""Size limit for character data files.

claude.ai projects can't save a file over ~45 KB, so every file that goes into a Claude project
(the character's data) should stay under 40 KB. Engine code and data aren't limited. Over the
limit is a warning, not an error: the file still builds, but it should be split (guides and v2
files into numbered parts, see parts.py).
"""
import warnings
from pathlib import Path

CHARACTER_FILE_LIMIT = 40 * 1024

# Files in a character folder that go into a Claude project.
CHARACTER_DATA_GLOBS = ("character.yaml", "official.yaml", "v2*.py", "guide*.py", "build_notes*.md",
                        "v2/*.yaml", "guide/*.yaml",
                        "library/**/*.yaml", "library/**/*.py", "library/**/*.md")


class CharacterFileSizeWarning(UserWarning):
    """A character data file is over CHARACTER_FILE_LIMIT."""


def oversized_files(folder):
    """[(relative path, size in bytes)] for character data files over the limit."""
    folder = Path(folder)
    seen, out = set(), []
    for pattern in CHARACTER_DATA_GLOBS:
        for p in sorted(folder.glob(pattern)):
            if p in seen or not p.is_file():
                continue
            seen.add(p)
            size = p.stat().st_size
            if size > CHARACTER_FILE_LIMIT:
                out.append((p.relative_to(folder).as_posix(), size))
    return out


def warn_oversized(folder, log=print):
    """Warn (log + CharacterFileSizeWarning) for each oversized character data file."""
    found = oversized_files(folder)
    for rel, size in found:
        msg = (f"{rel} is {size} bytes, over the {CHARACTER_FILE_LIMIT}-byte (40 KB) limit for "
               f"character data files (claude.ai projects can't save files over ~45 KB); split it into parts")
        log(f"WARNING: {msg}")
        warnings.warn(msg, CharacterFileSizeWarning, stacklevel=2)
    return found
