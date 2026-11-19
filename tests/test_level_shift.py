"""Level-shift test: faithfulness at numbers other than Elias's own.

A zero story diff at level 4 can't show a number that the Python content computed but the YAML
holds as a literal (both print the level 4 value). So Elias is shifted: level 5 and every ability
score changed, so the proficiency bonus, every modifier, save, skill, DC, attack, slot count and
HP move. Both content paths are built with the shifted character and their stories compared.

Every difference must be a spot listed in content-1b/level-shift-expected.yaml: a number the
YAML templates on purpose where the Python content had a literal (Phase 1b steps 5 and 8).
Spots are "<folder>/<file> block <n>: <path inside the block's flowables>", no text. Any other
difference fails, and so does a listed spot that no longer differs.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

import story
from conftest import ELIAS_SLUG, LIVE_DATA

EXPECTED_FILE = "level-shift-expected.yaml"

# The shift. Str/Dex/Con/Int/Cha +2 move those modifiers by one; Wis -4 (20 -> 16: +5 -> +3) so that
# with the proficiency bonus going +2 -> +3 at level 5 the spell DC and attack still move (Wis -2
# would cancel it: DC 15 either way). Level 5 also moves hit dice and HP. The data a level-up changes by
# hand moves too: a 3rd-level slot, the prepared count, and AC / speed (so {{ac}} / {{speed}} show).
SHIFT_LEVEL = 5
SHIFT_ABILITIES = {"str": 2, "dex": 2, "con": 2, "int": 2, "wis": -4, "cha": 2}
SHIFT_SLOTS = {3: 2}
SHIFT_PREPARED = 9
SHIFT_AC = 1
SHIFT_SPEED = 5


def shift_character(data: dict) -> dict:
    d = yaml.safe_load(yaml.safe_dump(data))          # deep copy
    assert len(d["classes"]) == 1
    d["classes"][0]["level"] = SHIFT_LEVEL
    for a, n in SHIFT_ABILITIES.items():
        d["abilities"][a] += n
    sc = d["spellcasting"]
    sc["slots"] = {**{int(k): v for k, v in sc["slots"].items()}, **SHIFT_SLOTS}
    sc["prepared_count"] = SHIFT_PREPARED
    ac = d["ac"]
    ac["value"] += SHIFT_AC
    for part in ("other",):
        if "parts" in ac:
            ac["parts"][part] = ac["parts"].get(part, 0) + SHIFT_AC
    for k in list((ac.get("modes") or {})):
        ac["modes"][k] += SHIFT_AC
    d["speed"] = d.get("speed", 30) + SHIFT_SPEED
    return d


def write_shifted(src_yaml: Path, dst: Path) -> Path:
    from dnd_doc_builder.content_yaml import load_data
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "character.yaml").write_text(
        yaml.safe_dump(shift_character(load_data(src_yaml)), sort_keys=False, allow_unicode=True),
        encoding="utf-8")
    return dst


def record(folder, lib, camp, out):
    from dnd_doc_builder.render import build_documents
    with story.recording(build=False) as rec:
        build_documents(folder, out, docs=["v2", "guide"], library_dirs=[lib], campaign_dirs=[camp], log=lambda *a: None)
    assert {"v2", "guide"} <= set(rec)
    return rec


@pytest.fixture(scope="session")
def shifted_yaml(content_1b, tmp_path_factory):
    """Elias's YAML content built with the shifted character (a story recording)."""
    char_yaml = content_1b / "characters" / ELIAS_SLUG / "character.yaml"
    ym = write_shifted(char_yaml, tmp_path_factory.mktemp("shift_yaml") / ELIAS_SLUG)
    for doc in ("v2", "guide"):
        shutil.copytree(content_1b / "characters" / ELIAS_SLUG / doc, ym / doc)
    return record(ym, content_1b / "library", content_1b / "campaigns", tmp_path_factory.mktemp("shift_out_yaml"))


@pytest.fixture(scope="session")
def shifted_stories(resources, skill_workdir, content_1b, shifted_yaml, tmp_path_factory):
    """{"python": rec, "yaml": rec}: both content paths, built with the shifted character."""
    char_yaml = content_1b / "characters" / ELIAS_SLUG / "character.yaml"
    py = write_shifted(char_yaml, tmp_path_factory.mktemp("shift_py") / ELIAS_SLUG)
    for pattern in ("v2*.py", "guide*.py"):
        for f in (resources / LIVE_DATA).glob(pattern):
            shutil.copy2(f, py / f.name)
    rec = record(py, skill_workdir / "library", skill_workdir / "campaigns", tmp_path_factory.mktemp("shift_out_py"))
    return {"python": rec, "yaml": shifted_yaml}


def shift_spots(shifted: dict) -> dict[str, list[str]]:
    py, ym = shifted["python"], shifted["yaml"]
    return {doc: story.diff_spots(py[doc], ym[doc], ym.spans.get(doc)) for doc in ("v2", "guide")}


def test_shift_moves_every_derived_number(resources, content_1b, tmp_path):
    """Sanity check on the shift itself: every number the content can template moves."""
    from dnd_doc_builder.common import ABILS, SKILLS, Character
    folder = content_1b / "characters" / ELIAS_SLUG
    a = Character(folder)
    b = Character(write_shifted(folder / "character.yaml", tmp_path / ELIAS_SLUG))
    assert a.level == 4 and b.level == SHIFT_LEVEL
    for name in ("pb", "dc", "atk", "hp_max", "hit_dice", "initiative"):
        assert getattr(a, name) != getattr(b, name), name
    for ab in ABILS:
        assert a.mod[ab] != b.mod[ab] and a.save[ab] != b.save[ab], ab
    for skill, _ in SKILLS:
        assert a.skill_bonus(skill) != b.skill_bonus(skill), skill
    assert a.ns()["slots"] != b.ns()["slots"] and a.ns()["prepared"] != b.ns()["prepared"]


@pytest.mark.parametrize("doc", ["v2", "guide"])
def test_level_shift_differences_are_expected(doc, shifted_stories, content_1b):
    expected_path = content_1b / EXPECTED_FILE
    if not expected_path.exists():
        pytest.fail(f"{expected_path} is missing; the differences found were:\n"
                    + "\n".join(shift_spots(shifted_stories)[doc]))
    from dnd_doc_builder.content_yaml import load_data
    expected = load_data(expected_path).get(doc) or []
    found = shift_spots(shifted_stories)[doc]
    unexpected = [s for s in found if s not in expected]
    gone = [s for s in expected if s not in found]
    assert not unexpected and not gone, (
        f"{doc}: level-shift differences don't match {EXPECTED_FILE}\n"
        + "".join(f"  unexpected: {s}\n" for s in unexpected)
        + "".join(f"  expected but not found: {s}\n" for s in gone))


def test_shifted_yaml_matches_snapshot(shifted_yaml, snapshot_dir, update_snapshots):
    """The shifted YAML build against content-1b/snapshots/elias-shifted.json."""
    import snapshots
    d = snapshots.compare(snapshot_dir / "elias-shifted.json", shifted_yaml, update_snapshots)
    assert d == [], "\n".join(d)
