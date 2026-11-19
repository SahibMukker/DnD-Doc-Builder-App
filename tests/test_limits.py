"""The 40 KB limit applies to character data files only, and warns rather than fails."""
import pytest

from conftest import ELIAS_SLUG
from dnd_doc_builder.limits import CHARACTER_FILE_LIMIT, CharacterFileSizeWarning, oversized_files, warn_oversized


def test_only_character_data_files_count(tmp_path):
    big = "x" * (CHARACTER_FILE_LIMIT + 1)
    for name in ("official.yaml", "notes.txt", "official_map.json", "edited_sheet.pdf"):
        (tmp_path / name).write_text(big)
    for sub in ("v2", "guide", "library/features"):
        (tmp_path / sub).mkdir(parents=True)
    (tmp_path / "v2" / "09-spells.yaml").write_text(big)
    (tmp_path / "library" / "features" / "big.yaml").write_text(big)
    (tmp_path / "guide" / "01-x.yaml").write_text("x" * CHARACTER_FILE_LIMIT)   # exactly at the limit: fine
    assert [p for p, _ in oversized_files(tmp_path)] == ["official.yaml", "v2/09-spells.yaml", "library/features/big.yaml"]


def test_warns_not_fails(tmp_path):
    (tmp_path / "character.yaml").write_text("x" * (CHARACTER_FILE_LIMIT + 1))
    logged = []
    with pytest.warns(CharacterFileSizeWarning, match=rf"character\.yaml is {CHARACTER_FILE_LIMIT + 1} bytes, over the {CHARACTER_FILE_LIMIT}-byte"):
        warn_oversized(tmp_path, log=logged.append)
    assert logged and logged[0].startswith("WARNING: character.yaml")


def test_elias_yaml_content(content_1b):
    """Elias's converted content: every file under the limit (the 46.6 KB v2.py is now 24 files)."""
    assert oversized_files(content_1b / "characters" / ELIAS_SLUG) == []
