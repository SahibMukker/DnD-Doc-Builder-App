"""Phase 3b step 3: the D10 schema, the mapper (and its round trip through the real loader and a
build), the five validators with crafted passing and failing outputs (false positives included),
and the retry policy. All offline: Wren is invented, the cards are SRD or fixture entries, and the
transport is a fake."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import mapper as M
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import validators as V
from dnd_doc_builder.generation.run import GenerationFailed, generate
from dnd_doc_builder.generation.schema import SCHEMA, GenOutput, parse_output
from dnd_doc_builder.rules.loader import load_rules
from test_generation_client import Fake, client
from test_generation_pack import FIXTURES, make_wren

D10 = {"type": "object", "additionalProperties": False,
       "required": ["blocks", "grounded_in", "reviewer_notes"],
       "properties": {
           "blocks": {"type": "array", "items": {
               "type": "object", "additionalProperties": False,
               "required": ["kind", "text", "title", "items", "header", "rows"],
               "properties": {
                   "kind": {"type": "string", "enum": ["para", "h3", "subhead", "bullets", "numbered", "checklist",
                                                       "table", "callout", "tip"]},
                   "text": {"type": "string"},
                   "title": {"type": "string"},
                   "items": {"type": "array", "items": {"type": "string"}},
                   "header": {"type": "array", "items": {"type": "string"}},
                   "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}}}},
           "grounded_in": {"type": "array", "items": {"type": "string"}},
           "reviewer_notes": {"type": "string"}}}


def blk(kind, text="", title="", items=(), header=(), rows=()):
    return {"kind": kind, "text": text, "title": title, "items": list(items), "header": list(header),
            "rows": [list(r) for r in rows]}


def output(*blocks, grounded=(), notes=""):
    return json.dumps({"blocks": list(blocks), "grounded_in": list(grounded), "reviewer_notes": notes})


def go(text):
    return GenOutput.model_validate(json.loads(text))


FILL = ("Stay near the front line and keep your friends in reach of your lantern; step back when the fight "
        "turns against you, and never stand alone. ")


def long_para(n=14):
    return blk("para", FILL * n)


@pytest.fixture(scope="module")
def wren(tmp_path_factory):
    return make_wren(tmp_path_factory.mktemp("wren-v"))


@pytest.fixture(scope="module")
def combat_v5(wren):
    pk = P.character_pack(wren, "guide.combat")
    return V.character_context(wren, pk)


@pytest.fixture(scope="module")
def combat(combat_v5):
    """V1-V4 only: V5's draft builds are tested on their own (combat_v5); required parts too
    (test_generation_parts)."""
    c = _no_v5(combat_v5)
    c.spec = {k: v for k, v in c.spec.items() if k != "parts"}
    return c


@pytest.fixture(scope="module")
def srd():
    return load_rules()


def check(ctx, text, validator=None, level="error"):
    msgs = V.validate(ctx, text)
    if ctx.subject is None:
        msgs = [m for m in msgs if m.validator != "V5"]
    return [m for m in msgs if (validator is None or m.validator == validator) and m.level == level]




# ================================================================ the schema
def test_the_schema_is_the_d10_schema():
    assert SCHEMA == D10


def test_the_schema_has_no_optional_no_union_and_no_bounds():
    def walk(v):
        if isinstance(v, dict):
            if v.get("type") == "object":
                assert set(v["required"]) == set(v["properties"]) and v["additionalProperties"] is False
            assert not {"anyOf", "oneOf", "allOf", "minLength", "maxLength", "minimum", "maximum", "minItems",
                        "maxItems", "pattern", "default"} & set(v)
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(SCHEMA)


@pytest.mark.parametrize("text, why", [
    (None, "no text"), ("not json", "isn't JSON"),
    ('{"blocks": [], "grounded_in": []}', "doesn't match"),
    ('{"blocks": [], "grounded_in": [], "reviewer_notes": "", "extra": 1}', "doesn't match"),
    ('{"blocks": [{"kind": "poem", "text": "", "title": "", "items": [], "header": [], "rows": []}], '
     '"grounded_in": [], "reviewer_notes": ""}', "doesn't match")])
def test_a_reply_that_isnt_the_schema(text, why):
    out, msg = parse_output(text)
    assert out is None and why in msg


# ================================================================ the mapper
def test_the_mapper_maps_each_kind():
    out = go(output(blk("h3", "Turn order"), blk("para", "Go first."), blk("bullets", items=["a", "b"]),
                    blk("numbered", items=["one"]), blk("checklist", items=["lit"]),
                    blk("table", header=["When", "Do this"], rows=[["Turn 1", "Light the lantern"]]),
                    blk("callout", "Careful.", title="Remember"), blk("callout", "Plain.")))
    assert M.form_problems(out, "guide") == []
    assert M.to_blocks(out, "guide") == [
        {"h3": "Turn order"}, {"para": "Go first."}, {"bullets": ["a", "b"]}, {"numbered": ["one"]},
        {"checklist": ["lit"]},
        {"table": {"widths": [0.26, 0.74], "header": ["When", "Do this"], "rows": [["Turn 1", "Light the lantern"]]}},
        {"callout": {"text": "Careful.", "title": "Remember"}}, {"callout": "Plain."}]


def test_widths_follow_the_cells_and_sum_to_one():
    for header, rows in ((["A", "B", "C"], [["x" * 50, "y", "z" * 20]]), (["Only"], [["x"]]),
                         (["a", "b", "c", "d", "e"], [["1", "2", "3", "4", "5"]])):
        w = M.widths(header, rows)
        assert len(w) == len(header) and round(sum(w), 6) == 1
    assert M.widths(["A", "B"], [["x" * 60, "y"]])[0] > 0.8


def test_an_own_v2_section_gets_its_bar_from_the_slot_spec():
    spec = P.slot_specs()["v2.combat-modes"]
    out = go(output(blk("para", "Two ways to fight.")))
    assert M.to_section(out, spec) == [{"bar": "Combat Modes"}, {"para": "Two ways to fight."}]
    assert M.to_section(out, P.slot_specs()["guide.combat"]) == [{"para": "Two ways to fight."}]


@pytest.mark.parametrize("target, block, what", [
    ("guide", blk("tip", "x"), "kind 'tip'"),
    ("v2", blk("h3", "x"), "kind 'h3'"),
    ("v2", blk("callout", "x", title="T"), "callout fills title"),
    ("guide", blk("para", "x", items=["y"]), "para fills items"),
    ("guide", blk("bullets"), "bullets without items"),
    ("guide", blk("table", header=["a", "b"], rows=[["1"]]), "1 cells"),
    ("card", blk("tip", "only a tip"), "no para or bullets")])
def test_the_form_check(target, block, what):
    probs = M.form_problems(go(output(block)), target)
    assert any(what in p[1] for p in probs), probs


def test_a_card_takes_one_tip():
    out = go(output(blk("para", "x"), blk("tip", "a"), blk("tip", "b")))
    assert any("more than one tip" in p[1] for p in M.form_problems(out, "card"))


def test_card_fields_come_from_the_rules_data(srd):
    rules = srd
    out = go(output(blk("para", "Spend Sorcery Points."), blk("bullets", items=["Convert slots."]), blk("tip", "Save some.")))
    card = M.to_card(out, rules, "srd-5.2.1:class:sorcerer/font-of-magic")
    assert card == {"name": "Font of Magic", "rules_id": "srd-5.2.1:class:sorcerer/font-of-magic", "src": "Sorcerer 2",
                    "min_level": 2, "uses": "{{col.sorcery_points}} per Long Rest",
                    "text": ["Spend Sorcery Points.", "• Convert slots."], "tip": "Save some."}
    q = M.to_card(go(output(blk("para", "Cast fast."))), rules, "srd-5.2.1:class:sorcerer/metamagic/quickened-spell")
    assert (q["name"], q["src"], q["text"], "uses" in q) == ("Quickened Spell", "Sorcerer 2", "Cast fast.", False)
    h = M.to_card(go(output(blk("para", "x"))), rules, "srd-5.2.1:species:human/resourceful")
    assert h["src"] == "Human" and "min_level" not in h
    with pytest.raises(ValueError):
        M.to_card(out, rules, "srd-5.2.1:class:sorcerer")


# ================================================================ the round trip: output -> YAML -> loader -> render
@pytest.mark.slow
def test_round_trip_a_guide_slot_and_an_own_v2_section(tmp_path):
    from test_base_layouts import build, make_wren as make_base
    from dnd_doc_builder.check_math import pdf_text
    rules = load_rules(private=[FIXTURES / "rules"])
    folder = make_base(tmp_path, rules, 5)
    gs = go(output(blk("h3", "Every turn"), blk("para", "Keep the **lantern** lit; Kindle at {{sgn(pb)}}."),
                   blk("table", header=["When", "Do"], rows=[["Start", "Light up"]])))
    V.place(folder, P.slot_specs()["guide.combat"], "guide.combat",
            load_text(dump(M.to_section(gs, P.slot_specs()["guide.combat"]))))
    vs = go(output(blk("subhead", "Lantern up"), blk("table", header=["Mode", "AC"], rows=[["Shield", "{{ac}}"]])))
    V.place(folder, P.slot_specs()["v2.combat-modes"], "v2.combat-modes",
            load_text(dump(M.to_section(vs, P.slot_specs()["v2.combat-modes"]))))
    build(folder, tmp_path / "out", docs=["v2", "guide"])
    text = " ".join(pdf_text(p) for p in sorted((tmp_path / "out").glob("*.pdf")))
    assert "Keep the lantern lit; Kindle at +3." in text and "Every turn" in text
    assert "COMBAT MODES" in text.upper() and "Lantern up" in text             # bars print in capitals


def load_text(s):
    import yaml
    return yaml.safe_load(s)


@pytest.mark.slow
def test_round_trip_a_card_and_a_library_guide_section(tmp_path):
    from test_base_layouts import CAMPAIGNS, RULES, make_wren as make_base
    from dnd_doc_builder.check_math import pdf_text
    from dnd_doc_builder.render import build_documents
    from dnd_doc_builder.rules.check import check_library
    rules = load_rules(private=[RULES])
    lib = tmp_path / "library"
    shutil.copytree(FIXTURES / "library", lib)
    card = M.to_card(go(output(blk("para", "Your ward shines; allies in it see clearly."), blk("tip", "Light it early."))),
                     rules, "fixture:class:warden/ward-techniques/bright-ward")
    f = lib / "features" / "warden.yaml"
    data = load(f).data
    data["features"] = [card if c["name"] == "Bright Ward" else c for c in data["features"]]
    f.write_bytes(dump(data).encode("utf-8"))
    sec = M.to_library_section(go(output(blk("para", "Wardens keep the light."), blk("h3", "Features"),
                                         blk("bullets", items=["Kindle heals."]))), rules, "fixture:class:warden")
    (lib / "guide" / "warden.yaml").write_bytes(dump(sec).encode("utf-8"))
    folder = make_base(tmp_path, rules, 5)
    build_documents(folder, tmp_path / "out", library_dirs=[lib], campaign_dirs=[CAMPAIGNS], private_rules=[RULES],
                    log=lambda *a: None)
    text = " ".join(pdf_text(p) for p in sorted((tmp_path / "out").glob("*.pdf")))
    assert "allies in it see clearly" in text and "Wardens keep the light." in text and "The Warden class" in text
    report = check_library(lib, private=[RULES])
    assert any("Bright Ward" in line and "matches" in line for line in report)


# ================================================================ V1 grounding
def test_v1_an_id_that_doesnt_exist_and_one_not_in_the_pack(combat):
    t = output(long_para(), grounded=["fixture:class:warden/lantern-surge", "srd-5.2.1:spell:fireball",
                                      "fixture:class:warden/kindle"])
    msgs = check(combat, t, "V1")
    assert [m.location for m in msgs] == ["grounded_in[0]", "grounded_in[1]"]
    assert "isn't a rules entry" in msgs[0].what and "isn't in this pack" in msgs[1].what


def test_v1_an_invented_feature_fails_and_its_name_is_listed(combat):
    t = output(blk("para", "Use your **Lantern Surge** to push the dark back. " + FILL * 14),
               grounded=["fixture:class:warden/lantern-surge"])
    assert check(combat, t, "V1")
    assert any("Lantern Surge" in m.what for m in check(combat, t, "V2"))         # bold and Title-Case: fails


def test_v1_names_found_but_not_grounded_are_a_warning(combat):
    t = output(blk("para", "Use Kindle when a friend drops. " + FILL * 14), grounded=[])
    assert not check(combat, t, "V1")
    assert any("fixture:class:warden/kindle" in m.what for m in check(combat, t, "V1", "warning"))


# ================================================================ V2 names
def test_v2_a_feature_not_in_the_pack_fails(combat):
    t = output(blk("para", "Then cast Fireball at the crowd, or use Second Wind. " + FILL * 14))
    whats = " ".join(m.what for m in check(combat, t, "V2"))
    assert "'Fireball'" in whats and "'Second Wind'" in whats


@pytest.mark.parametrize("text", ["Shield your friends with your body.", "Light the lantern before you open a door.",
                                  "Command the room with a look.", "Keep the shield up; light the way."])
def test_v2_ordinary_words_are_no_failure(combat, text):
    assert not check(combat, output(blk("para", text + " " + FILL * 14)), "V2")


def test_v2_an_emphasised_name_at_a_sentence_start_still_fails(combat):
    t = output(blk("para", "**Command** is a spell worth learning. " + FILL * 14))
    assert any("'Command'" in m.what for m in check(combat, t, "V2"))
    # Wren carries a shield: the item Shield is in her pack, so the word passes anywhere
    assert not check(combat, output(blk("para", "Keep your Shield up. " + FILL * 14)), "V2")


def test_v2_rules_of_play_and_conditions_need_no_allow_list(combat):
    t = output(blk("para", "Take the Dash or Disengage action, then Help a friend; an enemy knocked Prone is easy to "
                           "hit, and Concentration ends if you fall Unconscious. " + FILL * 14))
    assert not check(combat, t, "V2")


def test_v2_names_from_the_pack_raise_no_warning(combat):
    t = output(blk("para", "Wren Example keeps the light; Wren never fights alone. " + FILL * 14))
    assert not [m for m in check(combat, t, "V2", "warning") if "Wren" in m.what]


# ================================================================ V3 numbers
@pytest.mark.parametrize("text", ["Strike with +3 to hit.", "You have 38 HP.", "Add your +3 to the roll.",
                                  "You have 2 uses left.", "Your spell save DC 15 holds.", "Stand behind AC 15.",
                                  "You have 4 first-level slots."])
def test_v3_a_derived_value_must_be_a_template(combat, text):
    assert check(combat, output(blk("para", text + " " + FILL * 14)), "V3"), text


@pytest.mark.parametrize("text", ["At level 3 you choose a path.", "Spark reaches 30 feet.", "Kindle heals {{pb}}d4.",
                                  "Strike with {{sgn(atk)}} to hit.", "Make a DC {{const(10)}} save to stay focused.",
                                  "Roll {{pb}}d4 and add {{sgn(mod.wis)}}."])
def test_v3_numbers_from_the_pack_pass(combat, text):
    assert not check(combat, output(blk("para", text + " " + FILL * 14)), "V3"), text


@pytest.mark.parametrize("text, what", [
    ("Roll 3d12 for the blast.", "3d12"), ("Hit for 1d4 + 2 damage.", "1d4 + 2"),
    ("The lantern burns for 47 minutes.", "'47'"), ("Write {{15}} on your sheet.", "{{15}}"),
    ("Make a DC {{const(99)}} save.", "{{const(99)}}")])
def test_v3_numbers_from_nowhere_fail(combat, text, what):
    msgs = check(combat, output(blk("para", text + " " + FILL * 14)), "V3")
    assert any(what in m.what for m in msgs), msgs


def test_v3_const_needs_the_number_in_the_rules_text_not_the_character_data(combat):
    rnums, allnums, _ = V.pack_numbers(combat)
    assert "10" in rnums                                           # the concentration save, in the rule entry
    assert "38" in allnums and "38" not in rnums                   # Wren's HP: character data only
    assert check(combat, output(blk("para", "{{const(38)}} " + FILL * 14)), "V3")


# ================================================================ V4 form
@pytest.mark.parametrize("text, what", [
    ("**unclosed bold", "bad Markdown-lite"), ("# A heading", "a # heading"), ("See [the rules](x).", "a link"),
    ("<b>bold</b>", "HTML"), ("Fish &amp; chips", "an HTML entity"), ("***wow***", "***"),
    ("Your {{nope}} grows.", "{{nope}}"), ("Use {{mod.luck}}.", "{{mod.luck}}")])
def test_v4_bad_form_fails(combat, text, what):
    msgs = check(combat, output(blk("para", text + " " + FILL * 14)), "V4")
    assert any(what in m.what for m in msgs), msgs


def test_v4_the_length_budget(combat):
    assert any("words" in m.what for m in check(combat, output(blk("para", "Too short.")), "V4"))
    assert any("words" in m.what for m in check(combat, output(long_para(40)), "V4"))
    assert not check(combat, output(long_para(14)), "V4")


def test_v4_a_cards_templates_are_checked_by_name(srd):
    rules = srd
    ctx = V.entry_context(rules, P.entry_pack(rules, "srd-5.2.1:class:sorcerer/font-of-magic"))
    good = output(blk("para", "You have {{col.sorcery_points}} Sorcery Points ({{sorcerer_level}} at most), save "
                              "DC {{dc}}."))
    assert not [m for m in check(ctx, good, "V4") if "{{" in m.what]
    bad = output(blk("para", "You have {{col.rage_points}} points and {{story.ideals}}."))
    whats = " ".join(m.what for m in check(ctx, bad, "V4"))
    assert "col.rage_points" in whats and "story.ideals" in whats


# ================================================================ V5 build
@pytest.mark.slow
def test_v5_a_build_with_a_wrong_number_fails_and_a_rule_constant_passes(combat_v5):
    combat = combat_v5
    turn = blk("numbered", items=["Kindle first, as a bonus action.", "Otherwise, Spark."])   # guide.combat's required part
    combos = blk("table", header=["Combo", "How it works", "When"],                              # 3c: the second one
                 rows=[["Kindle and Spark", "Kindle, then Spark at range", "A long fight (level 6: more uses)"]])
    turn = [turn, combos]
    bad = output(long_para(), *turn, blk("bullets", items=["With the shield up, your AC {{ac + 1}} holds."]))
    msgs = check(combat, bad, "V5")
    assert [m.what for m in msgs] == ["AC 16"]                 # a template, but the wrong number: the build shows it
    literal = output(long_para(), *turn, blk("bullets", items=["A hit makes you roll a DC 10 Constitution save."]))
    assert check(combat, literal, "V3")                        # since step 6 V3 stops a literal in a check_math context
    marked = output(long_para(), *turn, blk("bullets", items=["A hit makes you roll a DC {{const(10)}} Constitution save."]))
    assert not V.errors(V.validate(combat, marked))            # a rule constant passes V3 and V5


def test_v5_doesnt_run_for_a_card_and_warns_without_base_layouts(combat, srd):
    rules = srd
    ctx = V.entry_context(rules, P.entry_pack(rules, "srd-5.2.1:class:sorcerer/font-of-magic"))
    assert V.v5(ctx, go(output(blk("para", "x")))) == []
    other = V.Context(combat.pack, combat.rules, combat.spec, combat.ch,
                      P.Subject("x", FIXTURES / "characters" / "tess-example", True, [], [], []))
    assert [m.level for m in V.v5(other, go(output(blk("para", "x"))))] == ["warning"]


# ================================================================ the retry policy
class Seq(Fake):
    """A fake that answers with each text in turn."""
    def __init__(self, texts):
        super().__init__()
        self.texts = list(texts)

    def create(self, request):
        self.text = self.texts.pop(0)
        return super().create(request)


GOOD = None


def _good():
    return output(long_para(14), grounded=["fixture:class:warden/kindle"])


def test_one_retry_sends_the_messages_back(combat, tmp_path):
    from dnd_doc_builder.generation import ledger as L
    bad = output(blk("para", "Strike with +3 to hit. " + FILL * 14))
    fake = Seq([bad, _good()])
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    g = generate(c, combat.pack, combat, failed_dir=tmp_path / "failed")
    assert [a.outcome for a in g.attempts] == ["validation_failed", "ok"]
    assert [x["outcome"] for x in L.read(tmp_path / "ledger.jsonl")] == ["validation_failed", "ok"]
    retry = fake.sent[1]["messages"]
    assert [m["role"] for m in retry] == ["user", "assistant", "user"] and retry[1]["content"] == bad
    assert "V3 error at blocks[0].text: '+3'" in retry[2]["content"]
    assert fake.sent[1]["system"] == fake.sent[0]["system"]           # the cached prefix is unchanged
    assert fake.sent[0]["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert not (tmp_path / "failed").exists()


def test_a_second_failure_writes_the_replies_and_nothing_else(combat, tmp_path):
    bad = output(blk("para", "Then call on your Lantern Surge. " + FILL * 14))
    c = client(tmp_path / "ledger.jsonl", tmp_path, Seq([bad, bad]))
    with pytest.raises(GenerationFailed) as e:
        generate(c, combat.pack, combat, failed_dir=tmp_path / "failed")
    (f,) = list((tmp_path / "failed").glob("*.json"))
    assert f.name.endswith("-wren-example_guide.combat.json") and e.value.path == f
    data = json.loads(f.read_text(encoding="utf-8"))
    assert [a["outcome"] for a in data["attempts"]] == ["validation_failed", "validation_failed"]
    assert data["attempts"][0]["text"] == bad and data["attempts"][1]["messages"][0]["validator"] == "V2"


def test_a_refusal_isnt_retried(combat, tmp_path):
    fake = Fake(stop="refusal", text="")
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    with pytest.raises(GenerationFailed):
        generate(c, combat.pack, combat, failed_dir=tmp_path / "failed")
    assert len(fake.sent) == 1


def test_warnings_dont_fail_a_reply(combat, tmp_path):
    t = output(blk("para", "Light the way. Use Kindle often. " + FILL * 14), grounded=[])
    c = client(tmp_path / "ledger.jsonl", tmp_path, Seq([t]))
    g = generate(c, combat.pack, combat, failed_dir=tmp_path / "failed")
    assert g.result.outcome == "ok" and g.warnings and all(m.level == "warning" for m in g.warnings)


def _no_v5(ctx):
    """The same context without V5's builds (the retry tests are about the policy, not the build)."""
    return V.Context(ctx.pack, ctx.rules, ctx.spec, ctx.ch, None, layout=ctx.layout)


