"""Step 10d: the thin-entry report (generation/thin.py). It finds the entries whose text gives too little
to ground advice on (the fixture's one-liners before step 10b), stays quiet on complete text (the SRD,
Wren now), and never blocks a call."""
from __future__ import annotations

from dnd_doc_builder.cli import main
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import thin as T
from dnd_doc_builder.rules.loader import load_rules


def why(text, **kw):
    return T.reasons({"rules_id": "x:feature:y", "name": "Y", "text": [text], **kw})


def test_what_makes_an_entry_thin():
    # the fixture's text before step 10b
    assert why("As a Bonus Action, you restore a little health.", uses={"from_table": "k"}) == ["no amount"]
    assert why("When an ally near you is hit, you can steady them.") == ["thin text (11 words)", "no action type"]
    assert why("Your ward holds a moment longer.") == ["thin text (6 words)"]
    assert why("A crackle of light strikes a creature at a distance you can see.", casting_time={"unit": "action"},
               higher_level="The damage increases at higher levels.") == ["scaling without numbers"]
    assert why("A creature you touch regains a few Hit Points, and it feels much better for it.") == ["no amount"]
    assert why("You learn a trick. You can use it a number of times equal to your Wisdom modifier, and you "
               "regain no uses.") == []                                         # "regain" names the recovery


def test_complete_text_is_not_thin():
    # step 10b's Kindle and Keeper's Watch
    assert why("As a Bonus Action, you touch a creature within 5 feet of you. The creature regains Hit Points "
               "equal to 1d6 plus your Wisdom modifier.", uses={"from_table": "k"}) == []
    assert why("When an ally you can see within 5 feet of you is hit by an attack roll, you can take a Reaction "
               "to steady them.") == []
    assert why("When you hit a creature with an attack roll, you can push it 10 feet away.") == []   # your own act
    assert why("When you restore Hit Points to a creature, the first attack roll against it has Disadvantage "
               "before the start of your next turn.") == []           # the healing is the trigger, not the effect
    assert why("Opportunity Attacks have Disadvantage against you.") == []          # short, but a rules term
    assert why("You gain proficiency with three skills of your choice.") == []      # short, but a count
    assert why("") == []                                                            # an inline option: its table row
    assert T.reasons({"kind": "class", "text": ["A class."]}) == []                 # summaries aren't checked


def test_the_srd_is_almost_never_thin():
    rules = load_rules()
    ids = [f"srd-5.2.1:{k}:{e.id}" for k in ("class", "subclass", "species", "background", "feat") for e in rules.all(k)]
    parts = T.report(T.entries_of_ids(rules, ids))
    spells = T.report([{"rules_id": f"srd-5.2.1:spell:{e.id}", **e.model_dump(by_alias=True, exclude_none=True,
                                                                              mode="json")} for e in rules.all("spell")])
    assert [x[0] for x in parts + spells] == ["srd-5.2.1:subclass:thief/use-magic-device",        # the two known
                                              "srd-5.2.1:spell:dispel-magic"]                     # false positives


def test_wren_has_no_thin_entries_and_the_commands_say_so(capsys):
    assert T.report(T.entries_of_pack(P.character_pack(P.locate("wren-example"), "guide.combat"))) == []
    assert main(["claude", "thin", "wren-example", "srd-5.2.1:class:ranger"]) == 0
    out = capsys.readouterr().out
    assert "thin entries in wren-example: none" in out and "thin entries in srd-5.2.1:class:ranger: none" in out
