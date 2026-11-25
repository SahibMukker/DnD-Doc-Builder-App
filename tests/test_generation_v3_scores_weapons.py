"""Phase 3b step 11: two V3 additions. A current ability score is a template ({{score.wis}}), and a weapon's
attack uses its own template from the attacks table, never atk (the spell attack)."""
from __future__ import annotations

import pytest

from dnd_doc_builder.generation import pack as P
from test_generation_validators import blk, check, combat, combat_v5, long_para, output, wren   # noqa: F401

SCORE = "is the character's current Wisdom score"
ATK = "atk is the spell attack"


def v3(ctx, *blocks):
    return [m for m in check(ctx, output(*blocks, long_para()), "V3")]


@pytest.mark.parametrize("text", [
    "Take Ability Score Improvement at level 8 and put both points into Wisdom, which takes it from 18 to the maximum of 20.",
    "Your Wisdom 18 already powers every spell you cast.",
    "Your Wisdom score of 18 powers every spell you cast.",
])
def test_a_current_ability_score_must_be_a_template(combat, text):
    msgs = v3(combat, blk("para", text))
    assert any(SCORE in m.why and "{{score.wis}}" in m.why for m in msgs), msgs


@pytest.mark.parametrize("text", [
    "Take Ability Score Improvement at level 8 and put both points into Wisdom, which takes it from {{score.wis}} "
    "to the maximum of 20.",                                          # 20 isn't current: it's in the rules text
    "Grappler needs Strength or Dexterity 13+, which you have.",       # a prerequisite, not a score
    "Wisdom is your spellcasting ability, and level 8 raises it.",
])
def test_scores_that_arent_current_values_pass(combat, text):
    assert [m for m in v3(combat, blk("para", text)) if SCORE in m.why or "score" in m.why] == []


def test_another_abilitys_current_score_fails_too(combat):
    msgs = v3(combat, blk("para", "Your Strength 12 is enough for a boathook."))      # Wren's Strength is 12
    assert any("current Strength score" in m.why and "{{score.str}}" in m.why for m in msgs)


def test_a_weapon_at_the_spell_attack_fails(combat):
    row = ["Shield stowed", "{{ac_modes.no_shield}}", "One dagger, thrown at {{sgn(atk)}} to hit (20/60 ft)", "Free hand"]
    msgs = v3(combat, blk("table", header=["Mode", "AC", "Attack", "When"], rows=[row]))
    hit = [m for m in msgs if ATK in m.why]
    assert hit and hit[0].location == "blocks[0].rows[0][2]"
    assert "{{sgn(pb + max(mod.str, mod.dex))}} for the dagger" in hit[0].why     # the attacks table's template
    assert any(ATK in m.why for m in v3(combat, blk("para", "Your Unarmed Strike hits at {{sgn(atk)}}.")))


def test_a_spell_at_the_spell_attack_and_a_weapon_at_its_own_pass(combat):
    ok = [blk("para", "Spark hits at {{sgn(atk)}} to hit. A thrown dagger hits at {{sgn(pb + max(mod.str, mod.dex))}}.")]
    assert [m for m in v3(combat, *ok) if ATK in m.why] == []


def test_the_pack_lists_each_weapons_templates(wren):
    t = P.character_pack(wren, "guide.combat").layer("subject")
    assert "# Weapon attack templates" in t and "to_hit: '{{sgn(pb + max(mod.str, mod.dex))}}'" in t
    assert "Weapon attacks: A weapon's attack bonus" in P.character_pack(wren, "guide.combat").layer("static")