def test_a_pack_gap_stops_without_a_retry(combat, tmp_path):
    bad = output(blk("para", "Then cast Fireball at the crowd. " + FILL * 14))
    fake = Seq([bad, bad])
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    with pytest.raises(GenerationFailed) as e:
        generate(c, combat.pack, combat, failed_dir=tmp_path / "failed")
    assert len(fake.sent) == 1 and "pack gap" in str(e.value)
    assert [m.what for m in e.value.gaps] == ["'Fireball' names srd-5.2.1:spell:fireball"]


def test_the_retry_prompt_keeps_the_rest(combat, tmp_path):
    from dnd_doc_builder.generation.validators import feedback
    text = feedback(check(combat, output(blk("para", "Strike with +3 to hit. " + FILL * 14)), "V3"))
    assert "Fix only the flagged problems" in text and "same level of detail" in text


@pytest.mark.parametrize("text, fails", [("Cast *Spark* first.", True), ("Keep *calm* and carry the lantern.", False),
                                         ("Cast **Spark** first.", False)])
def test_v4_italics_around_a_rules_name_fail(combat, text, fails):
    msgs = [m for m in check(combat, output(blk("para", text + " " + FILL * 14)), "V4") if "italics" in m.why]
    assert bool(msgs) == fails


def test_v4_a_card_sentence_that_repeats_the_tip_is_a_warning_sent_back(srd):
    from dnd_doc_builder.generation.validators import feedback
    ctx = V.entry_context(srd, P.entry_pack(srd, "srd-5.2.1:class:sorcerer/metamagic/quickened-spell"))
    t = output(blk("para", "Spend Sorcery Points to cast an action spell as a Bonus Action. Quicken the level 1+ "
                           "spell first, then use your action on a cantrip."),
               blk("tip", "Quicken the level 1+ spell first, then use your action on a cantrip."))
    msgs = V.validate(ctx, t)
    (w,) = [m for m in msgs if m.code == "tip-repeat"]
    assert w.level == "warning" and "repeats the tip" in w.why
    assert "repeats the tip" in feedback(msgs + [V.Message("V3", "x", "y", "z")])


