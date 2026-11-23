"""Phase 3a step 1: the character.yaml models (characters/models.py), its JSON Schema, and the
checks that need no resolver (characters/check.py): the build, the names that must agree with
it, and the ability scores. The synthetic characters are invented."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from dnd_doc_builder.characters.check import check_file
from dnd_doc_builder.characters.models import CharacterFile, parse_choice_key
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.rules.loader import load_rules
from dnd_doc_builder.schema import character_schema_text

from conftest import ELIAS_SLUG

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
TESS = FIXTURES / "characters" / "tess-example"
FIXTURE_RULES = FIXTURES / "rules"


@pytest.fixture(scope="module")
def fixture_rules():
    return load_rules(private=[FIXTURE_RULES])


def tess_data():
    return copy.deepcopy(load(TESS / "character.yaml").data)


def check(tmp_path, data, rules):
    folder = tmp_path / "c"
    folder.mkdir(exist_ok=True)
    (folder / "character.yaml").write_text(dump(data), encoding="utf-8")
    return check_file(folder, rules)


# ---------------------------------------------------------------- the schema
def test_committed_character_schema_is_current():
    committed = (REPO / "docs" / "character.schema.json").read_text(encoding="utf-8")
    assert committed == character_schema_text(), \
        "regenerate: dnd-doc-builder characters schema --out docs/character.schema.json"


def test_the_fixture_validates_against_the_models(fixture_rules, tmp_path):
    c = CharacterFile.model_validate(load(TESS / "character.yaml").data)
    assert c.build.class_ == "fixture:class:warden" and c.abilities.method == "standard_array"
    assert check_file(TESS, fixture_rules) == ([], [])


def test_elias_validates_against_the_models(content_1b, private_rules):
    folder = content_1b / "characters" / ELIAS_SLUG
    c = CharacterFile.model_validate(load(folder / "character.yaml").data)
    assert c.abilities.method == "rolled"
    assert c.abilities.base == {"str": 15, "dex": 11, "con": 16, "int": 9, "wis": 17, "cha": 9}
    assert [i.from_ for i in c.abilities.increases] == ["phb-2024:background:hermit", "phb-2024:feat:war-caster@4"]
    rules = load_rules(private=[private_rules], campaign=content_1b / "campaigns" / "sallow")
    assert check_file(folder, rules) == ([], [])


def test_multiclassing_is_refused():
    d = tess_data()
    d["classes"].append({"class": "Fighter", "level": 1, "hit_die": 10})
    with pytest.raises(ValidationError, match="multiclassing isn't supported in v1"):
        CharacterFile.model_validate(d)


@pytest.mark.parametrize("key, ok", [
    ("srd-5.2.1:class:cleric/skills", True),
    ("srd-5.2.1:class:cleric/divine-order/divine-order", True),
    ("srd-5.2.1:class:cleric/ability-score-improvement/feat@4", True),
    ("srd-5.2.1:feat:ability-score-improvement/grant-asi@8", True),
    ("srd-5.2.1:class:cleric/spellcasting/cantrips", True),
    ("core/languages", True),
    ("cleric/skills", False),
    ("srd-5.2.1:class:cleric", False),
    ("srd-5.2.1:class:cleric/skills@0", False),
    ("srd-5.2.1:class:Cleric/skills", False),
])
def test_choice_key_grammar(key, ok):
    d = tess_data()
    d["choices"] = {key: {"pick": ["x"], "level": 1}}
    if ok:
        CharacterFile.model_validate(d)
    else:
        with pytest.raises(ValidationError, match="choice key"):
            CharacterFile.model_validate(d)


def test_parse_choice_key():
    assert parse_choice_key("srd-5.2.1:class:cleric/ability-score-improvement/feat@4") == {
        "owner": "srd-5.2.1:class:cleric/ability-score-improvement", "rid": "srd-5.2.1:class:cleric",
        "feature": "ability-score-improvement", "choice": "feat", "level": 4}
    assert parse_choice_key("core/languages")["owner"] == "core"


# ---------------------------------------------------------------- the old names-only form
def test_names_only_form_loads_with_a_warning_per_name(tmp_path, fixture_rules):
    d = tess_data()
    for k in ("build", "choices", "rulings"):
        d.pop(k)
    for k in ("method", "base", "increases"):
        d["abilities"].pop(k)
    errors, warnings = check(tmp_path, d, fixture_rules)
    assert errors == []
    assert [w.split(": ", 1)[1].split(" has no rules_id")[0] for w in warnings] == [
        "class 'Warden'", "subclass 'Lantern Path'", "species 'Fenling'", "background 'Ferryhand'"]


# ---------------------------------------------------------------- the build
@pytest.mark.parametrize("change, message", [
    (lambda d: d["classes"][0].update({"class": "Seeker"}), "class 'Seeker' doesn't agree with build.class fixture:class:warden (Warden)"),
    (lambda d: d.update({"species": "Human"}), "species 'Human' doesn't agree with build.species"),
    (lambda d: d["classes"][0].update({"hit_die": 10}), "hit_die 10 but Warden's hit die is 8"),
    (lambda d: d["build"].update({"subclass": "srd-5.2.1:subclass:life-domain"}), "Life Domain is a cleric subclass, not warden"),
    (lambda d: d["build"].pop("subclass"), "subclass 'Lantern Path' but no build.subclass"),
])
def test_build_disagreements_are_errors(tmp_path, fixture_rules, change, message):
    d = tess_data()
    change(d)
    errors, _ = check(tmp_path, d, fixture_rules)
    assert any(message in e for e in errors), errors


def test_an_unresolved_build_id_is_a_warning(tmp_path, fixture_rules):
    d = tess_data()
    d["build"]["species"] = "phb-2024:species:fenling"
    errors, warnings = check(tmp_path, d, fixture_rules)
    assert errors == [] and any("build.species 'phb-2024:species:fenling' isn't in the rules data" in w for w in warnings)


# ---------------------------------------------------------------- ability scores
def _abilities(d, **base):
    d["abilities"]["base"].update(base)


@pytest.mark.parametrize("change, message", [
    (lambda d: _abilities(d, wis=14), "wis is 17, but base 14 + increases = 16"),
    (lambda d: (_abilities(d, wis=16, str=12), d["abilities"].update({"wis": 18, "str": 13})),
     "isn't the standard array"),
    (lambda d: d["abilities"].update({"method": "rolled", "base": {**d["abilities"]["base"], "cha": 2}}), "rolled scores are 3-18"),
    (lambda d: (d["abilities"].update({"wis": 21}), d["abilities"]["increases"].append(
        {"from": "fixture:background:ferryhand", "wis": 4})), "wis 21 is over 20"),
])
def test_ability_score_checks(tmp_path, fixture_rules, change, message):
    d = tess_data()
    change(d)
    errors, _ = check(tmp_path, d, fixture_rules)
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("base, over", [({"str": 15, "dex": 15, "con": 15, "int": 8, "wis": 8, "cha": 8}, False),
                                        ({"str": 15, "dex": 15, "con": 15, "int": 9, "wis": 8, "cha": 8}, True)])
def test_point_buy_budget(tmp_path, fixture_rules, base, over):
    d = tess_data()
    d["abilities"]["method"] = "point_buy"
    d["abilities"]["base"] = base
    errors, _ = check(tmp_path, d, fixture_rules)
    assert any("point buy costs 28 points, over 27" in e for e in errors) == over, errors


def test_an_epic_boon_allows_a_score_over_20(tmp_path, fixture_rules):
    d = tess_data()
    d["abilities"]["wis"] = 21
    d["abilities"]["increases"].append({"from": "srd-5.2.1:feat:boon-of-fate@19", "wis": 4})
    errors, _ = check(tmp_path, d, fixture_rules)
    assert not any("over 20" in e for e in errors), errors
