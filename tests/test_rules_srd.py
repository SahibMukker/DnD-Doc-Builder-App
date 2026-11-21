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


def test_the_slice_is_there(rules):
    assert [e.id for e in rules.all("class")] == ["cleric"]
    assert [e.id for e in rules.all("subclass")] == ["life-domain"]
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


# What the SRD data refers to but doesn't have yet, by kind. Phase 2b fills it in step by step
# (spells: step 2, classes: step 4, items: step 5); by the end of step 5 this is empty.
SRD_NOT_YET_CONVERTED = {"class", "item"}


def test_srd_cross_references(rules):
    from dnd_doc_builder.rules.xref import cross_references
    problems = cross_references(rules)
    other = [str(p) for p in problems if p.detail or p.kind not in SRD_NOT_YET_CONVERTED]
    assert other == [], "\n".join(other)
    if not SRD_NOT_YET_CONVERTED:
        assert problems == []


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
def test_every_entry_passes_the_verbatim_check_and_round_trips(srd_pdf):
    sys.path.insert(0, str(REPO))
    from tools.check_srd.run import run
    out = []
    assert run(log=out.append, write_report=False) == 0, out[0]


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