@pytest.mark.parametrize("text, fails", [("Your spell save DC is `DC {{dc}}`.", True), ("The pack recommends Skilled.", True),
                                         ("The pack's entry says nothing more.", True),
                                         ("Buy an Explorer's Pack before you leave.", False),
                                         ("Wolves hunt as a pack.", False)])
def test_v4_backticks_and_the_prompts_own_words(combat, text, fails):
    msgs = [m for m in check(combat, output(blk("para", text + " " + FILL * 14)), "V4")
            if "backtick" in m.what or "no pack" in m.why]
    assert bool(msgs) == fails, text


def test_v3_the_edition_years_are_fine(combat):
    assert not check(combat, output(blk("para", "Under the 2014 rules it differs; in this 2024 game ask the DM. "
                                                + FILL * 14)), "V3")


@pytest.mark.parametrize("text, fails", [
    ("Unarmored, your AC 10 + Dex + Cha.", True), ("Unarmored, your AC {{const(10)}} + Dex + Cha.", False),
    ("Beat a DC 13 save.", True),                                  # 13 is no value of Wren's: still a mention
    ("Roll with +6 to hit.", True), ("Roll with {{sgn(atk)}} to hit.", False),
    ("You have Hit Points 40 now.", True), ("You have {{hp}} Hit Points.", False)])
