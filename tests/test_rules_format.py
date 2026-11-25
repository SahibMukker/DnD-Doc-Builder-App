"""Phase 2b format additions: item references, class option lists, feature choices, spell timing
fields, boons, unpaged sources (`ref`), cross-reference checks (rules/xref.py) and `rules_id`.
The synthetic entries are invented (no rules text)."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.rules.check import check_library, resolve_rules_id, validate_rules
from dnd_doc_builder.rules.loader import load_rules
from dnd_doc_builder.rules.xref import cross_references

REPO = Path(__file__).resolve().parents[1]
FIXTURE_RULES = REPO / "tests" / "fixtures" / "rules"


def write(folder: Path, name: str, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(dump(data), encoding="utf-8")
    return folder / name


def fixture_entries():
    """{(kind, id): raw entry} of the fixture layer, for tests that change one entry."""
    out = {}
    for p in sorted(FIXTURE_RULES.rglob("*.yaml")):
        data = load(p).data
        for e in data if isinstance(data, list) else [data]:
            out[(e["kind"], e["id"])] = e
    return out


def layer_with(tmp_path, changes: dict):
    """A copy of the fixture layer (one file per entry) with some entries changed / added."""
    entries = copy.deepcopy(fixture_entries())
    entries.update(changes)
    folder = tmp_path / "rules"
    for (kind, id_), e in entries.items():
        if e is not None:
            write(folder, f"{kind}-{id_}.yaml", e)
    return folder


def fixture_problems(rules):
    """Cross-reference problems in non-SRD entries (the SRD's own gaps: test_rules_srd.py)."""
    return [p for p in cross_references(rules) if "srd-5.2.1" not in p.where]


# ---------------------------------------------------------------- the fixture layer
def test_fixture_layer_loads_clean():
    rules = load_rules(private=[FIXTURE_RULES])               # strict
    counts = {}
    for x in rules.entries.values():
        if x.layer.name == "private":
            counts[x.entry.kind] = counts.get(x.entry.kind, 0) + 1
    assert counts == {"class": 1, "subclass": 1, "species": 1, "background": 1, "feat": 1, "spell": 6,
                      "gear": 1, "boon": 1, "language": 1, "weapon": 1, "tool": 1}
    assert fixture_problems(rules) == []
    assert [f"{x.entry.source}:{x.entry.id}" for x in rules.replaced] == ["srd-5.2.1:healers-kit"]
    assert rules.get("gear", "healers-kit").source == "fixture"
    assert all(rules.sources[e.source].shippable for e in rules.all())


def test_fixture_layer_shapes():
    rules = load_rules(private=[FIXTURE_RULES])
    w = rules.get("class", "warden")
    assert [o.id for o in w.options] == ["bright-ward", "deep-ward", "steady-ward"]
    ward = next(f for f in w.features if f.id == "ward-techniques").choices[0]
    assert ward.from_options == "ward-techniques" and ward.choose == 2
    asi = next(f for f in w.features if f.id == "ability-score-improvement").choices[0]
    assert asi.from_feats.category == "general"
    assert w.starting_equipment[0].items[2].id == "dagger" and w.starting_equipment[0].items[2].count == 2
    bg = rules.get("background", "ferryhand")
    assert (bg.feat, bg.feat_choice) == ("river-sense", "river")
    boon = rules.get("boon", "ferry-guild-favour")
    assert boon.uses.count == 1 and boon.page_list == [] and boon.ref is None


# ---------------------------------------------------------------- cross-references
@pytest.mark.parametrize("key, change, expected", [
    (("subclass", "lantern-path"), {"parent": "seeker"}, "subclass lantern-path: parent: no class 'seeker'"),
    (("subclass", "lantern-path"), {"always_prepared": {3: ["mend", "nope"]}},
     "subclass always_prepared 3: no spell 'nope'"),
    (("class", "warden"), {"starting_equipment": [{"id": "A", "items": ["leather-armor", {"id": "sky-hook", "count": 2}]}]},
     "class warden: starting_equipment A: no item 'sky-hook'"),
    (("class", "warden"), {"spellcasting": {"ability": "wis", "list": "seeker", "prepares": "long_rest"}},
     "spellcasting.list: no class 'seeker'"),
    (("background", "ferryhand"), {"feat": "missing-feat", "feat_choice": None},
     "background ferryhand: feat: no feat 'missing-feat'"),
    (("background", "ferryhand"), {"feat_choice": "sea"}, "feat_choice 'sea' isn't one of feat river-sense's"),
    (("background", "ferryhand"), {"feat_choice": None}, "feat river-sense needs a feat_choice"),
    (("background", "ferryhand"), {"equipment": [{"id": "A", "items": [{"choose": 1, "from": ["dagger", "river-harp"]}]}]},
     "background ferryhand: equipment A: no item 'river-harp'"),
    (("species", "fenling"), {"grants": {"cantrips": ["mend"]}}, "spell 'mend' is level 1, not a cantrip"),
    (("species", "fenling"), {"grants": {"cantrips": [{"choose": 1, "from": ["glimmer", "zap"]}]}},
     "species grants.cantrips: no spell 'zap'"),
    (("spell", "spark"), {"classes": ["warden", "seeker"]}, "spell spark: classes: no class 'seeker'"),
])
def test_cross_reference_problems_name_the_file_and_the_id(tmp_path, key, change, expected):
    e = {**fixture_entries()[key], **change}
    e = {k: v for k, v in e.items() if v is not None}
    rules = load_rules(private=[layer_with(tmp_path, {key: e})])
    got = [str(p) for p in fixture_problems(rules)]
    assert any(expected in p for p in got), got
    assert all(f"{key[0]}-{key[1]}.yaml" in p for p in got), got


def test_spell_and_class_lists_agree_both_ways(tmp_path):
    ents = fixture_entries()
    w = copy.deepcopy(ents[("class", "warden")])
    w["spell_list"][1] = ["mend", "river-call"]                # Steady Light dropped from the list
    w["spell_list"][2] = ["lantern-ward", "spark"]             # Spark is a cantrip (also listed at 0)
    rules = load_rules(private=[layer_with(tmp_path, {("class", "warden"): w})])
    got = sorted(str(p).split(": ", 2)[-1] for p in fixture_problems(rules))
    assert got == ["classes: names class 'warden', whose spell list doesn't have it at level 1",
                   "spell_list 2: spell 'spark' is level 0"], got
    assert any("steady-light" in p.where for p in fixture_problems(rules))


def test_spell_list_agreement_is_only_within_one_source(tmp_path):
    """A private spell naming an SRD class doesn't have to be on the SRD class's list."""
    toll = {"id": "toll", "kind": "spell", "name": "Toll", "source": "homebrew-sallow", "ref": "notes",
            "verified": "memory", "level": 0, "school": "Necromancy", "classes": ["cleric"],
            "casting_time": {"unit": "action"}, "range": {"kind": "distance", "feet": 60},
            "components": {"v": True, "s": True}, "duration": {"kind": "instantaneous"}, "text": ["x"]}
    write(tmp_path / "p", "toll.yaml", toll)
    rules = load_rules(private=[tmp_path / "p"])
    assert [p for p in cross_references(rules) if "toll.yaml" in p.where] == []


def test_from_feats_needs_a_feat_of_that_category(tmp_path):
    w = copy.deepcopy(fixture_entries()[("class", "warden")])
    asi = next(f for f in w["features"] if f["id"] == "ability-score-improvement")
    asi["choices"][0]["from_feats"] = {"category": "epic_boon"}
    # without the SRD layer (which has feats of every category); the fixture has origin feats only
    rules = load_rules(private=[layer_with(tmp_path, {("class", "warden"): w})], builtin=False, strict=False)
    got = [str(p).split(": ", 2)[-1] for p in cross_references(rules) if p.kind == "feat"]
    assert got == ["feature ability-score-improvement choice feat from_feats: no feat of category epic_boon"]


def test_rules_validate_reports_cross_references(tmp_path):
    e = {**fixture_entries()[("subclass", "lantern-path")], "parent": "seeker"}
    rep = validate_rules(private=[layer_with(tmp_path, {("subclass", "lantern-path"): e})])
    assert any("parent: no class 'seeker'" in x for x in rep.errors), rep.lines()


# ---------------------------------------------------------------- model shapes
def entry_problems(tmp_path, raw):
    write(tmp_path / "p", "x.yaml", raw)
    return load_rules(private=[tmp_path / "p"], strict=False).problems


def spell(**kw):
    d = {"id": "glow", "kind": "spell", "name": "Glow", "source": "phb-2024", "page": 3, "verified": "memory",
         "level": 1, "school": "Evocation", "classes": ["cleric"], "casting_time": {"unit": "action"},
         "range": {"kind": "self"}, "components": {"v": True, "s": False},
         "duration": {"kind": "instantaneous"}, "text": ["x"]}
    d.update(kw)
    return d


@pytest.mark.parametrize("change, message", [
    ({"duration": {"kind": "timed", "amount": 1, "unit": "hour", "up_to": True, "concentration": True}},
     "a concentration duration is always 'up to'"),
    ({"duration": {"kind": "instantaneous", "up_to": True}}, "up_to is for a timed duration"),
    ({"duration": {"kind": "timed", "amount": 1, "unit": "hour", "or_triggered": True}}, "or_triggered goes with"),
    ({"casting_time": {"unit": "action", "trigger": "when x"}}, "only a reaction or a bonus action has a trigger"),
    ({"casting_time": {"unit": "action", "alternative": {"unit": "hour", "amount": 8,
                                                          "alternative": {"unit": "action"}}}}, "one alternative at most"),
])
def test_spell_timing_shapes_refused(tmp_path, change, message):
    assert any(message in p for p in entry_problems(tmp_path, spell(**change)))


@pytest.mark.parametrize("change", [
    {"duration": {"kind": "timed", "amount": 8, "unit": "hour", "up_to": True}},
    {"duration": {"kind": "until_dispelled", "or_triggered": True}},
    {"casting_time": {"unit": "bonus_action", "trigger": "which you take immediately after hitting a target"}},
    {"casting_time": {"unit": "action", "alternative": {"unit": "hour", "amount": 8}}},
])
def test_spell_timing_shapes_accepted(tmp_path, change):
    assert entry_problems(tmp_path, spell(**change)) == []


def test_unpaged_sources_take_a_ref_not_a_page(tmp_path):
    boon = {"id": "mark", "kind": "boon", "name": "Mark", "source": "homebrew-sallow", "verified": "memory",
            "ref": "Defender handout", "text": ["x"], "uses": {"count": 1, "recharge": "long"}}
    assert entry_problems(tmp_path, boon) == []
    assert any("has no page numbers (paged: false)" in p for p in entry_problems(tmp_path, {**boon, "page": 2}))


@pytest.mark.parametrize("choice, message", [
    ({"id": "c", "options": [{"id": "a", "name": "A"}]}, "exactly one of choose / choose_from_table"),
    ({"id": "c", "choose": 1}, "give options or a from_* source"),
    ({"id": "c", "choose": 1, "from_options": "nope"}, "no options list 'nope'"),
    ({"id": "c", "choose_from_table": "nope", "from_options": "ward-techniques"}, "no table column 'nope'"),
])
def test_feature_choice_shapes(tmp_path, choice, message):
    w = copy.deepcopy(fixture_entries()[("class", "warden")])
    w["features"][0]["choices"] = [choice]
    write(tmp_path / "p", "w.yaml", w)
    ps = load_rules(private=[tmp_path / "p"], strict=False).problems
    assert any(message in p for p in ps), ps


def test_item_mapping_needs_a_count_or_note(tmp_path):
    w = copy.deepcopy(fixture_entries()[("class", "warden")])
    w["starting_equipment"][0]["items"] = [{"id": "dagger"}]
    write(tmp_path / "p", "w.yaml", w)
    assert any("has a count or a note" in p for p in load_rules(private=[tmp_path / "p"], strict=False).problems)


# ---------------------------------------------------------------- rules_id
def test_resolve_rules_id():
    rules = load_rules(private=[FIXTURE_RULES])
    e, f = resolve_rules_id(rules, "srd-5.2.1:subclass:life-domain/life-domain-spells")
    assert (e.id, f.id, f.level) == ("life-domain", "life-domain-spells", 3)
    e, f = resolve_rules_id(rules, "srd-5.2.1:class:cleric/divine-order/protector")
    assert (e.id, f.id) == ("cleric", "divine-order")
    assert resolve_rules_id(rules, "fixture:background:ferryhand") == (rules.get("background", "ferryhand"), None)
    e, f = resolve_rules_id(rules, "fixture:species:fenling/riverborn")
    assert f.name == "Riverborn"
    for bad, msg in [("bless", "isn't <source>:<kind>:<id>"), ("phb-2024:spell:bless", "no spell 'bless' from phb-2024"),
                     ("srd-5.2.1:class:cleric/nope", "has no feature 'nope'"),
                     ("srd-5.2.1:class:cleric/divine-order/nope", "has no option 'nope'")]:
        with pytest.raises(KeyError, match=msg):
            resolve_rules_id(rules, bad)


def test_check_library_uses_rules_id(tmp_path):
    lib = tmp_path / "lib"
    (lib / "features").mkdir(parents=True)
    (lib / "spells.yaml").write_text(dump({"spells": [
        {"name": "Benediction", "rules_id": "srd-5.2.1:spell:bless", "level": 1, "school": "Enchantment",
         "casting_time": "Action", "range": "30 ft", "duration": "Up to 1 minute", "components": "V, S, M",
         "concentration": True, "desc": "x"},
        {"name": "Bless", "rules_id": "srd-5.2.1:feat:bless", "level": 1}]}), encoding="utf-8")
    (lib / "features" / "x.yaml").write_text(dump({"source": "Anything", "features": [
        {"name": "Domain Spells", "rules_id": "srd-5.2.1:subclass:life-domain/life-domain-spells", "src": "Life Domain 5"},
        {"name": "Ferry Life", "rules_id": "fixture:background:ferryhand", "src": "Background"}]}), encoding="utf-8")
    out = check_library(lib, private=[FIXTURE_RULES])
    assert out[0] == "spells.yaml: spell 'Benediction' -> srd-5.2.1:bless (p. 113): matches"
    assert out[1].endswith("no feat 'bless' from srd-5.2.1 in the rules data; not checked")
    assert "feature life-domain-spells (level 3): level: library 5 (src 'Life Domain 5'), srd-5.2.1 3" in out[2]
    assert out[3] == "features/x.yaml: feature 'Ferry Life' -> fixture:background ferryhand (no page): matches (rules_id)"


def test_fixture_library_resolves_with_the_fixture_layer():
    out = check_library(REPO / "tests" / "fixtures" / "library", private=[FIXTURE_RULES])
    assert out[-1].startswith("19 card(s) checked against the rules data, 0 difference(s)"), out   # 3b: +2 Ward Techniques
    assert not any("not checked" in line for line in out), out


# ---------------------------------------------------------------- Phase 3a step 0 additions
def _feat(**extra):
    return {"id": "x", "kind": "feat", "name": "X", "source": "fixture", "category": "general", **extra}


@pytest.mark.parametrize("asi, message", [
    ([{"points": 3, "max_each": 4, "from": ["str", "dex"]}], "max_each 4 is more than the 3 points"),
    ([{"points": 5, "max_each": 2, "from": ["str", "dex"]}], "spread over 2 abilities"),
    ([{"choose": 1, "from": ["str"], "amount": 1, "max_score": 31}], "less than or equal to 30"),
])
def test_ability_increase_shapes_refused(tmp_path, asi, message):
    folder = write(tmp_path / "r", "x.yaml", _feat(grants={"asi": asi})).parent
    rules = load_rules(private=[folder], builtin=False, strict=False)
    assert any(message in p for p in rules.problems), rules.problems


def test_ability_increase_shapes_accepted(tmp_path):
    folder = write(tmp_path / "r", "x.yaml", _feat(grants={"asi": [
        {"points": 3, "max_each": 2, "from": ["str", "dex", "con"]},
        {"choose": 1, "from": ["str", "dex"], "amount": 1, "max_score": 30}]})).parent
    a, b = load_rules(private=[folder], builtin=False).get("feat", "x").grants.asi
    assert (a.points, a.max_score, b.choose, b.max_score) == (3, 20, 1, 30)


@pytest.mark.parametrize("choice", [
    {"id": "f", "choose": 1, "from_feats": {}},
    {"id": "s", "choose": 2, "from_skills": "proficient"},
    {"id": "t", "choose": 3, "from_skills": "all", "from_tools": "all"},
    {"id": "l", "choose": 2, "from_languages": "standard"},
    {"id": "w", "choose": 2, "from_weapons": {"proficient": True}},
    {"id": "c", "choose": 2, "from_spells": {"level": 0, "list": "feat_choice"}},
    {"id": "o", "choose": 1, "per_use": True, "options": [{"id": "a", "name": "A"}]},
])
def test_new_choice_sources_load(tmp_path, choice):
    folder = write(tmp_path / "r", "x.yaml", _feat(choices=[choice])).parent
    assert load_rules(private=[folder], builtin=False).get("feat", "x").choices[0].id == choice["id"]


def test_language_roll_only_for_standard_languages(tmp_path):
    e = {"id": "x", "kind": "language", "name": "X", "source": "fixture", "rarity": "rare", "roll": "1"}
    rules = load_rules(private=[write(tmp_path / "r", "x.yaml", e).parent], builtin=False, strict=False)
    assert any("only standard languages have a 1d12 roll" in p for p in rules.problems), rules.problems


def test_grant_languages_and_choice_spell_lists_are_cross_referenced(tmp_path):
    fen = fixture_entries()[("species", "fenling")]
    folder = layer_with(tmp_path, {
        ("species", "fenling"): {**fen, "grants": {**fen["grants"], "languages": ["Riverspeak"]}},
        ("feat", "spelly"): _feat(id="spelly", name="Spelly",
                                  choices=[{"id": "c", "choose": 1, "from_spells": {"level": 0, "list": "nobody"}}])})
    probs = [str(p) for p in fixture_problems(load_rules(private=[folder], strict=False))]
    assert any("grants.languages: no language 'Riverspeak'" in p for p in probs), probs
    assert any("choice c from_spells: no class 'nobody'" in p for p in probs), probs


@pytest.mark.parametrize("grants, message", [
    ({"skills": [{"choose": 1, "from": ["insight"], "default": "insight"}]}, None),
    ({"languages": [{"choose": 2, "from": ["a-lang", "b-lang"], "default": "a-lang"}]}, "default: only with choose: 1"),
])
def test_a_language_default_shapes(tmp_path, grants, message):
    g = {"proficiencies": grants} if "skills" in grants else grants
    folder = write(tmp_path / "r", "x.yaml", _feat(grants=g)).parent
    problems = load_rules(private=[folder], builtin=False, strict=False).problems
    assert any((message or "default: only in grants.languages") in p for p in problems), problems


def test_a_language_default_is_cross_referenced(tmp_path):
    fen = fixture_entries()[("species", "fenling")]
    folder = layer_with(tmp_path, {("species", "fenling"): {**fen, "grants": {**fen["grants"], "languages": [
        {"choose": 1, "from": ["riverspeak"], "default": "seaspeak"}]}}})
    probs = [str(p) for p in fixture_problems(load_rules(private=[folder], strict=False))]
    assert any("grants.languages default: no language 'seaspeak'" in p for p in probs), probs
