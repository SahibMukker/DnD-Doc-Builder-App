"""Phase 3b step 0: option rules_ids (picks from a class option list are features of their own),
starting-equipment item choices as open choices, and Deft Explorer's languages. SRD and fixture
data only; no resources needed."""
from __future__ import annotations

from pathlib import Path

import pytest

from dnd_doc_builder.characters.create import create
from dnd_doc_builder.characters.models import CHOICE_KEY_RE, CharacterFile
from dnd_doc_builder.characters.resolve import resolve
from dnd_doc_builder.content_yaml import dump
from dnd_doc_builder.rules.check import check_library, resolve_rules_id, rules_option
from dnd_doc_builder.rules.loader import load_rules
from dnd_doc_builder.rules.models import ClassOption, Option

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
QUICKENED = "srd-5.2.1:class:sorcerer/metamagic/quickened-spell"


@pytest.fixture(scope="module")
def srd():
    return load_rules()


@pytest.fixture(scope="module")
def fixture_rules():
    return load_rules(private=[FIXTURES / "rules"])


def character(cls, level, hit_die, species="srd-5.2.1:species:human", background="srd-5.2.1:background:sage",
              choices=None, subclass=None):
    return CharacterFile.model_validate({
        "name": "Test", "classes": [{"class": cls.title(), "level": level, "hit_die": hit_die}],
        "abilities": {a: 13 for a in ("str", "dex", "con", "int", "wis", "cha")}, "ac": {"value": 10},
        "build": {"class": f"srd-5.2.1:class:{cls}", "species": species, "background": background,
                  **({"subclass": subclass} if subclass else {})},
        "choices": {k: {"pick": v, "level": lv} for k, (v, lv) in (choices or {}).items()}})


# ---------------------------------------------------------------- option rules_ids
def test_an_option_list_option_has_a_rules_id(srd):
    e, f = resolve_rules_id(srd, QUICKENED)
    assert (e.id, f.id) == ("sorcerer", "metamagic")
    o = rules_option(srd, QUICKENED)
    assert isinstance(o, ClassOption) and o.name == "Quickened Spell" and o.list == "metamagic"
    with pytest.raises(KeyError, match="no option 'fast-spell'"):
        resolve_rules_id(srd, "srd-5.2.1:class:sorcerer/metamagic/fast-spell")
    # an inline option still resolves, and a rules_id with no option part has no option
    assert isinstance(rules_option(srd, "srd-5.2.1:class:cleric/divine-order/protector"), Option)
    assert rules_option(srd, "srd-5.2.1:class:sorcerer/metamagic") is None


def test_picked_options_are_features_and_the_rules_id_form_is_accepted(srd):
    key = "srd-5.2.1:class:sorcerer/metamagic/metamagic@2"
    c = character("sorcerer", 3, 6, choices={key: (["quickened-spell", QUICKENED.replace("quickened", "twinned")], 2)})
    r = resolve(c, srd, check_fields=False)
    assert r.conflicts == []
    picks = [(f.rid, f.level, f.origin, f.name) for f in r.features if f.rid.count("/") == 2]
    assert picks == [(QUICKENED, 2, "class", "Quickened Spell"),
                     ("srd-5.2.1:class:sorcerer/metamagic/twinned-spell", 2, "class", "Twinned Spell")]
    # something that isn't on the list is still refused, in either form
    c = character("sorcerer", 3, 6, choices={key: (["quickened-spell", "srd-5.2.1:class:sorcerer/metamagic/nope"], 2)})
    assert [x.code for x in resolve(c, srd, check_fields=False).conflicts] == ["pick"]


def test_fighting_style_picks_are_feats_and_need_nothing_new(srd):
    key = "srd-5.2.1:class:ranger/fighting-style/fighting-style"
    ch = resolve(character("ranger", 2, 10), srd, check_fields=False).choice(key)
    assert "druidic-warrior" in ch.allowed and "srd-5.2.1:feat:archery" in ch.allowed
    r = resolve(character("ranger", 2, 10, choices={key: (["srd-5.2.1:feat:archery"], 2)}), srd, check_fields=False)
    assert ("srd-5.2.1:feat:archery", 2) in r.feats
    assert [f.rid for f in r.features if "fighting-style/" in f.rid] == []      # the feat is the feature
    r = resolve(character("ranger", 2, 10, choices={key: (["druidic-warrior"], 2)}), srd, check_fields=False)
    assert [f.rid for f in r.features if "fighting-style/" in f.rid] == []      # inline: on the feature's card


def test_wrens_ward_techniques_are_features(fixture_rules):
    from dnd_doc_builder.content_yaml import load
    c = CharacterFile.model_validate(load(FIXTURES / "characters" / "tess-example" / "character.yaml").data)
    r = resolve(c, fixture_rules)
    assert r.conflicts == []
    assert sorted(f.rid for f in r.features if f.rid.count("/") == 2) == [
        f"fixture:class:warden/ward-techniques/{x}" for x in sorted(
            c.choices["fixture:class:warden/ward-techniques/ward-techniques"].pick)]


def test_check_library_matches_an_option_card(tmp_path):
    (tmp_path / "features").mkdir()
    (tmp_path / "features" / "sorcerer.yaml").write_text(dump({"source": "Sorcerer", "features": [
        {"name": "Quickened Spell", "rules_id": QUICKENED, "src": "Sorcerer 2", "text": "x"},
        {"name": "Wrong", "rules_id": "srd-5.2.1:class:sorcerer/metamagic/nope", "src": "Sorcerer 2", "text": "x"}]}),
        encoding="utf-8")
    out = check_library(tmp_path)
    assert any("'Quickened Spell'" in x and "feature metamagic (level 2): matches (rules_id)" in x for x in out)
    assert any("'Wrong'" in x and "no option 'nope'" in x and "not checked" in x for x in out)


