"""The committed SRD 5.2.1 rules data. The data tests need no
resources; the PDF tests (verbatim check, round trips, the converter reproducing the data) skip
without the SRD PDF."""
import sys
from pathlib import Path

import pytest

from dnd_doc_builder.rules.loader import load_rules

REPO = Path(__file__).resolve().parents[1]
SLICE_SPELLS = ["guidance", "light", "mending", "bless", "cure-wounds", "healing-word", "guiding-bolt",
                "shield-of-faith", "detect-poison-and-disease", "sanctuary", "aid", "lesser-restoration",
                "spiritual-weapon", "prayer-of-healing"]


@pytest.fixture(scope="module")
def rules():
    return load_rules()


CLASSES = ["barbarian", "bard", "cleric", "druid", "fighter", "monk", "paladin", "ranger", "rogue", "sorcerer",
           "warlock", "wizard"]
SUBCLASSES = {"path-of-the-berserker": "barbarian", "college-of-lore": "bard", "life-domain": "cleric",
              "circle-of-the-land": "druid", "champion": "fighter", "warrior-of-the-open-hand": "monk",
              "oath-of-devotion": "paladin", "hunter": "ranger", "thief": "rogue", "draconic-sorcery": "sorcerer",
              "fiend-patron": "warlock", "evoker": "wizard"}


def test_the_slice_is_there(rules):
    assert "cleric" in {e.id for e in rules.all("class")} and rules.get("subclass", "life-domain")
    assert set(SLICE_SPELLS) <= {e.id for e in rules.all("spell")}
    assert all(e.source == "srd-5.2.1" and rules.edition(e) == "2024" for e in rules.all())


# ---------------------------------------------------------------- all 339 spells (Phase 2b step 2)
def test_every_spell(rules):
    sp = rules.all("spell")
    assert len(sp) == 339
    assert sum(e.level == 0 for e in sp) == 27 and {e.level for e in sp} == set(range(10))


def test_summon_stat_blocks_are_verbatim_tables(rules):
    for sid, name, grid_row in [("animate-objects", "Animated Object", ["Str", "16", "+3", "+3"]),
                                ("find-steed", "Otherworldly Steed", ["Str", "18", "+4", "+4"]),
                                ("giant-insect", "Giant Insect", ["Str", "17", "+3", "+3"]),
                                ("summon-dragon", "Draconic Spirit", ["Str", "19", "+4", "+4"])]:
        tables = [t.table for t in rules.get("spell", sid).text if not isinstance(t, str)]
        head = next(t for t in tables if t.caption == name)
        assert [r[0] for r in head.rows][:3] == ["", "AC", "HP"], sid
        grid = next(t for t in tables if t.columns == ["", "", "MOD", "SAVE"])
        assert grid.rows[0] == grid_row and [r[0] for r in grid.rows] == ["Str", "Dex", "Con", "Int", "Wis", "Cha"]
    steed = rules.get("spell", "find-steed").text
    assert "**Bonus Actions**" in steed
    assert any(isinstance(t, str) and t.startswith("**Fey Step (Fey Only; Recharges after a Long Rest).**") for t in steed)
    tail = next(t.table for t in steed if not isinstance(t, str) and t.table.rows[0][0] == "Senses")
    assert tail.rows[-1] == ["CR", "None (XP 0; PB equals your Proficiency Bonus)"]


def test_unusual_durations(rules):
    d = rules.get("spell", "etherealness").duration
    assert (d.kind, d.amount, d.unit, d.up_to, d.concentration) == ("timed", 8, "hour", True, False)
    assert rules.get("spell", "prestidigitation").duration.up_to
    assert rules.get("spell", "thaumaturgy").duration.amount == 1 and rules.get("spell", "thaumaturgy").duration.up_to
    for sid in ("glyph-of-warding", "symbol"):
        d = rules.get("spell", sid).duration
        assert (d.kind, d.or_triggered) == ("until_dispelled", True)
    pfeg = rules.get("spell", "protection-from-evil-and-good").duration
    assert (pfeg.amount, pfeg.unit, pfeg.concentration, pfeg.up_to) == (10, "minute", True, False)


