"""Phase 3a step 2: the resolver (characters/resolve.py). The fixture tests need no resources;
Elias's and the party smoke builds read the private layer and the campaign by path and skip
without them. The smoke builds use option ids only, no player data."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from dnd_doc_builder.characters.models import CharacterFile
from dnd_doc_builder.characters.resolve import ResolveError, choices_lines, resolve, to_data
from dnd_doc_builder.content_yaml import load
from dnd_doc_builder.rules.loader import load_rules
from dnd_doc_builder.validate import validate

from conftest import ELIAS_SLUG

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
TESS = FIXTURES / "characters" / "tess-example"


@pytest.fixture(scope="module")
def fixture_rules():
    return load_rules(private=[FIXTURES / "rules"])


def tess(**changes):
    d = copy.deepcopy(load(TESS / "character.yaml").data)
    for k, fn in changes.items():
        fn(d)
    return CharacterFile.model_validate(d)


def codes(r):
    return [c.code for c in r.conflicts]


# ---------------------------------------------------------------- the two characters
def test_the_fixture_resolves_with_no_open_choices_and_no_conflicts(fixture_rules):
    r = resolve(tess(), fixture_rules)
    assert r.open == [] and r.conflicts == [] and r.rulings_needed == [] and r.notes == []
    assert r.edition_notes == []                       # fixture entries have no edition
    assert {f.rid for f in r.features} >= {"fixture:class:warden/kindle", "fixture:subclass:lantern-path/keepers-watch",
                                           "fixture:species:fenling/riverborn", "srd-5.2.1:feat:grappler"}
    assert r.spellcasting["slots"] == {1: 4, 2: 2} and r.columns == {"kindle": 2, "cantrips": 1, "prepared": 2}
    assert r.uses == [{"rid": "fixture:class:warden/kindle", "name": "Kindle", "count": 2, "recharge": "long",
                       "regain": None}]
    assert r.choice("core/languages").ruled                   # the Hollow ruling


def test_elias_resolves_with_no_open_choices_and_no_conflicts(content_1b, private_rules):
    c = CharacterFile.model_validate(load(content_1b / "characters" / ELIAS_SLUG / "character.yaml").data)
    r = resolve(c, load_rules(private=[private_rules], campaign=content_1b / "campaigns" / "sallow"))
    assert r.open == [] and r.conflicts == [] and r.rulings_needed == [] and r.edition_notes == []
    # Celestial is a rare language: the DM approved it (3c, Nov 25 2026; it was `by: player` before)
    assert r.notes == [] and r.rulings_pending == []
    (ruling,) = c.rulings
    assert (ruling.about, ruling.by, ruling.status, ruling.date) == ("core/languages", "dm", "settled", "2026-11-25")
    # 3c: his equipment by rules_id; the holy symbol is the worn amulet (no hand needed)
    amulet = [it for it in c.equipment if it.id == "srd-5.2.1:gear:holy-symbol-amulet"]
    assert len(amulet) == 1 and amulet[0].equipped
    assert {it.id for it in c.equipment} >= {"srd-5.2.1:armour:chain-mail", "srd-5.2.1:weapon:longsword",
                                              "srd-5.2.1:armour:shield"}
    assert r.spellcasting["slots"] == {1: 4, 2: 3} and r.spellcasting["prepared"] == 7
    assert sorted(r.always_prepared) == ["aid", "bless", "cure-wounds", "lesser-restoration"]
    assert [x for x, _ in r.feats] == ["phb-2024:feat:war-caster", "phb-2024:feat:healer"]
    assert r.choice("srd-5.2.1:class:cleric/ability-score-improvement/feat@4").answer == ["phb-2024:feat:war-caster"]


def test_validate_reports_conflicts_as_errors_and_open_choices_as_warnings(tmp_path):
    import shutil
    dst = tmp_path / "tess"
    shutil.copytree(TESS, dst)
    d = load(dst / "character.yaml").data
    d["save_proficiencies"] = ["wis"]
    d["choices"].pop("fixture:class:warden/ward-techniques/ward-techniques")
    from dnd_doc_builder.content_yaml import dump
    (dst / "character.yaml").write_text(dump(d), encoding="utf-8")
    rep = validate(dst, library_dirs=[FIXTURES / "library"], campaign_dirs=[FIXTURES / "campaigns"],
                   private_rules=[FIXTURES / "rules"])
    assert [e for e in rep.errors if "conflict" in e] == [
        "character.yaml: conflict [save] save_proficiencies ['wis']; the rules give ['con', 'wis']"]
    assert rep.warnings == ["character.yaml: open choice fixture:class:warden/ward-techniques/ward-techniques: "
                            "pick 2 (Warden: Ward Techniques)"]


def test_no_build_cant_be_resolved(fixture_rules):
    d = copy.deepcopy(load(TESS / "character.yaml").data)
    d.pop("build")
    with pytest.raises(ResolveError, match="no build"):
        resolve(CharacterFile.model_validate(d), fixture_rules)


# ---------------------------------------------------------------- one test per conflict type
def _set(path, value):
    def fn(d):
        *head, last = path
        for k in head:
            d = d[k]
        d[last] = value
    return fn


def _pick(key, pick):
    return lambda d: d["choices"][key].update({"pick": pick})


@pytest.mark.parametrize("change, code, text", [
    (_set(["save_proficiencies"], ["wis", "dex"]), "save", "the rules give ['con', 'wis']"),
    (lambda d: d["skill_proficiencies"].update({"Stealth": "Warden"}), "skill", "Stealth: proficient, but no grant"),
    (lambda d: d["skill_proficiencies"].pop("Medicine"), "skill", "Medicine: Ferryhand grants it"),
    (_set(["expertise"], ["Insight"]), "expertise", "the choices give []"),
    (_set(["proficiencies", "armour"], "light, medium, heavy, shields"), "proficiency", "'heavy' isn't explained"),
    (_set(["proficiencies", "weapons"], "simple"), "proficiency", "the rules give 'boathook'"),
    (_set(["proficiencies", "tools"], "rope-maker's tools, thieves' tools"), "proficiency", "'thieves-tools' isn't explained"),
    (_set(["proficiencies", "languages"], "Common, Riverspeak, Orc"), "language", "'orc' isn't explained"),
    (_set(["proficiencies", "senses"], "Darkvision 60 ft"), "sense", "the rules give {'low light sight': 30}"),
    (_set(["speed"], 35), "speed", "speed 35; the rules give 30"),
    (_set(["spellcasting", "slots"], {1: 4, 2: 3}), "slots", "gives {1: 4, 2: 2}"),
    (_set(["spellcasting", "prepared_count"], 3), "prepared", "prepared_count 3; the table gives 2"),
    (lambda d: d["spellcasting"]["cantrips"].append({"name": "Spark Two"}), "cantrips", "2 cantrips from the class"),
    (lambda d: d["spellcasting"]["cantrips"].pop(1), "cantrips", "grants the Glimmer cantrip"),
    (lambda d: d["spellcasting"]["spells"][0].update({"domain": False}), "always-prepared", "Mend: always prepared"),
    (lambda d: d["spellcasting"]["spells"][1].update({"level": 3}), "spell", "level 3, but the highest slot"),
    (_pick("fixture:class:warden/skills", ["insight", "stealth"]), "pick", "stealth isn't one of the allowed picks"),
    (_pick("fixture:class:warden/skills", ["insight"]), "pick", "1 picked, the rules say 2"),
    (lambda d: (d["abilities"].update({"str": 11, "dex": 11}), d["abilities"]["base"].update({"str": 10, "dex": 11})),
     "prerequisite", "Grappler (fixture:class:warden/ability-score-improvement/feat@4): needs Strength or Dexterity 13+"),
    (lambda d: d["abilities"]["increases"][0].update({"wis": 3, "con": None}), "increase", "isn't 3 points"),
    (lambda d: d["abilities"]["increases"].append({"from": "fixture:species:fenling", "cha": 1}), "increase",
     "no ability increase in the build comes from there"),
    (lambda d: d["classes"][0].update({"order": "Wanderer"}), "order", "the Lantern Bearer pick is Keeper"),
    (lambda d: d.update({"feats": [{"name": "Alert"}]}), "feat", "the build doesn't take this feat"),
    (lambda d: d["classes"][0].update({"level": 2}), "class", "Lantern Path is chosen at Warden level 3"),
])
def test_each_conflict_type(fixture_rules, change, code, text):
    r = resolve(tess(x=change), fixture_rules)
    hits = [str(c) for c in r.conflicts if c.code == code and text in c.message]
    assert hits, [str(c) for c in r.conflicts]


def test_a_ruling_about_a_choice_accepts_the_pick(fixture_rules):
    r = resolve(tess(x=_pick("fixture:class:warden/skills", ["insight", "stealth"]),
                     y=lambda d: d["rulings"].append({"about": "fixture:class:warden/skills", "by": "dm", "text": "ok"})),
                fixture_rules)
    assert not [c for c in r.conflicts if c.code == "pick"]


def test_a_player_ruling_is_accepted_and_said_to_be_one(fixture_rules):
    r = resolve(tess(x=_pick("fixture:class:warden/skills", ["insight", "stealth"]),
                     y=lambda d: d["rulings"].append({"about": "fixture:class:warden/skills", "by": "player",
                                                     "text": "my pick"})), fixture_rules)
    assert not [c for c in r.conflicts if c.code == "pick"]
    assert r.notes == ["fixture:class:warden/skills: accepted on the player's word (rulings by: player), not a DM ruling"]


@pytest.mark.parametrize("default, opens", [("riverspeak", False), ("common", True)])
def test_a_language_default_unless_already_known(tmp_path, default, opens):
    """Fenling granting "Riverspeak, or another language if you already know it": the default
    is granted, unless it's known already (Common: the 2024 rules give it), then it's a choice."""
    import shutil
    from dnd_doc_builder.content_yaml import dump
    layer = tmp_path / "rules"
    shutil.copytree(FIXTURES / "rules", layer)
    fen = load(layer / "species" / "fenling.yaml").data
    fen["grants"]["languages"] = [{"choose": 1, "from": ["riverspeak", "elvish", "common"], "default": default}]
    (layer / "species" / "fenling.yaml").write_text(dump(fen), encoding="utf-8")
    r = resolve(tess(), load_rules(private=[layer]), check_fields=False)
    key = "fixture:species:fenling/grant-languages"
    if opens:
        (ch,) = [c for c in r.open if c.key == key]
        assert ch.allowed == ["fixture:language:riverspeak", "srd-5.2.1:language:elvish"] and ch.note == "common is already known"
    else:
        assert "riverspeak" in r.languages and r.choice(key) is None


def test_an_unanswered_choice_is_open(fixture_rules):
    r = resolve(tess(x=lambda d: d["choices"].pop("fixture:class:warden/ability-score-improvement/feat@4")), fixture_rules)
    (ch,) = r.open
    assert ch.key == "fixture:class:warden/ability-score-improvement/feat@4" and ch.choose == 1
    assert "srd-5.2.1:feat:grappler" in ch.allowed and "srd-5.2.1:feat:boon-of-fate" not in ch.allowed
    # the Grappler increase now comes from nowhere
    assert codes(r) == ["increase"]


def test_the_catalogue_at_a_higher_level_adds_keys(fixture_rules):
    r = resolve(tess(), fixture_rules, level=8)
    assert "fixture:class:warden/ability-score-improvement/feat@8" in [c.key for c in r.open]
    assert r.choice("fixture:class:warden/ability-score-improvement/feat@4").answer == ["srd-5.2.1:feat:grappler"]
    lines = choices_lines(r)
    assert lines[-1].endswith("open") and any("feat@8" in x and "OPEN" in x for x in lines)


def test_yaml_output_is_plain_data(fixture_rules):
    from dnd_doc_builder.content_yaml import dump
    d = to_data(resolve(tess(), fixture_rules))
    assert d["open_choices"] == [] and d["conflicts"] == [] and 1 in d["features"]
    assert dump(d).startswith("level: 4\n")


# ---------------------------------------------------------------- the other two party builds
def smoke(cls, hit_die, subclass, species, background, private_rules):
    c = CharacterFile.model_validate({
        "name": "Smoke", "classes": [{"class": cls.title(), "level": 4, "hit_die": hit_die}],
        "abilities": {a: 12 for a in ("str", "dex", "con", "int", "wis", "cha")}, "ac": {"value": 10},
        "build": {"class": f"srd-5.2.1:class:{cls}", "subclass": subclass, "species": species, "background": background}})
    return resolve(c, load_rules(private=[private_rules]), check_fields=False)


def test_smoke_ranger_drakewarden_human_outlander(private_rules):
    r = smoke("ranger", 10, "ftod:subclass:drakewarden", "srd-5.2.1:species:human", "phb-2014:background:outlander",
              private_rules)
    assert r.conflicts == []
    assert r.edition_notes == [
        "subclass Drakewarden (ftod:subclass:drakewarden) is a 2014 option; the character uses the 2024 rules",
        "background Outlander (phb-2014:background:outlander) is a 2014 option; the character uses the 2024 rules"]
    assert len(r.rulings_needed) == 1 and r.rulings_needed[0].startswith("ability scores: Outlander")
    assert {c.key: c.choose for c in r.open} == {
        "srd-5.2.1:class:ranger/skills": 3,
        "srd-5.2.1:class:ranger/weapon-mastery/weapon-mastery": 2,
        "srd-5.2.1:class:ranger/deft-explorer/expertise": 1,
        "srd-5.2.1:class:ranger/deft-explorer/languages": 2,
        "srd-5.2.1:class:ranger/fighting-style/fighting-style": 1,
        "srd-5.2.1:class:ranger/ability-score-improvement/feat@4": 1,
        "srd-5.2.1:class:ranger/spellcasting/prepared": 5,
        "ftod:subclass:drakewarden/draconic-gift/grant-languages": 1,     # 3c book check: a choice
        "srd-5.2.1:species:human/skillful/grant-skills": 1,
        "srd-5.2.1:species:human/versatile/origin-feat": 1,
        "phb-2014:background:outlander/grant-tools": 1,
        "phb-2014:background:outlander/grant-languages": 1,
        "core/languages": 2}
    asi = r.choice("srd-5.2.1:class:ranger/ability-score-improvement/feat@4")
    assert "srd-5.2.1:feat:boon-of-fate" not in asi.allowed and "srd-5.2.1:feat:archery" in asi.allowed
    assert "thaumaturgy" in r.cantrips                                          # Draconic Gift
    # 3c: the drake's essence is chosen at each summon (per_use), so it's never an open choice
    assert not any(k.endswith("draconic-essence") for k in (c.key for c in r.choices))


def test_a_language_grant_with_a_default_grants_it_unless_known_then_asks(tmp_path):
    """Choose.default ("you learn Draconic, or another language of your choice if you already know it"),
    on an invented feature (the Drakewarden stub that used it is a plain choice since the 3c book check)."""
    import shutil
    from dnd_doc_builder.content_yaml import dump, load
    fix = Path(__file__).resolve().parent / "fixtures"
    rules_dir = tmp_path / "rules"
    shutil.copytree(fix / "rules", rules_dir)
    sp = rules_dir / "subclasses" / "lantern-path.yaml"
    d = load(sp).data
    d["features"][0]["grants"] = {"languages": [{"choose": 1, "from": ["draconic", "elvish", "dwarvish"],
                                                 "default": "draconic"}]}
    sp.write_bytes(dump(d).encode("utf-8"))
    wren = load(fix / "characters" / "wren-example" / "character.yaml").data
    rules = load_rules(private=[rules_dir])
    r = resolve(CharacterFile.model_validate(wren), rules, check_fields=False)
    assert "draconic" in r.languages and not any(c.key.endswith("keepers-watch/grant-languages") for c in r.open)
    wren["choices"]["core/languages"]["pick"][0] = "srd-5.2.1:language:draconic"
    r2 = resolve(CharacterFile.model_validate(wren), rules, check_fields=False)
    gift = r2.choice("fixture:subclass:lantern-path/keepers-watch/grant-languages")
    assert gift.is_open and gift.note == "draconic is already known" and "srd-5.2.1:language:draconic" not in gift.allowed


def test_smoke_sorcerer_draconic_variant_human_haunted_one(private_rules):
    r = smoke("sorcerer", 6, "srd-5.2.1:subclass:draconic-sorcery", "phb-2014:species:variant-human",
              "vrgr:background:haunted-one", private_rules)
    assert r.conflicts == []
    assert r.edition_notes == [
        "species Variant Human (phb-2014:species:variant-human) is a 2014 option; the character uses the 2024 rules",
        "background Haunted One (vrgr:background:haunted-one) is a 2014 option; the character uses the 2024 rules"]
    assert len(r.rulings_needed) == 1 and r.rulings_needed[0].startswith("ability scores: Haunted One")
    assert {c.key: c.choose for c in r.open} == {
        "srd-5.2.1:class:sorcerer/skills": 2,
        "srd-5.2.1:class:sorcerer/metamagic/metamagic@2": 2,
        "srd-5.2.1:class:sorcerer/ability-score-improvement/feat@4": 1,
        "srd-5.2.1:class:sorcerer/spellcasting/cantrips": 5,
        "srd-5.2.1:class:sorcerer/spellcasting/prepared": 7,
        "phb-2014:species:variant-human/grant-languages": 1,
        "phb-2014:species:variant-human/grant-asi": 2,
        "phb-2014:species:variant-human/skills/grant-skills": 1,
        "phb-2014:species:variant-human/feat/feat": 1,
        "vrgr:background:haunted-one/grant-skills": 2,
        "vrgr:background:haunted-one/grant-languages": 2,
        "core/languages": 2}
    assert sorted(r.always_prepared) == ["alter-self", "chromatic-orb", "command", "dragons-breath"]
    vh = r.choice("phb-2014:species:variant-human/feat/feat")
    assert all(":feat:" in x for x in vh.allowed) and "srd-5.2.1:feat:grappler" not in vh.allowed   # Level 4+


# ---------------------------------------------------------------- 3c: pending rulings (D21), story status (D19)
def test_a_pending_ruling_is_recorded_and_reported_but_kept_out_of_unchanged_packs(fixture_rules):
    r = resolve(tess(y=lambda d: d["rulings"].append({"about": "fixture:class:warden/skills", "by": "dm",
                                                     "text": "may the skills be swapped?", "status": "pending",
                                                     "date": "2026-11-25"})), fixture_rules)
    assert r.rulings_pending == ["fixture:class:warden/skills: asked of dm on 2026-11-25, not answered yet: "
                                 "may the skills be swapped?"]
    assert to_data(r)["rulings_pending"] == r.rulings_pending
    assert "rulings_pending" not in to_data(resolve(tess(), fixture_rules))     # absent when none: packs unchanged


def test_a_ruling_is_settled_unless_it_says_pending_and_its_date_is_iso():
    from pydantic import ValidationError
    from dnd_doc_builder.characters.models import Ruling
    assert Ruling(about="x", by="dm", text="ok").status == "settled"
    with pytest.raises(ValidationError):
        Ruling(about="x", by="dm", text="ok", date="Nov 25")
    with pytest.raises(ValidationError):
        Ruling(about="x", by="dm", text="ok", status="maybe")


def test_story_is_approved_unless_imported_as_a_proposal():
    from dnd_doc_builder.characters.models import Story
    assert Story().status == "approved" and Story(status="proposed").status == "proposed"



# ---------------------------------------------------------------- 3c step 3: a feature's always-prepared spells
def test_a_ranger_always_has_hunters_mark_prepared():
    """Favored Enemy: "You always have the Hunter's Mark spell prepared" (the overlay's grants.always_prepared).
    It doesn't count against the prepared spells, and character.yaml lists it with always: true (not domain:
    that's a subclass's)."""
    from dnd_doc_builder.characters.create import create
    rules = load_rules()
    d, problems = create(load(FIXTURES / "answers" / "ranger-level1.yaml").data, rules)
    assert problems == []
    r = resolve(CharacterFile.model_validate(d), rules)
    assert r.always_prepared == {"hunters-mark": "srd-5.2.1:class:ranger/favored-enemy"}
    assert {"name": "Hunter’s Mark", "level": 1, "always": True} in d["spellcasting"]["spells"]
    assert r.conflicts == [] and r.spellcasting["prepared"] == 2
    d["spellcasting"]["spells"] = [x for x in d["spellcasting"]["spells"] if not x.get("always")]
    r2 = resolve(CharacterFile.model_validate(d), rules)
    assert [c.code for c in r2.conflicts] == ["always-prepared"] and "always: true" in r2.conflicts[0].message


@pytest.mark.parametrize("cls, feature, spells", [
    ("paladin", "paladins-smite", ["divine-smite"]), ("paladin", "faithful-steed", ["find-steed"]),
    ("druid", "druidic", ["speak-with-animals"]), ("warlock", "contact-patron", ["contact-other-plane"]),
    ("bard", "words-of-creation", ["power-word-heal", "power-word-kill"]), ("ranger", "favored-enemy", ["hunters-mark"])])
def test_every_srd_always_prepared_feature_grants_its_spells(cls, feature, spells):
    rules = load_rules()
    f = next(x for x in rules.get("class", cls).features if x.id == feature)
    assert f.grants is not None and f.grants.always_prepared == spells
    assert all(rules.get("spell", s) is not None for s in spells)


def test_a_partial_answer_leaves_the_rest_open(fixture_rules):
    """3c: {pick: [one], open: 1} on a pick-2 choice is no conflict; the choice stays open for the rest."""
    key = "fixture:class:warden/skills"
    def partial(n):
        def fn(d):
            d["choices"][key].update({"pick": ["insight"], "open": n})
            d["skill_proficiencies"].pop("Perception")       # the pick still to make
        return fn
    r = resolve(tess(x=partial(1)), fixture_rules)
    assert r.conflicts == []
    (ch,) = [c for c in r.open if c.key == key]
    assert ch.answer == ["insight"] and ch.left == 1
    r2 = resolve(tess(x=partial(2)), fixture_rules)
    assert [c.message for c in r2.conflicts if c.code == "pick"] == [f"{key}: 1 picked + 2 open, the rules say 2"]