# ---------------------------------------------------------------- starting-equipment item choices
BARD = "srd-5.2.1:class:bard"


def test_an_item_choice_opens_only_with_its_option(srd):
    r = resolve(character("bard", 1, 8, choices={f"{BARD}/starting-equipment": (["A"], 1)}), srd, check_fields=False)
    ch = r.choice(f"{BARD}/starting-equipment/a-1")
    assert CHOICE_KEY_RE.match(ch.key)
    assert ch.creation_only and ch.choose == 1 and "srd-5.2.1:tool:lute" in ch.allowed and len(ch.allowed) == 10
    r = resolve(character("bard", 1, 8, choices={f"{BARD}/starting-equipment": (["B"], 1)}), srd, check_fields=False)
    assert r.choice(f"{BARD}/starting-equipment/a-1") is None
    assert resolve(character("bard", 1, 8), srd, check_fields=False).choice(f"{BARD}/starting-equipment/a-1") is None


def bard_answers(**extra):
    return {"name": "Lark", "rules": "2024", "level": 1,
            "build": {"class": BARD, "species": "srd-5.2.1:species:human", "background": "srd-5.2.1:background:sage"},
            "abilities": {"method": "standard_array", "base": {"str": 8, "dex": 14, "con": 12, "int": 13, "wis": 10, "cha": 15},
                          "increases": [{"from": "srd-5.2.1:background:sage", "con": 1, "int": 1, "wis": 1}]},
            "hp": "average",
            "choices": {f"{BARD}/skills": ["performance", "persuasion", "deception"],
                        f"{BARD}/tools": ["srd-5.2.1:tool:flute", "srd-5.2.1:tool:lute", "srd-5.2.1:tool:drum"],
                        f"{BARD}/starting-equipment": ["A"],
                        "srd-5.2.1:feat:magic-initiate/cantrips": ["srd-5.2.1:spell:light", "srd-5.2.1:spell:prestidigitation"],
                        "srd-5.2.1:feat:magic-initiate/spell": ["srd-5.2.1:spell:magic-missile"],
                        "srd-5.2.1:feat:magic-initiate/ability": ["int"],
                        f"{BARD}/spellcasting/cantrips": ["srd-5.2.1:spell:vicious-mockery", "srd-5.2.1:spell:mage-hand"],
                        f"{BARD}/spellcasting/prepared": ["srd-5.2.1:spell:healing-word", "srd-5.2.1:spell:sleep",
                                                          "srd-5.2.1:spell:charm-person", "srd-5.2.1:spell:thunderwave"],
                        "srd-5.2.1:background:sage/equipment": ["B"],
                        "srd-5.2.1:species:human/skillful/grant-skills": ["insight"],
                        "srd-5.2.1:species:human/versatile/origin-feat": ["srd-5.2.1:feat:alert"],
                        "core/languages": ["srd-5.2.1:language:elvish", "srd-5.2.1:language:halfling"], **extra}}


def test_new_asks_for_the_item_and_writes_it(srd):
    d, problems = create(bard_answers(), srd)
    assert d is None and problems == [
        f"open choice {BARD}/starting-equipment/a-1: pick 1 (Bard: starting equipment A, item choice 1) from "
        "srd-5.2.1:tool:bagpipes, srd-5.2.1:tool:drum, srd-5.2.1:tool:dulcimer, srd-5.2.1:tool:flute, "
        "srd-5.2.1:tool:horn, srd-5.2.1:tool:lute, srd-5.2.1:tool:lyre, srd-5.2.1:tool:pan-flute …"]
    d, problems = create(bard_answers(**{f"{BARD}/starting-equipment/a-1": ["srd-5.2.1:tool:lute"]}), srd)
    assert problems == []
    assert {"id": "srd-5.2.1:tool:lute"} in d["equipment"]
    assert not any("note" in it and "one of:" in it["note"] for it in d["equipment"])      # no "first item + note"
    assert d["choices"][f"{BARD}/starting-equipment/a-1"] == {"pick": ["srd-5.2.1:tool:lute"], "level": 1}


def test_an_item_pick_not_on_the_list_is_a_conflict(srd):
    c = character("bard", 1, 8, choices={f"{BARD}/starting-equipment": (["A"], 1),
                                         f"{BARD}/starting-equipment/a-1": (["srd-5.2.1:weapon:longsword"], 1)})
    assert [x.code for x in resolve(c, srd, check_fields=False).conflicts] == ["pick"]


# ---------------------------------------------------------------- Deft Explorer's languages
DEFT = "srd-5.2.1:class:ranger/deft-explorer/languages"


def test_deft_explorer_leaves_out_known_languages(srd):
    c = character("ranger", 2, 10, choices={"core/languages": (["srd-5.2.1:language:elvish",
                                                                 "srd-5.2.1:language:dwarvish"], 1)})
    ch = resolve(c, srd, check_fields=False).choice(DEFT)
    ids = {x.split(":")[-1] for x in ch.allowed}
    assert ids.isdisjoint({"common", "elvish", "dwarvish"}) and {"draconic", "giant"} <= ids


def test_deft_explorer_picking_a_known_language_is_a_conflict(srd):
    c = character("ranger", 2, 10, choices={"core/languages": (["srd-5.2.1:language:elvish",
                                                                 "srd-5.2.1:language:dwarvish"], 1),
                                            DEFT: (["srd-5.2.1:language:elvish", "srd-5.2.1:language:giant"], 2)})
    r = resolve(c, srd, check_fields=False)
    assert [str(x) for x in r.conflicts] == [f"[language] {DEFT}: srd-5.2.1:language:elvish is already known from elsewhere"]
    assert {"elvish", "giant", "dwarvish", "common"} <= r.languages