def test_bonus_action_triggers(rules):
    for sid in ("divine-smite", "ensnaring-strike", "searing-smite", "shining-smite"):
        ct = rules.get("spell", sid).casting_time
        assert ct.unit == "bonus_action" and ct.trigger.startswith("which you take immediately after hitting"), sid
        assert "- " not in ct.trigger and "immedi-" not in ct.trigger


def test_plant_growth_has_two_casting_times(rules):
    ct = rules.get("spell", "plant-growth").casting_time
    assert (ct.unit, ct.label) == ("action", "Overgrowth")
    assert (ct.alternative.unit, ct.alternative.amount, ct.alternative.label) == ("hour", 8, "Enrichment")


def test_cantrip_upgrade_is_higher_level(rules):
    fb = rules.get("spell", "fire-bolt")
    assert fb.level == 0 and fb.higher_level.startswith("The damage increases by 1d10 when you reach levels 5")
    assert not any(isinstance(t, str) and "Cantrip Upgrade" in t for t in fb.text)
    upgrades = [e for e in rules.all("spell") if e.level == 0 and e.higher_level]
    assert len(upgrades) >= 15


def test_hanging_indent_options_are_one_paragraph(rules):
    text = rules.get("spell", "create-or-destroy-water").text
    assert text[0] == "You do one of the following:"
    assert text[1].startswith("**Create Water.** You create up to 10 gallons") and text[1].endswith("exposed flames there.")


def test_em_dash_at_a_line_end_joins_without_a_space(rules):
    assert "creature type—Celestial, Fey, or Fiend—which determines" in rules.get("spell", "find-steed").text[1]


def test_a_changed_table_cell_fails_the_verbatim_check(srd_pdf):
    sys.path.insert(0, str(REPO))
    from tools.check_srd.run import check, srd_entries
    e, pages = next((e, p) for e, p in srd_entries() if e["id"] == "find-steed")
    assert check(e, pages) == [] or all(p.check == "statline" for p in check(e, pages))
    grid = next(t["table"] for t in e["text"] if isinstance(t, dict) and t["table"]["columns"][2:] == ["MOD", "SAVE"])
    grid["rows"][0][1] = "17"
    head = next(t["table"] for t in e["text"] if isinstance(t, dict) and t["table"].get("caption"))
    head["rows"][1][1] = "11 + 1 per spell level"
    got = [p.where for p in check(e, pages) if p.check == "verbatim"]
    assert got == ["text.4.rows.1.1", "text.5.rows.0.1"], got


def test_srd_cross_references(rules):
    """Every id the SRD data uses exists, except the source's own known inconsistencies
    (_dataset.yaml: spells whose level line names a class whose spell table omits them)."""
    from dnd_doc_builder.rules.xref import cross_references, split_known
    problems, known, stale = split_known(rules, cross_references(rules))
    assert stale == []
    assert sorted((p.owner, p.ref) for p, _ in known) == [
        ("class wizard", "spellbook"), ("spell mind-spike", "sorcerer"), ("spell phantasmal-force", "bard"),
        ("spell phantasmal-force", "sorcerer"), ("spell phantasmal-force", "wizard")]
    assert [str(p) for p in problems] == []


def test_counts_per_kind(rules):
    """Phase 2 "done when" 1: every kind in scope, every row of the equipment tables in scope."""
    counts = {}
    for e in rules.all():
        counts[e.kind] = counts.get(e.kind, 0) + 1
    assert counts == {"class": 12, "subclass": 12, "species": 9, "background": 4, "feat": 17, "spell": 339,
                      "weapon": 38, "armour": 13, "gear": 91, "tool": 39, "pack": 7, "condition": 15,
                      "language": 19, "rule": 81}
    gear = rules.all("gear")
    assert sum(1 for g in gear if not g.category) == 75            # the Adventuring Gear table, packs aside
    assert sorted({g.category for g in gear if g.category}) == ["Ammunition", "Arcane Focus", "Druidic Focus",
                                                                "Holy Symbol"]
    assert sum(1 for t in rules.all("tool") if t.variant_of) == 14


