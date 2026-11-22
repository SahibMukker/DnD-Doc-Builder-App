"""Phase 3a step 3: `characters new` (characters/create.py), from the fixture answers files for an
invented Warden at levels 1 and 5 (tests/fixtures/answers/). No resources needed."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from dnd_doc_builder.characters.check import check_file
from dnd_doc_builder.characters.create import create
from dnd_doc_builder.characters.models import CharacterFile
from dnd_doc_builder.characters.resolve import resolve
from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.rules.loader import load_rules

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
ANSWERS = FIXTURES / "answers"


@pytest.fixture(scope="module")
def rules():
    return load_rules(private=[FIXTURES / "rules"])


def answers(level):
    return copy.deepcopy(load(ANSWERS / f"wren-level{level}.yaml").data)


def new(tmp_path, level, ans=None):
    path = ANSWERS / f"wren-level{level}.yaml"
    if ans is not None:
        path = tmp_path / "answers.yaml"
        path.write_text(dump(ans), encoding="utf-8")
    code = main(["characters", "new", "wren-example", "--answers", str(path), "--out", str(tmp_path / "out"),
                 "--private", str(FIXTURES / "rules"), "--campaigns", str(FIXTURES / "campaigns")])
    return code, tmp_path / "out" / "wren-example"


@pytest.mark.parametrize("level", [1, 5])
def test_create_validates_and_resolves_cleanly(tmp_path, rules, level):
    code, folder = new(tmp_path, level)
    assert code == 0
    data = load(folder / "character.yaml").data
    c = CharacterFile.model_validate(data)
    assert c.level == level and c.build.class_ == "fixture:class:warden"
    assert check_file(folder, rules) == ([], [])
    r = resolve(c, rules)
    assert r.open == [] and r.conflicts == [] and r.rulings_needed == []


def test_level_1_fields(rules):
    d, problems = create(answers(1), rules)
    assert problems == []
    assert d["classes"] == [{"class": "Warden", "level": 1, "hit_die": 8, "order": "Wanderer"}]
    assert d["abilities"]["wis"] == 17 and d["abilities"]["con"] == 14
    assert d["save_proficiencies"] == ["con", "wis"]
    assert d["skill_proficiencies"] == {"Medicine": "Ferryhand", "Nature": "Warden", "Perception": "Warden"}
    assert d["ac"] == {"value": 15, "parts": {"armor": 11, "shield": 2, "other": 0},
                       "equipped": {"armour": "leather-armor", "shield": "shield"}, "modes": {"no_shield": 13}}
    assert d["spellcasting"]["slots"] == {1: 2} and d["spellcasting"]["prepared_count"] == 1
    assert [x["name"] for x in d["spellcasting"]["cantrips"]] == ["Spark", "Glimmer"]
    assert [x["name"] for x in d["spellcasting"]["spells"]] == ["Steady Light"]
    assert d["proficiencies"] == {"armour": "light, medium, shields", "weapons": "simple, boathook",
                                  "tools": "rope-maker’s tools", "languages": "Common, Elvish, Halfling, Riverspeak",
                                  "senses": "Low light sight 30 ft"}
    assert d["money"]["gp"] == 13 and len(d["equipment"]) == 6
    assert "hp_max" not in d                    # fixed average: derived


def test_level_5_fields(rules):
    d, problems = create(answers(5), rules)
    assert problems == []
    assert d["classes"][0]["subclass"] == "Lantern Path" and d["class_line"] == "Warden (Lantern Path, Wanderer order)"
    assert d["abilities"]["wis"] == 18
    assert [x["name"] for x in d["spellcasting"]["spells"]] == ["Mend", "Steady Light", "River Call", "Lantern Ward"]
    assert d["spellcasting"]["spells"][0]["domain"] is True
    assert [f["name"] for f in d["feats"]] == ["River Sense", "Ability Score Improvement"]
    assert d["choices"]["fixture:class:warden/ability-score-improvement/feat@4"]["level"] == 4


def test_an_unanswered_choice_writes_nothing(tmp_path, capsys):
    ans = answers(5)
    ans["choices"].pop("fixture:class:warden/ward-techniques/ward-techniques")
    code, folder = new(tmp_path, 5, ans)
    out = capsys.readouterr().out
    assert code == 1 and not folder.exists()
    assert "open choice fixture:class:warden/ward-techniques/ward-techniques: pick 2" in out
    assert "nothing written" in out


@pytest.mark.parametrize("drop", ["fixture:class:warden/starting-equipment", "fixture:class:warden/spellcasting/prepared"])
def test_new_requires_starting_equipment_and_spells(rules, drop):
    ans = answers(1)
    ans["choices"].pop(drop)
    d, problems = create(ans, rules)
    assert d is None and any(drop in p for p in problems), problems


def test_a_missing_ability_increase_is_open(rules):
    ans = answers(1)
    ans["abilities"]["increases"] = []
    d, problems = create(ans, rules)
    assert d is None and any("fixture:background:ferryhand/grant-asi" in p for p in problems), problems


def test_an_unknown_key_is_refused(rules):
    ans = answers(1)
    ans["choices"]["fixture:class:warden/nope"] = ["x"]
    d, problems = create(ans, rules)
    assert d is None and problems == ["answers: fixture:class:warden/nope isn't a choice this build has"]


def test_rolled_hp(rules):
    ans = answers(5)
    ans["hp"] = {"method": "rolled", "rolls": {2: 6, 3: 1, 4: 8, 5: 3}}
    d, problems = create(ans, rules)
    assert problems == [] and d["hp_max"] == 8 + 2 + (6 + 2) + (1 + 2) + (8 + 2) + (3 + 2)


def test_an_existing_folder_isnt_overwritten(tmp_path, capsys):
    folder = tmp_path / "out" / "wren-example"
    folder.mkdir(parents=True)
    (folder / "notes.md").write_text("mine", encoding="utf-8")
    code, _ = new(tmp_path, 1)
    assert code == 1 and "isn't empty" in capsys.readouterr().out
    assert sorted(p.name for p in folder.iterdir()) == ["notes.md"]
