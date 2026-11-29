"""Phase 3c step 1: the benchmark inputs. play_intent (D19), playbook approval, the coverage / hold_back /
party_play / next_level_plan form checks, next_level and the party chunk in the pack, the intent check
with its one regeneration, and the "never" / "always" warning (style v5). Offline: crafted playbooks
and a fake transport; the real-character checks read the resources folder and skip without it."""
from __future__ import annotations

import copy
import json

import pytest

from dnd_doc_builder.characters import playbook as PBF
from dnd_doc_builder.characters.models import CharacterFile, PlayIntent, must_use_parts
from dnd_doc_builder.characters.resolve import resolve
from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import claims as V6
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import intent as IC
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import playbook as GP
from dnd_doc_builder.generation.validators import character_context, errors
from test_generation_guide import PLAYBOOK_BODY, REASON, put_playbook, wren   # noqa: F401  (the fixture)
from test_generation_playbook import CLAIMS, reply
from test_generation_validators import Seq

INTENT = {"text": "Keep the lantern lit and the front-line ally standing; stay in the second rank and never chase.",
          "must_use": ["fixture:spell:lantern-ward"], "avoid": ["leaving the lantern unlit"], "status": "approved"}


def body(**changes):
    b = copy.deepcopy(PLAYBOOK_BODY)
    b.update(changes)
    return b


def out_of(b, grounded=("fixture:class:warden/kindle", "fixture:spell:spark")):
    return GP.PlaybookOut.model_validate({**b, "grounded_in": list(grounded), "reviewer_notes": ""})


def form(f, b, grounded=("fixture:class:warden/kindle", "fixture:spell:spark")):
    return [(m.location, m.what) for m in GP.structure_3c(f, out_of(b, grounded))]


FACTS = {"coverage": {"fixture:class:warden/kindle": ["Kindle"], "fixture:spell:glimmer": ["Glimmer"]},
         "must_use": [], "party": [],
         "gains": ["fixture:subclass:lantern-path/deep-lantern"]}


def set_intent(folder, intent=INTENT):
    d = load(folder / "character.yaml").data
    d["play_intent"] = intent
    (folder / "character.yaml").write_bytes(dump(d).encode("utf-8"))


def fake(monkeypatch, texts):
    f = Seq(texts)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    return f


# ---------------------------------------------------------------- play_intent
def test_play_intent_is_proposed_until_approved_and_must_use_names_rules_ids():
    pi = PlayIntent(text="Front line.", must_use=["srd-5.2.1:spell:healing-word",
                                                 "fixture:boon:river-blessing (Calm Water)",
                                                 "srd-5.2.1:class:sorcerer/metamagic/quickened-spell"])
    assert pi.status == "proposed"
    assert must_use_parts(pi.must_use[1]) == ("fixture:boon:river-blessing", "Calm Water")
    assert must_use_parts(pi.must_use[2]) == ("srd-5.2.1:class:sorcerer/metamagic/quickened-spell", None)
    with pytest.raises(ValueError):
        PlayIntent(text="x", must_use=["Healing Word"])


def test_a_must_use_id_the_rules_data_lacks_is_a_conflict(wren):
    from dnd_doc_builder.rules.loader import load_rules
    d = load(wren / "character.yaml").data
    d["play_intent"] = {**INTENT, "must_use": ["fixture:spell:no-such-spell"]}
    r = resolve(CharacterFile.model_validate(d), load_rules(private=[P.FIXTURES / "rules"]))
    assert [c.code for c in r.conflicts] == ["intent"]


def test_no_playbook_is_written_from_a_proposed_intent(wren, monkeypatch, capsys):
    set_intent(wren, {**INTENT, "status": "proposed"})
    f = fake(monkeypatch, [])
    assert main(["claude", "playbook", "wren-example", "--mode", "live"]) == 1
    assert "play_intent is proposed" in capsys.readouterr().err and f.sent == []