def test_cleric_table(rules):
    c = rules.get("class", "cleric")
    assert (c.hit_die, c.saves, c.subclass_level) == (8, ["wis", "cha"], 3)
    t = {r.level: r for r in c.table}
    assert [t[n].pb for n in (1, 4, 5, 9, 13, 17)] == [2, 2, 3, 4, 5, 6]
    assert t[4].prepared == 7 and t[4].cantrips == 4 and t[4].slots == {1: 4, 2: 3}
    assert t[1].channel_divinity is None and t[2].channel_divinity == 2 and t[18].channel_divinity == 4
    assert t[20].slots == {1: 4, 2: 3, 3: 3, 4: 3, 5: 3, 6: 2, 7: 2, 8: 1, 9: 1}
    assert [r.level for r in c.table if "ability-score-improvement" in r.features] == [4, 8, 12, 16]
    assert [r.level for r in c.table if r.subclass_feature] == [6, 17]
    feats = {f.id: f for f in c.features}
    assert [o.id for o in feats["divine-order"].choices[0].options] == ["protector", "thaumaturge"]
    protector = feats["divine-order"].choices[0].options[0]
    assert protector.grants.proficiencies.armour == ["heavy"] and protector.grants.proficiencies.weapons == ["martial"]
    assert feats["channel-divinity"].uses.from_table == "channel_divinity"


def test_life_domain(rules):
    s = rules.get("subclass", "life-domain")
    assert s.parent == "cleric"
    assert s.always_prepared[3] == ["aid", "bless", "cure-wounds", "lesser-restoration"]
    assert [f.level for f in s.features] == [3, 3, 3, 6, 17]


def test_slice_spells_are_cleric_spells(rules):
    c = rules.get("class", "cleric")
    listed = {i for ids in c.spell_list.values() for i in ids}
    for sid in SLICE_SPELLS:
        sp = rules.get("spell", sid)
        assert "cleric" in sp.classes and sid in listed, sid
        assert sid in c.spell_list[sp.level], sid


def test_spell_fields(rules):
    b = rules.get("spell", "bless")
    assert (b.level, b.school, b.page) == (1, "Enchantment", 113)
    assert b.components.m == "a Holy Symbol worth 5+ GP" and b.components.m_cost_gp == 5
    assert b.duration.concentration and b.duration.amount == 1 and b.duration.unit == "minute"
    assert b.higher_level.startswith("You can target one additional creature")
    assert rules.get("spell", "detect-poison-and-disease").ritual
    assert rules.get("spell", "prayer-of-healing").casting_time.amount == 10
    for cantrip in ("guidance", "light", "mending"):            # no Cantrip Upgrade in the SRD
        assert rules.get("spell", cantrip).higher_level is None


# ---------------------------------------------------------------- against the PDF
@pytest.mark.slow          # ~17 s: the whole check_srd run (the quick suite keeps the converter check below)
def test_every_entry_passes_the_verbatim_check_and_round_trips(srd_pdf):
    sys.path.insert(0, str(REPO))
    from tools.check_srd.run import run
    out = []
    assert run(log=out.append, write_report=False) == 0, out[0]


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_the_converter_reproduces_the_committed_data(srd_pdf):
    sys.path.insert(0, str(REPO))
    from tools.convert_srd.main import main
    assert main(["--check"]) == 0


