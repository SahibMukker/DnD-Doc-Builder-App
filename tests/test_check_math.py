"""check_math: derived numbers, AC / HP / Hit Dice data checks, and stale DC / spell attack /
AC / HP / Hit Dice mentions found with pypdf."""
import shutil
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import ELIAS_DOCS, ELIAS_SLUG, LIVE_DATA
from dnd_doc_builder import check_math
from dnd_doc_builder.common import Character


def test_flags_only_numbers_that_differ():
    ch = SimpleNamespace(dc=15, atk=7)
    text = "Spell save DC 13, spell attack +5. Now DC 15 and Spell attack +7."
    hits = check_math.mentions_to_review(ch, text)
    assert [(h.label, h.value) for h in hits] == [("DC", "13"), ("spell attack", "+5")]
    assert "Spell save DC 13" in hits[0].context


# ---------------------------------------------------------------- data checks
def char(tmp_path, ac="{value: 18}", extra="", con=17, dex=11, level=4):
    d = tmp_path / "c"
    d.mkdir(parents=True, exist_ok=True)
    (d / "character.yaml").write_text(textwrap.dedent(f"""\
        name: Test Person
        classes: [{{class: Cleric, level: {level}, hit_die: 8}}]
        abilities: {{str: 15, dex: {dex}, con: {con}, int: 9, wis: 20, cha: 9}}
        ac: {ac}
        """) + extra, encoding="utf-8")
    return Character(d)


@pytest.mark.parametrize("ac, dex, problem", [
    ("{value: 18, parts: {armor: 16, dex_cap: 0, shield: 2}}", 11, None),
    ("{value: 18, parts: {armor: 16, dex_cap: 0, shield: 2}}", 7, None),            # heavy: a Dex penalty doesn't count either
    ("{value: 17, parts: {armor: 14, dex_cap: 2, shield: 0, other: 1}}", 16, None),  # medium: Dex +3 capped at +2
    ("{value: 18, parts: {armor: 14, dex_cap: 2}}", 16, "add up to 16"),
    ("{value: 14, parts: {armor: 11}}", 16, None),                                   # light: no cap, Dex +3
    ("{value: 18, parts: {armor: 16, dex_cap: 0, shield: 2, ring: 1}}", 11, "unknown part"),
    ("{value: 18, parts: {armor: '16', dex_cap: 0, shield: 2}}", 11, "whole numbers"),
    ("{value: 18, modes: {Two-Handed: 16}}", 11, "snake_case"),
    ("{value: 18, modes: {two_handed: '16'}}", 11, "whole number"),
])
def test_check_ac(tmp_path, ac, dex, problem):
    problems = check_math.check_ac(char(tmp_path, ac=ac, dex=dex))
    if problem is None:
        assert problems == []
    else:
        assert any(problem in p for p in problems), problems


def test_check_hp(tmp_path):
    assert check_math.check_hp(char(tmp_path / "a")) == []                       # fixed average: nothing stated
    assert char(tmp_path / "a").hp_range() == (8 + 3 + 3 * 4, 8 + 3 + 3 * 11)     # d8, Con +3, level 4
    assert check_math.check_hp(char(tmp_path / "b", extra="hp_max: 30\n")) == []
    (p,) = check_math.check_hp(char(tmp_path / "c", extra="hp_max: 50\n"))
    assert "outside what 4d8 can roll (23-44" in p
    assert check_math.check_hp(char(tmp_path / "d", extra="hp_max: 20\n")) != []
    low = char(tmp_path / "e", con=3, extra="hp_max: 7\n")                     # Con -4: at least 1 HP a level
    assert low.hp_range() == (4 + 3, 4 + 3 * 4) and check_math.check_hp(low) == []


def test_check_hit_dice(tmp_path):
    assert check_math.check_hit_dice(char(tmp_path)) == []
    ch = char(tmp_path / "b")
    ch.classes.append({"class": "Fighter", "level": 1, "hit_die": 10})
    assert ch.hit_dice == "4d8 + 1d10" and check_math.check_hit_dice(ch) != []   # 5 dice, level still 4 (stale)


def test_scan_ac_hp_hit_dice(tmp_path):
    ch = char(tmp_path, ac="{value: 18, modes: {two_handed: 16, shield_of_faith: 20}}")
    text = ("AC 18 now, 16 two-handed, AC 20 with Shield of Faith, +2 AC from it. Plate: AC 19. "
            "Armour Class 17. Hit Points 35, HP 43 at level 5. Heals 20 HP. 35 HP max. 4d8 Hit Dice, Hit Dice (d8) 5.")
    hits = {(h.label, h.value) for h in check_math.mentions_to_review(ch, text)}
    assert hits == {("AC", "19"), ("AC", "17"), ("HP", "43"), ("Hit Dice", "5d8")}


def test_ac_mode_template(tmp_path):
    ch = char(tmp_path, ac="{value: 18, modes: {two_handed: 16}}")
    assert ch.t("{{ac}} / {{ac_modes.two_handed}}") == "18 / 16"