# ---------------------------------------------------------------- approval
def test_a_generated_playbook_is_proposed_and_the_guide_refuses_it_until_approved(wren, monkeypatch, capsys):
    put_playbook(P.locate("wren-example"), status="proposed")
    f = fake(monkeypatch, [])
    assert main(["claude", "guide", "wren-example", "--mode", "live", "--section", "guide.intro"]) == 1
    assert "is proposed, not approved" in capsys.readouterr().err and f.sent == []
    assert main(["claude", "playbook", "wren-example", "--approve"]) == 0
    assert "approved (was proposed)" in capsys.readouterr().out
    *_, (d, c, rules, r, ch) = P.character_layer(P.locate("wren-example"), with_playbook=False)
    assert PBF.current(PBF.path_of(wren), d, r, rules) == (True, "generated-current")


def test_a_hand_edit_approves_it_and_a_3b_playbook_counts_as_approved(wren):
    path = put_playbook(P.locate("wren-example"), status="proposed")
    *_, (d, c, rules, r, ch) = P.character_layer(P.locate("wren-example"), with_playbook=False)
    data = load(path).data
    data["playbook"]["role"]["decision"] = "You keep the lantern lit."                   # edited by hand: locked
    path.write_bytes(dump(data).encode("utf-8"))
    assert PBF.current(path, d, r, rules) == (True, "locked")
    data = load(path).data
    data["playbook"]["role"]["decision"] = PLAYBOOK_BODY["role"]["decision"]
    del data["generated"]["status"]                                                     # as 3b wrote them
    path.write_bytes(dump(data).encode("utf-8"))
    assert PBF.current(path, d, r, rules) == (True, "generated-current")


def test_approving_changes_neither_hash(wren):
    path = put_playbook(P.locate("wren-example"), status="proposed")
    before = load(path).data["generated"]
    assert PBF.approve(path) == "proposed"
    after = load(path).data["generated"]
    assert after["status"] == "approved" and {k: v for k, v in after.items() if k != "status"} == \
        {k: v for k, v in before.items() if k != "status"}


# ---------------------------------------------------------------- the 3c form checks
def test_the_crafted_good_playbook_passes_the_3c_checks():
    assert form(FACTS, body()) == []


def test_hold_back_is_required():
    assert form(FACTS, body(hold_back=[])) == [("hold_back", "empty")]


def test_a_limited_use_feature_is_planned_or_skipped_with_a_reason():
    b = body(healing_order=[{"step": "Mend with a level 1 spell slot.", "reason": REASON}])
    assert form(FACTS, b) == [("coverage", "fixture:class:warden/kindle (Kindle)")]        # not named any more
    assert form(FACTS, b, grounded=("fixture:spell:spark",)) == [("coverage", "fixture:class:warden/kindle (Kindle)")]
    b["skipped"] = PLAYBOOK_BODY["skipped"] + [{"rules_id": "fixture:class:warden/kindle",
                                                "reason": "it has no place in this fight plan"}]
    assert form(FACTS, b) == []
    assert form(FACTS, body(healing_order=PLAYBOOK_BODY["healing_order"]), grounded=("fixture:spell:spark",)) == \
        [("coverage", "fixture:class:warden/kindle (Kindle)")]                             # named, not grounded


def test_skipped_is_only_for_the_characters_own_features_or_must_use():
    b = body(skipped=PLAYBOOK_BODY["skipped"] + [{"rules_id": "fixture:spell:spark", "reason": "no"}])
    assert form(FACTS, b) == [("skipped[1].rules_id", "fixture:spell:spark")]
    own = {**FACTS, "features": ["fixture:species:fenling/riverborn"]}     # a trait without uses: may be skipped
    assert form(own, body(skipped=PLAYBOOK_BODY["skipped"] + [{"rules_id": "fixture:species:fenling/riverborn",
                                                                "reason": "no use in a fight"}])) == []