def test_armour_and_weapons_tables(rules):
    armour = {e.id: e for e in rules.all("armour")}
    assert len(armour) == 13 and len(rules.all("weapon")) == 38
    cm = armour["chain-mail"]
    assert (cm.category, cm.base_ac, cm.dex_cap, cm.str_req, cm.stealth_disadvantage, cm.weight_lb, cm.cost_gp) == \
        ("heavy", 16, 0, 13, True, 55, 75)
    assert cm.don_doff == "10 Minutes to Don and 5 Minutes to Doff"
    assert armour["shield"].ac_bonus == 2 and armour["shield"].category == "shield"
    assert armour["leather-armor"].dex_cap is None and armour["half-plate-armor"].dex_cap == 2
    ls = rules.get("weapon", "longsword")
    assert (ls.category, ls.weapon_kind, ls.damage.dice, ls.damage.type, ls.versatile, ls.mastery) == \
        ("martial", "melee", "1d8", "Slashing", "1d10", "Sap")
    lc = rules.get("weapon", "light-crossbow")
    assert lc.properties == ["Ammunition", "Loading", "Two-Handed"] and lc.range.long == 320 and lc.ammunition == "Bolt"
    assert rules.get("weapon", "dart").weight_lb == 0.25 and rules.get("weapon", "club").cost_gp == 0.1
    assert rules.get("weapon", "sling").weight_lb is None


def test_elias_gear(rules):
    hk = rules.get("gear", "healers-kit")
    assert (hk.cost_gp, hk.weight_lb) == (5, 3) and hk.text[0].startswith("A Healer’s Kit has ten uses.")
    herb = rules.get("tool", "herbalism-kit")
    assert (herb.ability, herb.cost_gp, herb.weight_lb) == ("int", 5, 3)
    assert herb.utilize == ["Identify a plant (DC 10)"] and "healers-kit" in herb.craft


def test_tall_table_rows_and_tables_across_columns(rules):
    """A many-line shaded row (> 60 pt) is a table row, and a table continued in the next column
    stays one table: Prismatic Spray's d8 rows 1-8, Prismatic Wall's layers 1-7."""
    def rows(sid, caption=None):
        t = [x.table for x in rules.get("spell", sid).text if not isinstance(x, str)]
        return [r[0] for tb in t if caption is None or tb.caption == caption for r in tb.rows]
    assert rows("prismatic-spray") == ["1", "2", "3", "4", "5", "6", "7", "8"]
    assert rows("prismatic-wall", "Prismatic Layers") == ["1", "2", "3", "4", "5", "6", "7"]



# ---------------------------------------------------------------- the 12 classes (Phase 2b step 4)
def test_twelve_classes_and_their_subclasses(rules):
    assert [e.id for e in rules.all("class")] == CLASSES
    assert {e.id: e.parent for e in rules.all("subclass")} == SUBCLASSES
    assert all(e.subclass_level == 3 for e in rules.all("class"))


def test_class_columns_and_casters(rules):
    t = {c: {r.level: r for r in rules.get("class", c).table} for c in CLASSES}
    assert (t["barbarian"][9].rages, t["barbarian"][9].rage_damage, t["barbarian"][9].weapon_mastery) == (4, "+3", 3)
    assert t["bard"][5].bardic_die == "D8" and t["monk"][1].martial_arts == "1d6" and t["monk"][1].focus_points is None
    assert t["monk"][20].unarmored_movement == "+30 ft." and t["rogue"][20].sneak_attack == "10d6"
    assert t["sorcerer"][2].sorcery_points == 2 and t["druid"][2].wild_shape == 2
    for c in ("barbarian", "fighter", "monk", "rogue"):
        assert rules.get("class", c).spellcasting is None and all(r.slots is None for r in t[c].values()), c
    assert t["paladin"][20].slots == {1: 4, 2: 3, 3: 3, 4: 3, 5: 2} and t["ranger"][1].slots == {1: 2}
    w = rules.get("class", "warlock")
    assert w.spellcasting.pact_magic and t["warlock"][1].slots == {1: 1} and t["warlock"][11].slots == {5: 3}
    assert t["warlock"][5].invocations == 5
    assert [rules.get("class", c).spellcasting.prepares for c in ("bard", "druid", "paladin", "wizard")] == \
        ["level_up", "long_rest", "long_rest_one", "long_rest"]


def test_table_notes_and_repeated_feature_names(rules):
    f = {r.level: r for r in rules.get("class", "fighter").table}
    assert f[2].notes == {"action-surge": "one use"}
    assert f[17].notes == {"action-surge": "two uses", "indomitable": "three uses"}
    b = {r.level: r for r in rules.get("class", "barbarian").table}
    assert b[13].features == ["improved-brutal-strike"] and b[17].features == ["improved-brutal-strike-17"]
    wl = {r.level: r for r in rules.get("class", "warlock").table}
    assert wl[11].notes == {"mystic-arcanum": "level 6 spell"}