def test_v3_check_math_contexts_take_only_templates_or_const(combat, text, fails):
    msgs = [m for m in check(combat, output(blk("para", text + " " + FILL * 14)), "V3") if "check_math" in m.why]
    assert bool(msgs) == fails, text


def test_v3_a_cell_ending_in_a_label_before_a_number_fails(combat):
    t = output(blk("table", header=["Level", "Gain"], rows=[["3", "Charisma added to unarmoured AC"], ["3", "Spells"]]),
               blk("para", FILL * 14))
    assert any("one number for check_math" in m.why for m in check(combat, t, "V3"))
    ok = output(blk("table", header=["Level", "Gain"], rows=[["3", "Charisma added to your unarmoured AC too"],
                                                             ["3", "Spells"]]), blk("para", FILL * 14))
    assert not [m for m in check(combat, ok, "V3") if "one number" in m.why]


@pytest.mark.parametrize("text", ["Beat a DC of 15 to calm it.", "It has an AC of 13 here.", "Beat a DC 15 save."])
def test_v3_dc_of_and_ac_of_are_check_math_contexts(combat, text):
    assert any("check_math" in m.why for m in check(combat, output(blk("para", text + " " + FILL * 14)), "V3")), text


def test_v2_a_party_members_class_from_the_party_chunk_is_no_pack_gap():
    """3c: a member's class as the pack's party chunk gives it ("Sorcerer (...)") is no pack gap: the pack
    states it, so it isn't a rules claim (anywhere: the playbook relocates fields after V2). A class the party
    chunk doesn't name still is."""
    from dnd_doc_builder.generation import validators as V
    from dnd_doc_builder.generation.pack import Layer, Pack
    from dnd_doc_builder.rules.loader import load_rules
    party = "# The party (the other members this text may name)\n- name: Rook\n  class: Sorcerer (Wild Magic)\n"
    pk = Pack("x:playbook", "playbook", "playbook", [Layer("subject", "# Wren\nname: Wren\n" + party, True)])
    ctx = V.Context(pack=pk, rules=load_rules(private=[FIXTURES / "rules"]), spec={})
    msgs = V.v2(ctx, [("blocks[3].text", "Sorcerer", {"srd-5.2.1:class:sorcerer"}, False, False),
                      ("blocks[4].text", "Paladin", {"srd-5.2.1:class:paladin"}, False, False)], [])
    assert [(m.location, m.code) for m in msgs] == [("blocks[4].text", "pack-gap")]
    party_c = "# The party (the other members)\n- name: Rook\n  note: with his owl Quillfeather\n"
    pk2 = Pack("x:playbook", "playbook", "playbook", [Layer("subject", party_c, True)])
    ctx2 = V.Context(pack=pk2, rules=ctx.rules, spec={})
    assert not [m for m in V.v2(ctx2, [], [("blocks[1].text", "Rook and Quillfeather", True)])]