def test_must_use_is_planned_or_skipped():
    f = {**FACTS, "must_use": [("fixture:spell:lantern-ward", "fixture:spell:lantern-ward", ["Lantern Ward"])]}
    assert form(f, body()) == [("must_use", "fixture:spell:lantern-ward")]      # named in slot_plan, not grounded
    assert form(f, body(), grounded=("fixture:class:warden/kindle", "fixture:spell:lantern-ward")) == []


def test_party_play_names_only_the_packs_party():
    b = body(party_play=[{"with": "Bram", "combo": "x", "reason": REASON}])
    assert form(FACTS, b) == [("party_play[0].with", "Bram")]
    assert form({**FACTS, "party": ["Bram"]}, b) == []


def test_next_level_plan_names_real_gains_once():
    assert form(FACTS, body(next_level_plan=[])) == [("next_level_plan", "empty")]
    g = {"gain": "slots:3", "decision": "x", "reason": REASON}
    assert form(FACTS, body(next_level_plan=[g])) == [("next_level_plan[0].gain", "slots:3")]
    assert form({**FACTS, "gains": []}, body()) == [
        ("next_level_plan[0].gain", "fixture:subclass:lantern-path/deep-lantern"), ("next_level_plan", "not empty")]


def test_the_whole_validate_runs_the_3c_checks(wren):
    subj = P.locate("wren-example")
    pk = P.character_pack(subj, "playbook")
    msgs = GP.validate(character_context(subj, pk), reply(body(hold_back=[])))
    assert ("hold_back", "empty") in [(m.location, m.what) for m in errors(msgs)]


# ---------------------------------------------------------------- the pack: next_level and party
def test_the_playbook_pack_holds_the_next_level_from_the_level_up_dry_run(wren):
    subj = P.locate("wren-example")
    text = P.character_pack(subj, "playbook").layers[1].text
    assert "# The next level (level 6" in text and "fixture:subclass:lantern-path/deep-lantern" in text
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    nxt = P.next_level(subj, d, rules, r)
    assert [g["gain"] for g in nxt["gains"]] == ["fixture:subclass:lantern-path/deep-lantern"]
    assert GP.facts(subj)["gains"] == ["fixture:subclass:lantern-path/deep-lantern"]