def test_option_lists(rules):
    w = rules.get("class", "warlock")
    inv = {o.id: o for o in w.options}
    assert len(inv) == 28 and all(o.list == "eldritch-invocations" for o in inv.values())
    assert inv["agonizing-blast"].prerequisite == "Level 2+ Warlock, a Warlock Cantrip That Deals Damage"
    assert inv["agonizing-blast"].repeatable and not inv["devils-sight"].repeatable
    ei = next(f for f in w.features if f.id == "eldritch-invocations").choices[0]
    assert (ei.choose_from_table, ei.from_options) == ("invocations", "eldritch-invocations")
    meta = {o.id: o for o in rules.get("class", "sorcerer").options}
    assert len(meta) == 10 and meta["quickened-spell"].cost == "2 Sorcery Points"
    mm = next(f for f in rules.get("class", "sorcerer").features if f.id == "metamagic").choices[0]
    assert (mm.choose, mm.from_options) == (2, "metamagic")


def test_fighting_styles_are_feat_choices(rules):
    for cid in ("fighter", "paladin", "ranger"):
        ch = next(f for f in rules.get("class", cid).features if f.id == "fighting-style").choices[0]
        assert ch.from_feats.category == "fighting_style", cid
    pal = next(f for f in rules.get("class", "paladin").features if f.id == "fighting-style").choices[0]
    bw = pal.options[0]
    assert bw.id == "blessed-warrior" and bw.grants.cantrips[0].from_ == rules.get("class", "cleric").spell_list[0]


def test_subclass_sub_tables(rules):
    land = next(f for f in rules.get("subclass", "circle-of-the-land").features if f.id == "circle-of-the-land-spells")
    opts = {o.id: o for o in land.choices[0].options}
    assert list(opts) == ["arid-land", "polar-land", "temperate-land", "tropical-land"]
    assert opts["polar-land"].always_prepared[3] == ["fog-cloud", "hold-person", "ray-of-frost"]
    assert any(not isinstance(t, str) and t.table.caption == "Arid Land" for t in land.text)   # the table stays
    ea = next(f for f in rules.get("subclass", "draconic-sorcery").features if f.id == "elemental-affinity").choices[0]
    assert [(o.name, o.grants.resistances) for o in ea.options] == [
        (t, [t]) for t in ("Acid", "Cold", "Fire", "Lightning", "Poison")]
    assert rules.get("subclass", "fiend-patron").always_prepared[3] == [
        "burning-hands", "command", "scorching-ray", "suggestion"]


def test_sidebars_are_the_class_text_not_a_feature(rules):
    pal = rules.get("class", "paladin")
    assert "**Breaking Your Oath**" in pal.text
    assert not any("Breaking Your Oath" in str(t) for f in pal.features for t in f.text)
    assert "**Expanding and Replacing a Spellbook**" in rules.get("class", "wizard").text


def test_small_capital_heading_names(rules):
    assert rules.get("spell", "acid-splash").name == "Acid Splash"
    assert rules.by_name("spell", "Acid Splash") is rules.get("spell", "acid-splash")


def test_starting_equipment_counts_and_notes(rules):
    f = {o.id: o for o in rules.get("class", "fighter").starting_equipment}
    assert f["A"].items[3].model_dump() == {"id": "javelin", "count": 8, "note": None}
    w = {o.id: o for o in rules.get("class", "warlock").starting_equipment}
    assert {"id": "dagger", "count": 2, "note": None} in [i.model_dump() for i in w["A"].items if not isinstance(i, str)]