# ---------------------------------------------------------------- Elias
@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_elias_approved_pdfs(resources, skill_workdir, approved_dir, content_1b):
    ch = Character(content_1b / "characters" / ELIAS_SLUG, library_dirs=[content_1b / "library"],
                   campaign_dirs=[content_1b / "campaigns"])
    lines, scanned = check_math.check_math(ch, approved_dir)
    assert "Spellcasting (Wisdom): DC 15 = 8 + 2 + 5;  attack +7" in lines
    assert "  AC 18 = armor 16 + Dex +0 (heavy armour: Dex not added) + shield 2 + other 0" in lines
    assert "  AC modes: two_handed 16, shield_of_faith 20" in lines
    assert not any(line.startswith("  !!") for line in lines), lines
    assert set(scanned) == set(ELIAS_DOCS.values())
    found = {name: {(h.label, h.value) for h in hits} for name, hits in scanned.items()}
    assert all(v != "15" for hits in found.values() for _, v in hits), "the current DC must not be flagged"
    # The official sheet's text is in form fields: grapple DC 12 and Necrotic Shroud DC 9.
    assert {("DC", "12"), ("DC", "9")} <= found[ELIAS_DOCS["official"]]
    assert ("DC", "9") in found[ELIAS_DOCS["v2"]]
    assert ("DC", "16") in found[ELIAS_DOCS["guide"]]   # the level 5 projection
    # AC 18 / 16 / 20 everywhere match ac.value and ac.modes; Hit Dice all match 4d8
    assert not any(label in ("AC", "Hit Dice") for hits in found.values() for label, _ in hits), found
    # HP: only the level-by-level checklist's projections (and a level-14 temp HP figure)
    assert {v for label, v in found[ELIAS_DOCS["guide"]] if label == "HP"} == {"43", "51", "59", "16"}


def test_live_data_without_ac_parts(resources, skill_workdir):
    ch = Character(resources / LIVE_DATA, library_dirs=[skill_workdir / "library"])
    assert "  AC 18 (no ac.parts: not checked)" in check_math.derived_numbers(ch)


# ---------------------------------------------------------------- ac.equipped (rules data lookup)
FIXTURE = Path(__file__).parent / "fixtures" / "characters" / "tess-example"


def fixture_with(tmp_path, equipped, **parts):
    """The fixture character (Chain Shirt: 13 + Dex max 2, and a Shield) with ac.equipped / parts changed."""
    from dnd_doc_builder.content_yaml import load, write
    d = tmp_path / "tess"
    shutil.copytree(FIXTURE, d)
    data = load(d / "character.yaml").data
    data["ac"]["parts"].update(parts)
    for k in [k for k, v in parts.items() if v is None]:
        del data["ac"]["parts"][k]
    if equipped is not None:
        data["ac"]["equipped"] = equipped
    write(d / "character.yaml", data)
    return Character(d)


def test_equipped_matching_parts_pass(tmp_path):
    assert check_math.check_equipped(fixture_with(tmp_path, {"armour": "Chain Shirt", "shield": "Shield"})) == []
    assert check_math.check_equipped(fixture_with(tmp_path / "ids", {"armour": "chain-shirt", "shield": "shield"})) == []
    assert check_math.check_equipped(fixture_with(tmp_path / "none", None)) == []      # nothing equipped: not checked


@pytest.mark.parametrize("equipped, parts, problem", [
    ({"armour": "Scale Mail", "shield": "Shield"}, {}, "ac.parts.armor is 13, but Scale Mail's base AC is 14"),
    ({"armour": "Chain Shirt", "shield": "Shield"}, {"dex_cap": 0}, "Chain Shirt is medium armour: dex_cap: 2"),
    ({"armour": "Chain Mail", "shield": "Shield"}, {"armor": 16}, "Chain Mail is heavy armour: dex_cap: 0"),
    ({"armour": "Leather Armor", "shield": "Shield"}, {"armor": 11},
     "Leather Armor is light armour: no dex_cap (the full Dex modifier)"),
    ({"armour": "Chain Shirt", "shield": "Shield"}, {"shield": 3}, "ac.parts.shield is 3, but Shield gives +2"),
    ({"armour": "Chain Shirt"}, {}, "ac.parts.shield is 2, but ac.equipped has no shield"),
    ({"armour": "Mithral Coat", "shield": "Shield"}, {}, "'Mithral Coat' isn't armour in the rules data"),
    ({"armour": "Shield", "shield": "Shield"}, {}, "Shield is a shield (put it under ac.equipped.shield)"),
    ({"armour": "Chain Shirt", "shield": "Chain Mail"}, {}, "Chain Mail isn't a shield"),
    ({"armour": "Chain Shirt", "shield": "Shield", "helm": "x"}, {}, "unknown key 'helm'"),
])
def test_equipped_mismatches(tmp_path, equipped, parts, problem):
    ch = fixture_with(tmp_path, equipped, **parts)
    problems = check_math.check_equipped(ch)
    assert any(problem in p for p in problems), problems
    assert any(problem in p for p in check_math.check_ac(ch))          # validate and check-math report it


def test_elias_equipped_matches_the_rules_data(content_1b):
    from conftest import yaml_build_args
    a = yaml_build_args(content_1b)
    ch = Character(a["folder"], library_dirs=a["library_dirs"], campaign_dirs=a["campaign_dirs"])
    assert ch.d["ac"]["equipped"] == {"armour": "Chain Mail", "shield": "Shield"}
    assert check_math.check_equipped(ch) == [] and check_math.check_ac(ch) == []