def test_elias_next_level_and_party(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    from dnd_doc_builder.generation import consent as CS
    subj = P.locate(ELIAS_SLUG)
    f = GP.facts(subj)
    assert f["gains"] == ["srd-5.2.1:class:cleric/sear-undead", "srd-5.2.1:spell:mass-healing-word",
                          "srd-5.2.1:spell:revivify", "slots:3", "prepared:+2"]
    *_, (d, c0, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    gains = {g["gain"]: g["what"] for g in P.next_level(subj, d, rules, r)["gains"]}
    assert gains["slots:3"] == "new spell slot level 3 (2 slots)"        # the 2024 Cleric table at level 5
    text = P.character_pack(subj, "playbook").layers[1].text
    assert "srd-5.2.1:spell:spirit-guardians" in text                    # a 3rd-level cleric spell, for slots:3
    reg = CS.load_register()
    assert all(CS.slug_for(n, reg) is not None and "api" in reg.characters[CS.slug_for(n, reg)].scope
               for n in f["party"]) and len(f["party"]) == 2
    camp = load(content_1b / "campaigns" / "sallow" / "campaign.yaml").data
    held = [p["character"] for p in camp["party"] if p["character"] not in f["party"] and
            CS.slug_for(p["character"], reg) != ELIAS_SLUG]
    assert held and not CS.scan([("subject", text)], CS.withheld_names(held, reg))
    # coverage: every boon and every must_use part is asked for (ids and names read from his file)
    c = CharacterFile.model_validate(load(subj.folder / "character.yaml").data)
    cov = f["coverage"]
    assert set(c.build.boons) <= set(cov)
    for item in c.play_intent.must_use:
        rid, part = must_use_parts(item)
        if part and rid in c.build.boons:
            assert part in cov[rid]
    assert [x[0] for x in f["must_use"]] == c.play_intent.must_use


# ---------------------------------------------------------------- the intent check
def test_verify_checks_the_quotes_and_spots_an_explained_field():
    pi = PlayIntent(**INTENT)
    b = body(position={"decision": "Stand at the back, far from everyone.",
                       "reason": "The intent says stay in the second rank and never chase, but the lantern's rule "
                                 "needs reach."})
    rep = IC.IntentReport(findings=[
        IC.IntentFinding(playbook_field="position.decision", sentence="Stand at the back, far from everyone.",
                         intent_item="stay in the second rank", why="x"),
        IC.IntentFinding(playbook_field="role.decision", sentence="not this text", intent_item="leaving the lantern "
                         "unlit", why="y")], reviewer_notes="")
    checked = IC.verify(rep, pi, b)
    assert [(c.verified, c.explained) for c in checked] == [(True, True), (False, False)]
    assert IC.note(checked) is None                           # explained, or unverified: nothing to regenerate


INTENT_HIT = json.dumps({"findings": [{"playbook_field": "position.decision",
                                       "sentence": PLAYBOOK_BODY["position"]["decision"],
                                       "intent_item": "leaving the lantern unlit", "why": "x"}], "reviewer_notes": ""})
INTENT_OK = json.dumps({"findings": [], "reviewer_notes": ""})


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_a_contradiction_regenerates_the_playbook_once_with_the_item_quoted(wren, monkeypatch, capsys):
    set_intent(wren)
    PBF.path_of(wren).unlink()
    ground = ("fixture:class:warden/kindle", "fixture:spell:lantern-ward", "fixture:spell:spark")
    f = fake(monkeypatch, [reply(grounded=ground), CLAIMS, INTENT_HIT, reply(grounded=ground), CLAIMS, INTENT_OK])
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write"]) == 0
    out = capsys.readouterr().out
    assert "regenerated once for the intent check" in out and len(f.sent) == 6
    regen = json.dumps(f.sent[3]["messages"])
    assert "leaving the lantern unlit" in regen and "position.decision" in regen
    notes = load(wren / "playbook.yaml").data["generated"]["review_notes"]
    assert len(notes) == 1 and "leaving the lantern unlit" in notes[0]["text"]


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_what_is_left_after_the_regeneration_is_reported_not_regenerated_again(wren, monkeypatch, capsys):
    set_intent(wren)
    PBF.path_of(wren).unlink()
    ground = ("fixture:class:warden/kindle", "fixture:spell:lantern-ward", "fixture:spell:spark")
    f = fake(monkeypatch, [reply(grounded=ground), CLAIMS, INTENT_HIT, reply(grounded=ground), CLAIMS, INTENT_HIT])
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write"]) == 0
    assert "1 finding(s) left after the regeneration" in capsys.readouterr().out and len(f.sent) == 6


# ---------------------------------------------------------------- style v5: "never" / "always"
def test_never_without_a_supported_rule_claim_is_a_warning():
    blocks = [{"para": "Never swap Bless for another spell. You can't cast a second Concentration spell and keep "
                       "the first."}, {"para": "Always stand within 30 feet of the party."}]
    rep = V6.ClaimReport(claims=[V6.Claim(location="[1]", claim="You can't concentrate on two spells at once",
                                          verdict="supported", quote="")], reviewer_notes="")
    warns = V6.absolutes(rep, blocks)
    assert [(m.location, m.level, m.code) for m in warns] == [("line [1]", "warning", "absolute"),
                                                              ("line [2]", "warning", "absolute")]
    rep2 = V6.ClaimReport(claims=[V6.Claim(location="[1]", claim="never swap Bless for another spell",
                                           verdict="supported", quote="")], reviewer_notes="")
    assert [m.location for m in V6.absolutes(rep2, blocks)] == ["line [2]"]


def test_an_intent_item_copied_with_its_label_still_verifies():
    pi = PlayIntent(**INTENT)
    rep = IC.IntentReport(findings=[
        IC.IntentFinding(playbook_field="position.decision", sentence=PLAYBOOK_BODY["position"]["decision"],
                         intent_item="avoid: leaving the lantern unlit", why="x"),
        IC.IntentFinding(playbook_field="position.decision", sentence=PLAYBOOK_BODY["position"]["decision"],
                         intent_item="fixture:spell:lantern-ward", why="a must_use item")], reviewer_notes="")
    assert [c.verified for c in IC.verify(rep, pi, body())] == [True, True]


# ---------------------------------------------------------------- round 2 (the reviewer's notes on benchmark run 1)
from dnd_doc_builder.generation import checks3c as CK  # noqa: E402


def test_the_prepared_picks_come_from_their_options():
    f = {**FACTS, "gains": FACTS["gains"] + ["prepared:+1"], "options": {"prepared:+1": ["Lantern Ward", "River Call"]}}
    nlp = PLAYBOOK_BODY["next_level_plan"] + [{"gain": "prepared:+1", "decision": "Prepare something useful.",
                                               "reason": REASON}]
    assert form(f, body(next_level_plan=nlp)) == [("next_level_plan[1].decision", "prepared:+1")]
    nlp[1] = {"gain": "prepared:+1", "decision": "Prepare River Call.", "reason": REASON}
    assert form(f, body(next_level_plan=nlp)) == []
    assert form(f, body()) == [("next_level_plan", "prepared:+1 missing")]


def test_elias_prepared_options_are_the_level_3_cleric_spells(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    f = GP.facts(P.locate(ELIAS_SLUG))
    opts = f["options"]["prepared:+2"]
    assert "Spirit Guardians" in opts and "Mass Healing Word" not in opts and "Revivify" not in opts
    assert "Spirit Guardians" in f["concentration"]                      # a next-level Concentration option


def test_every_known_cantrip_is_in_the_coverage(wren):
    cov = GP.facts(P.locate("wren-example"))["coverage"]
    assert {"fixture:spell:spark", "fixture:spell:glimmer"} <= set(cov)


def test_the_concentration_plan_names_a_default_and_a_swap():
    f = {**FACTS, "concentration": ["Steady Light", "Lantern Ward"]}
    assert form(f, body()) == [("concentration_plan", "names ['Steady Light']")]
    cp = {"decision": "Steady Light at the start of a hard fight; swap to Lantern Ward when the party is spread out.",
          "reason": REASON}
    assert form(f, body(concentration_plan=cp)) == []


@pytest.mark.parametrize("step, off", [
    ("**Would an enemy attack roll drop someone to 0 Hit Points?** Use the boon.", True),
    ("**An enemy leaves your reach:** cast a cantrip at it.", True),
    ("**Is an ally at 0 Hit Points?** Healing Word, then attack.", False),
    ("**Is it turn one of a hard fight?** Bless.", False),
    ("**Off your turn:** your Reaction goes to the cantrip.", False),
])
def test_a_step_triggered_by_another_creatures_roll_or_turn_is_off_turn(step, off):
    assert CK.off_turn_trigger(step) is off


def test_the_playbook_keeps_off_turn_steps_out_of_healing_order():
    ho = [{"step": "An enemy attack roll would drop an ally: use the boon to replace the d20.", "reason": REASON}] + \
        PLAYBOOK_BODY["healing_order"]
    assert form(FACTS, body(healing_order=ho)) == [("healing_order[0].step", repr(ho[0]["step"][:70]))]


def test_bans_without_a_rule_are_warnings_but_hold_back_is_exempt():
    blocks = [{"para": "concentration_plan.decision: Do not cast Guidance mid-fight."},
              {"para": "hold_back[0].step: Don't heal an ally who is only scratched."}]
    rep = V6.ClaimReport(claims=[], reviewer_notes="")
    assert [m.location for m in V6.absolutes(rep, blocks)] == ["line [1]"]


def test_guide_combat_needs_the_combos_table_with_the_party_and_a_next_level_combo(wren):
    from dnd_doc_builder.generation import validators as V
    from test_generation_validators import blk, output
    subj = P.locate("wren-example")
    put_playbook(subj, body(party_play=[{"with": "Bram", "combo": "x", "reason": REASON}]))
    pk = P.character_pack(subj, "guide.combat")
    ctx = character_context(subj, pk)
    steps = blk("numbered", items=["**Is an ally down?** Mend.", "**Would an enemy attack roll hit Bram?** Kindle."])
    table = blk("table", header=["Combo", "How it works", "When"], rows=[["Kindle and Spark", "x", "a long fight"]])
    out = V.parse_output(output(blk("para", "x " * 300), steps, table))[0]
    whats = [m.what for m in V.v4(ctx, out)]
    assert "'Would an enemy attack roll hit Bram?'" in whats              # the off-turn step
    assert "Bram" in whats and "no next-level combo" in whats             # the table's content
    out2 = V.parse_output(output(blk("para", "x " * 300), steps))[0]
    assert "no combos-table" in [m.what for m in V.v4(ctx, out2)]


def test_v2_concentration_never_sends_a_combat_spell_between_fights(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    from dnd_doc_builder.generation import validators as V
    from test_generation_validators import blk, output
    subj = P.locate(ELIAS_SLUG)
    pk = P.character_pack(subj, "v2.concentration")
    ctx = character_context(subj, pk)
    bad = V.parse_output(output(blk("para", "Bless is your fight spell; keep Shield of Faith for between fights.")))[0]
    # Bless is in the first clause, about fights: only Shield of Faith's clause sends a combat spell between fights
    good = V.parse_output(output(blk("para", "Bless is your fight spell; Guidance is for between fights.")))[0]
    assert [m.what.split(":")[0] for m in CK.between_fights_checks(ctx, bad)] == ["Shield of Faith"]
    assert CK.between_fights_checks(ctx, good) == []


def test_a_character_without_base_layouts_gets_the_class_columns_as_templates(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    d, c, rules, r, ch, camp = P._load(P.locate(ELIAS_SLUG))
    assert ch.t("{{col.channel_divinity}}") == str(r.columns["channel_divinity"])


# ---------------------------------------------------------------- after round 2 (the reviewer's five fixes, first attempts)
def test_v7_drops_a_finding_it_says_isnt_real():
    from dnd_doc_builder.generation import consistency as V7
    mk = lambda why, a="x", b="y": V7.Finding(topic="defaults", section_a="guide.combat", sentence_a=a,
                                              section_b="playbook", sentence_b=b, playbook_field="", why=why)
    assert not V7.real(mk("placeholder"))
    assert not V7.real(mk("Not a real contradiction; wording differs only trivially."))
    assert not V7.real(mk("listed by mistake"))
    assert not V7.real(mk("a real one", b=""))
    assert V7.real(mk("The section casts Bless only in the hardest fight; the playbook on every first turn."))
    assert "[]" in json.dumps(V7.SCHEMA) or V7.SCHEMA["properties"]["findings"].get("minItems") is None


def test_a_v7_regeneration_note_keeps_the_trigger_and_every_table_row():
    from dnd_doc_builder.generation import consistency as V7
    f = V7.Finding(topic="defaults", section_a="v2.concentration", sentence_a="a", section_b="playbook",
                   sentence_b=PLAYBOOK_BODY["role"]["decision"], playbook_field="role.decision", why="w")
    (slot, note), = V7.triggers([V7.Checked(f, True)], PLAYBOOK_BODY, {"v2.concentration": {}})
    assert "not narrower, not wider" in note and "keep every row" in note


def test_the_concentration_plan_ranks_every_prepared_concentration_spell():
    f = {**FACTS, "concentration": ["Steady Light", "Lantern Ward", "Hush"], "concentration_now": ["Steady Light",
                                                                                                  "Lantern Ward", "Hush"]}
    cp = {"decision": "Steady Light at the start of a hard fight; swap to Lantern Ward when the party is spread out.",
          "reason": REASON}
    assert form(f, body(concentration_plan=cp)) == [("concentration_plan", "leaves out Hush")]
    cp["decision"] += " Hush only to cross a guarded room."
    assert form(f, body(concentration_plan=cp)) == []


def test_turn_plan_steps_stand_alone_and_touch_spells_say_next_to_you(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    from dnd_doc_builder.generation import validators as V
    from test_generation_validators import blk, output
    subj = P.locate(ELIAS_SLUG)
    ctx = character_context(subj, P.character_pack(subj, "guide.combat"))
    steps = blk("bullets", items=["**Is an ally at 0 Hit Points?** Healing Word on them.",
                                  "**Is that ally still down?** Cure Wounds.",
                                  "**Is an ally next to you badly hurt?** Cure Wounds (action, touch)."])
    out = V.parse_output(output(steps))[0]
    msgs = [(m.location, m.what) for m in CK.standalone_checks(ctx, out)]
    assert msgs == [("blocks[0].items[1]", "'that ally'"), ("blocks[0].items[1]", "Cure Wounds")]


def test_v2_concentration_lists_every_concentration_spell(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    from dnd_doc_builder.generation import validators as V
    from test_generation_validators import blk, output
    subj = P.locate(ELIAS_SLUG)
    ctx = character_context(subj, P.character_pack(subj, "v2.concentration"))
    out = V.parse_output(output(blk("para", "Bless is the default; Spirit Guardians from level 5.")))[0]
    (m,) = CK.every_concentration_spell(ctx, out)
    assert "Shield of Faith" in m.what and "Spiritual Weapon" in m.what and "Guidance" in m.what


def test_v2_checks_a_known_word_inside_a_phrase_without_joining_its_neighbour():
    """The first attempts of both benchmark rounds failed on "Hit Point Dice and Battle Medic" (V2 joined a known
    phrase to the name after it)."""
    from dnd_doc_builder.generation import validators as V
    from test_generation_validators import blk, output
    subj = P.locate("wren-example")
    ctx = character_context(subj, P.character_pack(subj, "playbook"))
    for text, bad in [("Spend Hit Point Dice and Kindle first.", []),
                      ("Spend Hit Point Dice and Grand Feather first.", ["'Grand Feather'"])]:
        out = V.parse_output(output(blk("para", text)))[0]
        hits, unknown = V.name_hits(ctx, out)
        assert [m.what for m in V.v2(ctx, hits, unknown) if m.level == "error"] == bad, text


def test_a_must_use_option_id_may_be_grounded(content_1b, private_rules):
    from conftest import ELIAS_SLUG
    subj = P.locate(ELIAS_SLUG)
    c = CharacterFile.model_validate(load(subj.folder / "character.yaml").data)
    ids = set(P.character_pack(subj, "playbook").rules_ids)
    assert {must_use_parts(x)[0] for x in c.play_intent.must_use} <= ids


# ---------------------------------------------------------------- 3c: a player's note about a coming choice
def test_next_choices_follows_a_players_note_or_says_why_not():
    key = "fixture:class:warden/ability-score-improvement/feat@8"
    f = {**FACTS, "slot_levels": [], "choices": {
            (8, key): (1, ["srd-5.2.1:feat:ability-score-improvement", "srd-5.2.1:feat:grappler"]),
            (12, "fixture:class:warden/ability-score-improvement/feat@12"): (1, ["srd-5.2.1:feat:ability-score-improvement"])},
         "option_names": {"srd-5.2.1:feat:ability-score-improvement": "Ability Score Improvement",
                          "srd-5.2.1:feat:grappler": "Grappler"}}

    def note_msgs(notes, reason=REASON):
        b = body()
        b["next_choices"][0]["reason"] = reason
        return [m.why for m in GP.structure({**f, "notes": notes}, out_of(b)) if "player's note" in m.why]

    assert note_msgs([]) == []
    assert note_msgs([(key, "planned at 8: Ability Score Improvement, Wisdom")]) == []         # followed
    assert note_msgs([(key, "planned at 8: Grappler")]) == \
        ["the player's note says 'planned at 8: Grappler': follow it, or say in the reason why not"]
    assert note_msgs([(key, "planned at 8: Grappler")], reason="Against the player's note: Grappler needs Str 13.") == []


# ---------------------------------------------------------------- 3c step 8: the playbook's self-check
def test_the_self_check_verifies_a_pair_of_playbook_lines_and_quotes_both_in_the_note():
    """One playbook line against another (the default against hold_back): both quotes checked; a verified pair
    is never explained away, and its note quotes both fields and asks for one trigger."""
    pi = PlayIntent(**INTENT)
    b = body(concentration_plan={"decision": "Steady Light on the first turn nobody needs Kindle.",
                                 "reason": "The intent says stay in the second rank."},
             hold_back=[{"step": "Save Steady Light for the day's hardest fight.", "reason": REASON}])
    pair = dict(playbook_field="concentration_plan.decision", sentence="Steady Light on the first turn nobody needs Kindle.",
                intent_item="", why="One opens every fight with it, the other saves it.",
                other_field="hold_back[0].step", other_sentence="Save Steady Light for the day's hardest fight.")
    rep = IC.IntentReport(findings=[IC.IntentFinding(**pair),
                                    IC.IntentFinding(**{**pair, "other_sentence": "not this text"}),
                                    IC.IntentFinding(**{**pair, "other_field": "concentration_plan.decision"})],
                          reviewer_notes="")
    checked = IC.verify(rep, pi, b)
    assert [(c.verified, c.explained) for c in checked] == [(True, False), (False, False), (False, False)]
    note = IC.note(checked)
    assert note.count("Playbook `") == 1 and "`concentration_plan.decision` said \"Steady Light on the first turn" in note
    assert "`hold_back[0].step` said \"Save Steady Light for the day's hardest fight.\"" in note
    assert "same trigger in both fields" in note
    assert any("against hold_back[0].step" in line for line in IC.lines(checked, rep))


def test_the_self_check_is_asked_in_the_same_call_with_a_strict_schema():
    task = IC.TASK.read_text(encoding="utf-8")
    assert "against itself" in task and "`hold_back`" in task and "`concentration_plan`" in task
    item = IC.SCHEMA["properties"]["findings"]["items"]
    assert sorted(item["required"]) == sorted(item["properties"]) and "other_field" in item["required"]
    assert not any("default" in v for v in item["properties"].values())


# ---------------------------------------------------------------- 3c step 8: triggers in the playbook's own words
def test_a_narrowed_trigger_is_a_v7_finding_and_the_regeneration_uses_the_playbooks_words(wren, monkeypatch, capsys):
    from test_generation_playbook import section
    from dnd_doc_builder.generation import consistency as V7
    narrowed = "Cast Steady Light only in the day's hardest fight."
    section(wren, "guide.combat", narrowed)
    section(wren, "guide.summary", "Heal with Kindle first.")
    trig = PLAYBOOK_BODY["concentration_plan"]["decision"]               # "Steady Light at the start of a hard fight."
    rep = {"findings": [{"topic": "triggers", "section_a": "guide.combat", "sentence_a": narrowed,
                         "section_b": "playbook", "sentence_b": trig, "playbook_field": "concentration_plan.decision",
                         "why": "The section narrows the playbook's trigger."}], "reviewer_notes": ""}
    bad = json.dumps({"blocks": [], "grounded_in": [], "reviewer_notes": ""})
    f = fake(monkeypatch, [json.dumps(rep), bad, bad])
    main(["claude", "guide", "wren-example", "--consistency", "--mode", "live"])
    out = capsys.readouterr().out
    assert "[triggers]" in out and "V7 triggered: guide.combat" in out
    regen = json.dumps(f.sent[1], ensure_ascii=False)                    # the section's regeneration request
    assert f"Playbook `concentration_plan.decision`: {trig}" in regen and narrowed in regen
    assert "with its trigger as it is (not narrower, not wider)" in regen
    assert "uses the playbook's own trigger words" in regen              # the style rule every section is sent
    assert "triggers" in V7.TASK.read_text(encoding="utf-8")