# ---------------------------------------------------------------- origins, feats, conditions, gear (step 5)
def test_backgrounds(rules):
    a = rules.get("background", "acolyte")
    assert (a.abilities, a.feat, a.feat_choice) == (["int", "wis", "cha"], "magic-initiate", "cleric")
    assert a.grants.proficiencies.skills == ["insight", "religion"] and a.grants.proficiencies.tools == ["calligraphers-supplies"]
    eq = {o.id: o for o in a.equipment}
    assert [i if isinstance(i, str) else i.model_dump(exclude_none=True) for i in eq["A"].items] == [
        "calligraphers-supplies", {"id": "book", "note": "prayers"}, "holy-symbol",
        {"id": "parchment", "note": "10 sheets"}, "robe"]
    assert (eq["A"].gp, eq["B"].gp) == (8, 50)
    soldier = rules.get("background", "soldier").grants.proficiencies.tools[0]
    assert soldier.choose == 1 and soldier.from_ == ["dice", "dragonchess", "playing-cards", "three-dragon-ante"]
    assert rules.get("feat", "magic-initiate").choice_values == ["cleric", "druid", "wizard"]


def test_species(rules):
    human = rules.get("species", "human")
    assert human.size == ["Medium", "Small"] and human.height["Small"] == "about 2–4 feet tall"
    assert human.size_note == "chosen when you select this species"
    assert rules.get("species", "goliath").speed == 35
    assert rules.get("species", "dwarf").grants.senses == {"darkvision": 120}
    dragon = {t.id: t for t in rules.get("species", "dragonborn").traits}
    anc = dragon["draconic-ancestry"].choices[0].options
    assert len(anc) == 10 and {o.id: o.grants.resistances for o in anc}["gold"] == ["Fire"]
    assert any(not isinstance(x, str) and x.table.caption == "Draconic Ancestors" for x in dragon["draconic-ancestry"].text)
    elf = {t.id: t for t in rules.get("species", "elf").traits}["elven-lineage"].choices[0].options
    drow = next(o for o in elf if o.id == "drow")
    assert drow.always_prepared == {3: ["faerie-fire"], 5: ["darkness"]} and drow.grants.cantrips == ["dancing-lights"]
    gob = {t.id: t for t in rules.get("species", "goliath").traits}["giant-ancestry"].choices[0].options
    assert [o.id for o in gob][0] == "clouds-jaunt-cloud-giant" and len(gob) == 6
    versatile = {t.id: t for t in rules.get("species", "human").traits}["versatile"].choices[0]
    assert versatile.from_feats.category == "origin"


def test_feats(rules):
    f = {e.id: e for e in rules.all("feat")}
    assert sorted({e.category for e in f.values()}) == ["epic_boon", "fighting_style", "general", "origin"]
    assert [e.id for e in f.values() if e.category == "fighting_style"] == [
        "archery", "defense", "great-weapon-fighting", "two-weapon-fighting"]
    assert f["grappler"].prerequisite == "Level 4+, Strength or Dexterity 13+"
    assert f["magic-initiate"].repeatable and f["ability-score-improvement"].repeatable and not f["alert"].repeatable


def test_rules_of_play(rules):
    """Phase 3b: the Rules Glossary entries and the chapter rule the generated sections explain."""
    r = {e.id: e for e in rules.all("rule")}
    assert set(r) >= {
        "action", "bonus-action", "reaction", "attack", "dash", "disengage", "dodge", "help", "hide", "influence",
        "magic", "ready", "search", "study", "utilize", "opportunity-attacks", "unarmed-strike", "concentration",
        "bloodied", "temporary-hit-points", "death-saving-throw", "hit-point-dice", "short-rest", "long-rest",
        "one-spell-with-a-spell-slot-per-turn"}
    # the glossary sweep: every glossary term the generated texts or their packs use
    assert {"heroic-inspiration", "advantage", "disadvantage", "resistance", "cover", "critical-hit",
            "expertise", "grappling", "saving-throw", "damage-types"} <= set(r) and len(r) == 81
    assert (r["cone"].tag, r["burning"].tag, r["friendly"].tag) == ("Area of Effect", "Hazard", "Attitude")
    assert sorted(e.id for e in r.values() if e.tag == "Action") == [
        "attack", "dash", "disengage", "dodge", "help", "hide", "influence", "magic", "ready", "search", "study",
        "utilize"]
    assert "The DC equals 10 or half the damage taken (round down), whichever number is higher, up to a maximum "            "DC of 30." in r["concentration"].text[2]
    assert (r["concentration"].page, r["one-spell-with-a-spell-slot-per-turn"].page) == (179, 105)
    # step 10c: the spell components and the hands they use (Spells chapter, "Casting Spells")
    assert [r[x].name for x in ("components", "verbal-v", "somatic-s", "material-m")] == [
        "Components", "Verbal (V)", "Somatic (S)", "Material (M)"]
    assert r["somatic-s"].text == ["A Somatic component is a forceful gesticulation or an intricate set of gestures. "
                                   "A spellcaster must use at least one of their hands to perform these movements."]
    m = r["material-m"]
    assert m.pages == [105, 106] and len(m.text) == 2 and "Duration" not in " ".join(m.text)
    assert "but it can be the same hand used to perform Somatic components, if any." in m.text[0]
    assert m.text[1].endswith("to use a Spellcasting Focus, you must hold it unless its description says otherwise "
                              "(see “Equipment” for descriptions).")
    assert len(r["components"].text) == 1 and "A Verbal component is" not in r["components"].text[0]


