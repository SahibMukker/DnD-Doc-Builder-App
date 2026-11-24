"""Phase 3b, style guide v2: V2 fails invented Title-Case names (multi-word mid-sentence, or bold),
V3 fails a character's own counts written as number words, and layer 2 holds the options of the
character's next two choice levels. Wren is invented; nothing here reads the resources folder."""
from __future__ import annotations

import pytest

from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import validators as V
from test_generation_validators import FILL, _no_v5, blk, check, output
from test_generation_pack import make_wren


@pytest.fixture(scope="module")
def wren(tmp_path_factory):
    return make_wren(tmp_path_factory.mktemp("wren-nc"))


@pytest.fixture(scope="module")
def combat(wren):
    return _no_v5(V.character_context(wren, P.character_pack(wren, "guide.combat")))


def para(text):
    return output(blk("para", text + " " + FILL * 14))


# ================================================================ V2: Title-Case phrases
@pytest.mark.parametrize("text", ["Then call on the Lantern Surge to push them back.",
                                  "**Lantern Surge** pushes the dark back.",
                                  "Keep your **Ember Ward** ready."])
def test_v2_an_invented_title_case_name_fails(combat, text):
    assert any("Lantern Surge" in m.what or "Ember Ward" in m.what for m in check(combat, para(text), "V2")), text


@pytest.mark.parametrize("block", [
    blk("bullets", items=["**Hold The Line.** Stand in the doorway so nothing gets past.", "Keep it lit."]),
    blk("h3", "Hold The Line"),
    blk("para", "Lantern Surge is a name you won't find here."),            # sentence start, plain: a warning
    blk("para", "Keep your Lantern close."),                                # one word: a warning
])
def test_v2_lead_ins_headings_and_single_words_dont_fail(combat, block):
    t = output(block, blk("para", FILL * 14))
    assert not check(combat, t, "V2"), block


def test_v2_names_from_the_pack_pass_as_phrases(combat):
    t = para("Wren Example stands firm; provoke an Opportunity Attack only when it's worth it, and take Bonus "
             "Actions first.")
    assert not check(combat, t, "V2")


# ================================================================ V3: counts in words
@pytest.mark.parametrize("text", ["Kindle has two uses.", "You can do this twice per Long Rest.",
                                  "You make two attacks.", "You have four level 1 spell slots."])
def test_v3_a_count_in_words_fails_when_it_is_a_current_value(combat, text):
    msgs = check(combat, para(text), "V3")
    assert msgs and "template" in msgs[0].why, text


@pytest.mark.parametrize("text", ["Ask yourself three questions each turn.", "There are two ways to fight.",
                                  "Once per turn you can add it.", "Spend a level 3 spell slot on it.",
                                  "Your level 1+ slots all work.", "Kindle has {{col.kindle}} uses."])
def test_v3_counts_that_arent_game_values_pass(combat, text):
    assert not check(combat, para(text), "V3"), text


def test_v3_a_count_in_words_that_isnt_a_current_value_passes(combat):
    assert 6 not in V.derived_values(combat)
    assert not check(combat, para("It has six charges."), "V3")


# ================================================================ layer 2: the next two choice levels
def test_layer_2_holds_the_next_two_choice_levels(wren):
    pk = P.character_pack(wren, "guide.build-paths")
    t = pk.layers[1].text
    assert "# Choices at the next 2 choice levels, with every allowed option" in t
    part = t[t.index("# Choices at the next"):]
    assert "level: 8" in part and "level: 12" in part and "level: 16" not in part
    assert "srd-5.2.1:feat:grappler" in part and "srd-5.2.1:feat:grappler" in pk.rules_ids
    assert "name: Grappler" in part                                   # the option's entry, not only its id


def test_build_paths_may_name_a_listed_option_and_nothing_else(wren):
    ctx = _no_v5(V.character_context(wren, P.character_pack(wren, "guide.build-paths")))
    ok = output(blk("para", "At level 8, take Grappler if you hold the line. " + FILL * 12))
    assert not check(ctx, ok, "V2")
    bad = output(blk("para", "At level 8, take Alert to act first. " + FILL * 12))
    assert any("'Alert'" in m.what for m in check(ctx, bad, "V2"))


def test_v2_a_bold_lead_in_starting_with_a_spell_name_is_the_ordinary_word(combat):
    t = output(blk("bullets", items=["**Command it every turn.** Your bonus action steers it.",
                                     "**Heal sparingly.** Save the slots."]), blk("para", FILL * 14))
    assert not check(combat, t, "V2")
    assert any("'Command'" in m.what for m in check(combat, para("**Command** is the spell to learn."), "V2"))


def test_v2_sizes_and_creature_types_are_no_invented_names(combat):
    assert not check(combat, para("It is a Medium Humanoid, and its drake is a Small Dragon."), "V2")
