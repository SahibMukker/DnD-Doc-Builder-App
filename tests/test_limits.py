"""The 40 KB limit applies to character data files only, and warns rather than fails."""
import pytest

from conftest import LIVE_DATA
from dnd_doc_builder.limits import CHARACTER_FILE_LIMIT, CharacterFileSizeWarning, oversized_files, warn_oversized


def test_only_character_data_files_count(tmp_path):
    big = "x" * (CHARACTER_FILE_LIMIT + 1)
    for name in ("guide_2.py", "v2.py", "notes.txt", "official_map.json", "edited_sheet.pdf"):
        (tmp_path / name).write_text(big)
    (tmp_path / "library" / "features").mkdir(parents=True)
    (tmp_path / "library" / "features" / "big.yaml").write_text(big)
    (tmp_path / "guide.py").write_text("x" * CHARACTER_FILE_LIMIT)   # exactly at the limit: fine
    assert [p for p, _ in oversized_files(tmp_path)] == ["v2.py", "guide_2.py", "library/features/big.yaml"]


def test_warns_not_fails(tmp_path):
    (tmp_path / "v2.py").write_text("x" * (CHARACTER_FILE_LIMIT + 1))
    logged = []
    with pytest.warns(CharacterFileSizeWarning, match=rf"v2\.py is {CHARACTER_FILE_LIMIT + 1} bytes, over the {CHARACTER_FILE_LIMIT}-byte"):
        warn_oversized(tmp_path, log=logged.append)
    assert logged and logged[0].startswith("WARNING: v2.py")


def test_elias_live_data(resources):
    """Known: Elias's v2.py (~46.6 KB) is over the limit until Sahib splits it; nothing else is."""
    assert [p for p, _ in oversized_files(resources / LIVE_DATA)] == ["v2.py"]