def test_a_rule_heading_must_round_trip(srd_pdf):
    sys.path.insert(0, str(REPO))
    from dnd_doc_builder.content_yaml import load
    from tools.check_srd.run import check
    e = load(REPO / "src/dnd_doc_builder/rules/data/srd-5.2.1/glossary/attack.yaml").data
    assert check(e, [177]) == []
    bad = check({**e, "tag": "Bonus Action"}, [177])
    assert [(p.check, p.where, p.ours) for p in bad] == [("statline", "heading", "Attack [Bonus Action]")]


def test_conditions(rules):
    c = [e.id for e in rules.all("condition")]
    assert c == ["blinded", "charmed", "deafened", "exhaustion", "frightened", "grappled", "incapacitated", "invisible",
                 "paralyzed", "petrified", "poisoned", "prone", "restrained", "stunned", "unconscious"]
    assert rules.get("condition", "blinded").page == 177


def test_gear_packs_and_tools(rules):
    assert rules.get("gear", "hooded-lantern").name == "Lantern, Hooded"            # natural-order ids
    arrows = rules.get("gear", "arrows")
    assert (arrows.category, arrows.amount, arrows.storage, arrows.cost_gp) == ("Ammunition", 20, "Quiver", 1)
    assert rules.get("gear", "arcane-focus-orb").name == "Orb" and rules.get("gear", "arcane-focus").cost_gp is None
    assert rules.get("gear", "waterskin").weight_note == "full" and rules.get("pack", "entertainers-pack").weight_lb == 58.5
    burglar = rules.get("pack", "burglars-pack").contents
    assert {"id": "oil", "count": 7, "note": "flasks"} in [c.model_dump() for c in burglar if not isinstance(c, str)]
    lute = rules.get("tool", "lute")
    assert (lute.variant_of, lute.cost_gp, lute.weight_lb, lute.ability) == ("musical-instrument", 35, 2, "cha")
    smith = rules.get("tool", "smiths-tools")
    assert smith.craft[0].group.startswith("Any Melee weapon (except Club") and "iron-pot" in smith.craft
    bard = rules.get("class", "bard").proficiencies.tools[0]
    assert bard.choose == 3 and "lute" in bard.from_
    monk = rules.get("class", "monk").starting_equipment[0].items
    choice = next(i for i in monk if not isinstance(i, str) and getattr(i, "from_", None))
    assert choice.note == "chosen for the tool proficiency above" and "lute" in choice.from_ and "smiths-tools" in choice.from_


# ---------------------------------------------------------------- Phase 3a step 0 additions
def test_language_tables(rules):
    """The Standard Languages (1d12) and Rare Languages tables, p. 20, in print order."""
    langs = rules.all("language")
    std = [e for e in langs if e.rarity == "standard"]
    rare = [e for e in langs if e.rarity == "rare"]
    assert len(std) == 10 and len(rare) == 9 and all(e.page == 20 for e in langs)
    assert rules.get("language", "common").roll is None and rules.get("language", "dwarvish").roll == "3–4"
    assert rules.get("language", "orc").roll == "12" and rules.get("language", "thieves-cant").name == "Thieves’ Cant"
    assert [e.id for e in rare if e.text] == ["primordial"]             # the dialects footnote


