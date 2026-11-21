"""The committed SRD 5.2.1 rules data (Phase 2a: Elias's SRD content). The data tests need no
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
    assert sorted(e.id for e in rules.all("spell")) == sorted(SLICE_SPELLS)
    assert all(e.source == "srd-5.2.1" and rules.edition(e) == "2024" for e in rules.all())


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
