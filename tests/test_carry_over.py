"""Carry-over: what the player typed or ticked in their played v2 goes into a rebuilt v2.

The played v2 is generated here: Elias's approved v2 with known values filled in, as if after a
session at the table. Then the v2 is rebuilt from his live data with that played v2, with and
without --reset-play (long rest / level-up).
"""
import shutil

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from conftest import ELIAS_DOCS, LIVE_DATA
from dnd_doc_builder.render import build_documents

# These tests copy Elias's v2.py on purpose; its size warning is already reported by the main build.
pytestmark = pytest.mark.filterwarnings("ignore::dnd_doc_builder.limits.CharacterFileSizeWarning")

# What the player typed (text fields) ...
PLAYED_TEXT = {
    "CurrentHP": "21", "TempHP": "5",                 # hit points
    "Destiny1": "17", "Destiny2": "4",                # Touch of Destiny rolls
    "AidTargets": "Tess, Wren",
    "CP": "12", "SP": "7", "GP": "23",                # money
    "Weight": "190 lb", "Skin": "Pale, freckled",
}
# ... and ticked (checkboxes).
PLAYED_BOXES = [
    "DeathSuccess_1", "DeathFail_1", "DeathFail_2",   # death saves
    "1stSlot_1", "1stSlot_2", "2ndSlot_1",            # used spell slots
    "ChannelDivinity_1", "HealingHands_1", "CelestialRevelation_1", "TouchOfDestiny_1",  # resources
    "HitDice_1", "HitDice_2",
    "Inspiration_1",                                  # Heroic Inspiration
    "HealersKit_1", "HealersKit_2", "HealersKit_3",   # healer's kit uses
]
PLAYED = {**PLAYED_TEXT, **{b: "/Yes" for b in PLAYED_BOXES}}

# Cleared by a long rest / level-up; everything else played is kept.
RESET_ON_LONG_REST = {"CurrentHP", "TempHP", "Destiny1", "Destiny2", "AidTargets",
                      "DeathSuccess_1", "DeathFail_1", "DeathFail_2", "1stSlot_1", "1stSlot_2", "2ndSlot_1",
                      "ChannelDivinity_1", "HealingHands_1", "CelestialRevelation_1", "TouchOfDestiny_1",
                      "HitDice_1", "HitDice_2"}
KEPT_ON_LONG_REST = set(PLAYED) - RESET_ON_LONG_REST


def field_values(path):
    return {k: ("" if f.get("/V") is None else str(f.get("/V"))) for k, f in PdfReader(path).get_fields().items()}


def make_played_v2(approved, out):
    """Fill PLAYED into a copy of the approved v2, the way a PDF viewer saves a filled form."""
    w = PdfWriter(clone_from=PdfReader(approved))
    for page in w.pages:
        text = {}
        for a in page.get("/Annots", []):
            o = a.get_object()
            t = o.get("/T")
            if t in PLAYED_TEXT:
                text[t] = PLAYED_TEXT[t]
            elif t in PLAYED_BOXES:
                o[NameObject("/V")] = NameObject("/Yes")
                o[NameObject("/AS")] = NameObject("/Yes")
        if text:
            w.update_page_form_field_values(page, text, auto_regenerate=False)
    with open(out, "wb") as f:
        w.write(f)
    return out


@pytest.fixture
def elias_v2_folder(resources, tmp_path):
    folder = tmp_path / "elias"
    folder.mkdir()
    for name in ("character.yaml", "v2.py"):
        shutil.copy2(resources / LIVE_DATA / name, folder)
    return folder


@pytest.fixture
def played_v2(approved_dir, tmp_path):
    played = make_played_v2(approved_dir / ELIAS_DOCS["v2"], tmp_path / "played_v2.pdf")
    vals = field_values(played)
    assert {k: vals[k] for k in PLAYED} == PLAYED, "the played v2 fixture didn't take the values"
    return played


def rebuild(folder, played, skill_workdir, out, reset):
    log = []
    path = build_documents(folder, out, docs=["v2"], library_dirs=[skill_workdir / "library"],
                           campaign_dirs=[skill_workdir / "campaigns"], carry_from=played,
                           reset_play=reset, log=log.append)["v2"]
    return path, log


@pytest.fixture
def fresh_v2(elias_v2_folder, skill_workdir, tmp_path):
    """The v2 field values of a rebuild with no play state."""
    path = build_documents(elias_v2_folder, tmp_path / "fresh", docs=["v2"],
                           library_dirs=[skill_workdir / "library"],
                           campaign_dirs=[skill_workdir / "campaigns"], log=lambda *a: None)["v2"]
    return field_values(path)


def test_carry_without_reset(elias_v2_folder, played_v2, skill_workdir, fresh_v2, tmp_path):
    path, log = rebuild(elias_v2_folder, played_v2, skill_workdir, tmp_path / "out", reset=False)
    new = field_values(path)
    assert {k: new[k] for k in PLAYED} == PLAYED, "not every typed / ticked value was carried"
    untouched = set(new) - set(PLAYED)
    assert {k: new[k] for k in untouched} == {k: fresh_v2[k] for k in untouched}

    assert f"carried {len(PLAYED)} field(s) from played_v2.pdf" in log
    for name in PLAYED:
        assert any(line.startswith(f"  {name}: ") for line in log), f"report doesn't list {name}"
    assert not any(line.startswith("reset for") for line in log)
    # money / weight / skin typed on the v2 are reported so they can go into character.yaml
    report = "\n".join(log)
    for line in ("money.gp: character.yaml has 16, the player's sheet has 23",
                 "details.weight: character.yaml has (blank), the player's sheet has 190 lb"):
        assert line in report


def test_carry_with_reset(elias_v2_folder, played_v2, skill_workdir, fresh_v2, tmp_path):
    path, log = rebuild(elias_v2_folder, played_v2, skill_workdir, tmp_path / "out", reset=True)
    new = field_values(path)
    # cleared: back to what a fresh build has (current HP = the maximum, boxes unticked, rolls blank)
    assert {k: new[k] for k in RESET_ON_LONG_REST} == {k: fresh_v2[k] for k in RESET_ON_LONG_REST}
    assert new["CurrentHP"] == "35" and new["Destiny1"] == "" and new["HitDice_1"] == "/Off"
    # kept: money, weight, skin, Heroic Inspiration, healer's kit uses
    assert {k: new[k] for k in KEPT_ON_LONG_REST} == {k: PLAYED[k] for k in KEPT_ON_LONG_REST}

    assert f"carried {len(KEPT_ON_LONG_REST)} field(s) from played_v2.pdf" in log
    for name in KEPT_ON_LONG_REST:
        assert any(line.startswith(f"  {name}: ") for line in log), f"report doesn't list {name}"
    assert f"reset for a long rest / level-up: {', '.join(sorted(RESET_ON_LONG_REST))}" in log