def test_language_round_trip_catches_a_changed_cell(srd_pdf):
    sys.path.insert(0, str(REPO))
    from tools.check_srd.run import check
    e = {"id": "dwarvish", "kind": "language", "name": "Dwarvish", "source": "srd-5.2.1", "page": 20,
         "rarity": "standard", "roll": "3–4"}
    assert check(e, [20], checks=("table",)) == []
    assert check({**e, "roll": "3"}, [20], checks=("table",))[0].check == "table"
    rare = {k: v for k, v in e.items() if k != "roll"}
    assert check({**rare, "rarity": "rare"}, [20], checks=("table",))


def test_ability_score_improvement_and_epic_boon_are_feat_choices(rules):
    for cls in rules.all("class"):
        for fid in ("ability-score-improvement", "epic-boon"):
            ch = next(f for f in cls.features if f.id == fid).choices
            assert [(c.id, c.choose, c.from_feats.category) for c in ch] == [("feat", 1, None)], (cls.id, fid)


def test_weapon_mastery_and_expertise_choices(rules):
    def choice(cid, fid):
        return next(f for f in rules.get("class", cid).features if f.id == fid).choices
    bar = choice("barbarian", "weapon-mastery")[0]
    assert bar.choose_from_table == "weapon_mastery" and bar.from_weapons.weapon_kind == ["melee"]
    assert choice("fighter", "weapon-mastery")[0].from_weapons.category == ["simple", "martial"]
    for cid in ("paladin", "ranger", "rogue"):
        ch = choice(cid, "weapon-mastery")[0]
        assert (ch.choose, ch.from_weapons.proficient) == (2, True), cid
    for cid in ("bard", "rogue", "ranger"):
        ch = choice(cid, "expertise")[0]
        assert (ch.choose, ch.from_skills) == (2, "proficient"), cid
    deft = choice("ranger", "deft-explorer")
    assert [(c.id, c.choose) for c in deft] == [("expertise", 1), ("languages", 2)]
    assert deft[1].from_languages == "all"


def test_feat_grants_and_choices(rules):
    asi = rules.get("feat", "ability-score-improvement").grants.asi[0]
    assert (asi.points, asi.max_each, asi.max_score, len(asi.from_)) == (2, 2, 20, 6)
    gr = rules.get("feat", "grappler").grants.asi[0]
    assert (gr.choose, gr.from_, gr.amount) == (1, ["str", "dex"], 1)
    sk = rules.get("feat", "skilled").choices[0]
    assert (sk.choose, sk.from_skills, sk.from_tools) == (3, "all", "all")
    mi = {c.id: c for c in rules.get("feat", "magic-initiate").choices}
    assert list(mi) == ["spell-list", "cantrips", "spell", "ability"]
    assert [o.id for o in mi["spell-list"].options] == rules.get("feat", "magic-initiate").choice_values
    assert (mi["cantrips"].choose, mi["cantrips"].from_spells.level, mi["cantrips"].from_spells.list) == (2, 0, "feat_choice")
    boons = [e for e in rules.all("feat") if e.category == "epic_boon"]
    assert len(boons) == 7 and all(b.grants.asi[0].max_score == 30 for b in boons)
    assert rules.get("feat", "boon-of-spell-recall").grants.asi[0].from_ == ["int", "wis", "cha"]
    for e in rules.all("feat"):            # conditional effects stay text: no grants on these
        if e.category == "fighting_style" or e.id in ("alert", "savage-attacker"):
            assert e.grants is None and e.choices == [], e.id


def test_backgrounds_carry_the_2024_ability_increase(rules):
    for bg in rules.all("background"):
        (asi,) = bg.grants.asi
        assert (asi.points, asi.max_each, asi.from_) == (3, 2, bg.abilities), bg.id
