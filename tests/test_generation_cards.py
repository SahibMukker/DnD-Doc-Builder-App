"""Phase 3b step 5: `claude card` (T1). Offline: a fake transport answers; nothing is written to the
library unless --write, and a card check-library rejects is never written."""
from __future__ import annotations

import json

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import load
from dnd_doc_builder.generation import cards as K
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import mapper as M
from dnd_doc_builder.generation import run as R
from dnd_doc_builder.rules.loader import load_rules
from test_generation_client import Fake

RID = "srd-5.2.1:class:sorcerer/font-of-magic"


def blk(kind, text=""):
    return {"kind": kind, "text": text, "title": "", "items": [], "header": [], "rows": []}


REPLY = json.dumps({"blocks": [blk("para", "Spend Sorcery Points to make spell slots, or turn a spell slot into "
                                           "Sorcery Points. You have {{col.sorcery_points}} points, regained on a "
                                           "Long Rest."),
                               blk("tip", "Keep a few points spare for a tight spot.")],
                    "grounded_in": [RID, "srd-5.2.1:rule:long-rest"], "reviewer_notes": ""})


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = Fake(text=REPLY)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
    monkeypatch.setattr(K, "LIBRARY", tmp_path / "library")
    monkeypatch.setattr(R, "FAILED", tmp_path / "failed")
    from dnd_doc_builder.generation.replay import Store            # record mode saves its replays here, not tests/
    monkeypatch.setattr(Store.__init__, "__defaults__", (tmp_path / "replays", tmp_path / "replays-private"))
    return f


def test_a_card_without_write_goes_to_the_cache_only(fake, tmp_path, capsys):
    assert main(["claude", "card", RID, "--mode", "live"]) == 0
    (f,) = list((tmp_path / "cards").glob("*.yaml"))
    card = load(f).data["features"][0]
    assert not (tmp_path / "library").exists()
    assert (card["name"], card["src"], card["uses"], card["verified"]) == (
        "Font of Magic", "Sorcerer 2", "{{col.sorcery_points}} per Long Rest", "generated")
    g = card["generated"]
    assert g["task"] == "card" and g["prompt_version"] == K.prompt_version() and RID in g["grounded_in"]
    assert set(g) == {"by", "task", "grounded_in", "inputs_sha256", "text_sha256", "prompt_version", "request_sha256"}
    assert len(g["request_sha256"]) == 64
    out = capsys.readouterr().out
    assert "effort low" in out and "of which thinking" in out and "cache read" in out


def test_write_puts_it_in_the_library_in_level_order(fake, tmp_path):
    assert main(["claude", "card", RID, "--mode", "record", "--write"]) == 0
    f = tmp_path / "library" / "features" / "sorcerer.yaml"
    data = load(f).data
    assert data["source"] == "Sorcerer" and [c["rules_id"] for c in data["features"]] == [RID]
    assert f.read_text(encoding="utf-8").startswith("# Library cards for SRD 5.2.1")
    fake.text = REPLY.replace("Keep a few points", "Keep some points")       # again: replaced, not added
    assert main(["claude", "card", RID, "--mode", "record", "--write"]) == 0
    data = load(f).data
    assert len(data["features"]) == 1 and data["features"][0]["tip"].startswith("Keep some points")


def test_write_into_the_committed_library_is_refused_in_live_mode_before_any_call(fake, tmp_path, capsys):
    """3c: a live run saves no replay, and every committed card replays from its stored request."""
    assert main(["claude", "card", RID, "--mode", "live", "--write"]) == 1
    out = capsys.readouterr()
    assert "needs --mode record" in out.out + out.err
    assert fake.sent == [] and not (tmp_path / "library").exists()
    assert main(["claude", "card", RID, "--mode", "record", "--write"]) == 0      # record: written, replay saved
    assert (tmp_path / "library" / "features" / "sorcerer.yaml").exists() and list((tmp_path / "replays").glob("*.json"))


def test_the_live_write_guard_leaves_the_private_library_and_the_cache_alone(tmp_path, monkeypatch):
    import pytest as _p
    from dnd_doc_builder.generation.client import GenerationError
    monkeypatch.setattr(K, "LIBRARY", tmp_path / "library")
    K.refuse_live_library_write("live", tmp_path / "private-library" / "features" / "x.yaml", True)
    K.refuse_live_library_write("live", tmp_path / "library" / "features" / "x.yaml", False)    # not --write
    K.refuse_live_library_write("record", tmp_path / "library" / "features" / "x.yaml", True)
    with _p.raises(GenerationError, match="needs --mode record"):
        K.refuse_live_library_write("live", tmp_path / "library" / "guide" / "x.yaml", True)


def test_a_card_check_library_rejects_is_never_written(fake, tmp_path, monkeypatch, capsys):
    real = M.card_fields
    monkeypatch.setattr(M, "card_fields", lambda rules, rid: {**real(rules, rid), "src": "Sorcerer 9"})
    assert main(["claude", "card", RID, "--mode", "record", "--write"]) == 1
    assert not (tmp_path / "library").exists() and not (tmp_path / "cards").exists()
    (failed,) = list((tmp_path / "failed").glob("*.json"))
    data = json.loads(failed.read_text(encoding="utf-8"))
    assert [a["outcome"] for a in data["attempts"]] == ["validation_failed", "validation_failed"]
    assert "check-library" in json.dumps(data) and "level: library 9" in json.dumps(data)
    assert len(fake.sent) == 2


def test_the_stamp_hashes_the_card_without_its_metadata():
    from dnd_doc_builder.characters.sections import text_hash
    rules = load_rules()
    card = {"name": "Font of Magic", "rules_id": RID, "text": "x"}
    s = K.stamp(card, rules, [RID], "claude-sonnet-5-5")
    assert s["generated"]["text_sha256"] == text_hash(card)
    assert K.stamp(s, rules, [RID], "claude-sonnet-5-5") == s                  # stamping again changes nothing


# ---------------------------------------------------------------- the committed library and its replays
COMMITTED = [("srd-5.2.1:class:ranger/favored-enemy", "ranger"), ("srd-5.2.1:class:sorcerer/font-of-magic", "sorcerer"),
             ("srd-5.2.1:class:sorcerer/metamagic/quickened-spell", "sorcerer")]


def _committed_texts():
    """(kind, text) for every card and library guide section in the committed library."""
    for f in sorted((K.LIBRARY / "features").glob("*.yaml")):
        for c in load(f).data["features"]:
            yield "card", c
    for f in sorted((K.LIBRARY / "guide").glob("*.yaml")):
        yield "library-guide", load(f).data
    for f in sorted(K.LIBRARY.glob("spells*.yaml")):          # 3c: spell cards
        for c in load(f).data["spells"]:
            yield "spell-card", c


def test_every_committed_text_is_its_stored_replay_through_the_mapper():
    """Replays are keyed on the request each text records (generated.request_sha256), not on a request
    rebuilt from today's prompts: a prompt change fails nothing here and regenerates nothing."""
    from dnd_doc_builder.characters.sections import text_hash
    from dnd_doc_builder.generation.client import text_of
    from dnd_doc_builder.generation.replay import COMMITTED as REPLAYS
    from dnd_doc_builder.generation.replay import Store
    from dnd_doc_builder.generation.schema import parse_output
    rules = load_rules()
    store = Store(REPLAYS, REPLAYS)                   # the committed store only
    n = 0
    for kind, t in _committed_texts():
        g = t["generated"]
        out, why = parse_output(text_of(store.load(g["request_sha256"])["response"]))
        assert out is not None, (t["rules_id"], why)
        mapped = M.to_card(out, rules, t["rules_id"]) if kind == "card" else \
            M.to_spell_card(out, rules, t["rules_id"]) if kind == "spell-card" else \
            M.to_library_section(out, rules, t["rules_id"])
        body = {k: v for k, v in t.items() if k not in ("generated", "verified")}
        assert mapped == body, t["rules_id"]
        assert text_hash(body) == g["text_sha256"] and g["task"] == kind
        n += 1
    assert n >= 28


def test_the_committed_library_passes_check_library():
    from dnd_doc_builder.rules.check import check_library
    lines = check_library(K.LIBRARY)
    feats = [c for f in (K.LIBRARY / "features").glob("*.yaml") for c in load(f).data["features"]]
    spells = [c for f in K.LIBRARY.glob("spells*.yaml") for c in load(f).data["spells"]]     # 3c: spell cards
    n = len(feats) + len(spells)
    assert n >= len(COMMITTED) and lines[-1].startswith(f"{n} card(s) checked against the rules data, 0 difference(s)")
    for c in feats + spells:
        assert c["verified"] == "generated" and c["generated"]["prompt_version"].startswith("style-")


def test_a_card_pack_holds_the_spells_its_text_names():
    from dnd_doc_builder.generation import pack as P
    pk = P.entry_pack(load_rules(), "srd-5.2.1:class:ranger/favored-enemy")
    assert "srd-5.2.1:spell:hunters-mark" in pk.rules_ids and "# Spell srd-5.2.1:spell:hunters-mark" in pk.layers[2].text


def test_a_note_goes_in_the_section_and_the_stamp_but_not_the_inputs(fake, tmp_path):
    assert main(["claude", "card", RID, "--mode", "live", "--note", "Label the minimum level."]) == 0
    sent = fake.sent[0]["messages"][0]["content"]
    assert "Reviewer's notes on earlier versions, oldest first. Every one still holds" in sent
    assert "1. Label the minimum level." in sent
    (f,) = list((tmp_path / "cards").glob("*.yaml"))
    g = load(f).data["features"][0]["generated"]
    assert [n["text"] for n in g["review_notes"]] == ["Label the minimum level."] and g["review_notes"][0]["date"]
    plain = K.stamp({"name": "Font of Magic", "rules_id": RID, "text": "x"}, load_rules(), [RID], "m")
    noted = K.stamp({"name": "Font of Magic", "rules_id": RID, "text": "x"}, load_rules(), [RID], "m",
                    [{"date": "2026-11-24", "text": "a note"}])
    assert plain["generated"]["inputs_sha256"] == noted["generated"]["inputs_sha256"]


def test_a_library_guide_section_loads_as_the_include_expects(monkeypatch, tmp_path):
    from dnd_doc_builder import blocks as B
    from dnd_doc_builder.generation import claims as V6
    reply = json.dumps({"blocks": [blk("para", "Sorcerers carry magic in the blood. " * 30),
                                   {"kind": "table", "text": "", "title": "", "items": [], "header": ["Level", "Feature"],
                                    "rows": [["1", "Spellcasting"]]},
                                   blk("h3", "Levels 1–2"), blk("para", "You gain cantrips and points. " * 5),
                                   blk("h3", "How it plays"),
                                   blk("para", "Lean on Font of Magic and Metamagic. " * 20)],
                        "grounded_in": ["srd-5.2.1:class:sorcerer"], "reviewer_notes": ""})
    claims = json.dumps({"claims": [{"location": f"[{i}]", "claim": "x", "verdict": "unsupported", "quote": ""}
                                    for i in range(30)], "reviewer_notes": ""})
    from test_generation_validators import Seq
    f = Seq([reply, claims])
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
    monkeypatch.setattr(R, "FAILED", tmp_path / "failed")
    assert main(["claude", "library-guide", "srd-5.2.1:class:sorcerer", "--mode", "live"]) == 0
    (out,) = list((tmp_path / "guide").glob("*.yaml"))
    sec = B.parse_doc(load(out).data, B.LibrarySection, str(out))
    assert sec.rules_id == "srd-5.2.1:class:sorcerer" and sec.verified == "generated"
    assert sec.generated["task"] == "library-guide" and sec.blocks[0]["section"]["title"] == "The Sorcerer class"


# ---------------------------------------------------------------- pack gaps: the entries a card's text names
@pytest.mark.parametrize("rid, named", [
    ("srd-5.2.1:class:ranger/fighting-style", ["srd-5.2.1:class:druid"]),                 # "two Druid cantrips"
    ("srd-5.2.1:species:human/versatile", ["srd-5.2.1:feat:skilled"]),
    ("srd-5.2.1:subclass:draconic-sorcery/draconic-spells", ["srd-5.2.1:spell:alter-self", "srd-5.2.1:spell:fly"]),
    ("srd-5.2.1:class:ranger/deft-explorer", [])])                 # "Character Creation" names no spell
def test_a_card_pack_holds_the_entries_its_text_names(rid, named):
    from dnd_doc_builder.generation import pack as P
    pk = P.entry_pack(load_rules(), rid)
    for x in named:
        assert x in pk.rules_ids and f"# Named in the entry: {x}" in pk.layers[2].text
    if not named:
        assert "# Named in the entry" not in pk.layers[2].text and "srd-5.2.1:spell:creation" not in pk.rules_ids


def test_v2_takes_the_packs_own_words_and_skips_damage_types_and_chapter_titles():
    from dnd_doc_builder.generation import pack as P
    from dnd_doc_builder.generation import validators as V
    rules = load_rules()
    for rid, text in [("srd-5.2.1:class:ranger/deft-explorer", "Gain Expertise in one skill, and two languages from "
                                                             "the tables in Character Creation."),
                      ("srd-5.2.1:class:sorcerer/metamagic/transmuted-spell", "Change Acid damage to Cold or Fire "
                                                                              "damage instead.")]:
        ctx = V.entry_context(rules, P.entry_pack(rules, rid))
        out = json.dumps({"blocks": [blk("para", text)], "grounded_in": [rid], "reviewer_notes": ""})
        assert not [m for m in V.validate(ctx, out) if m.validator == "V2" and m.level == "error"], rid



# ---------------------------------------------------------------- required parts; the app's own name
@pytest.mark.parametrize("blocks, missing", [
    ([blk("para", "x")], ["tip"]),
    ([blk("tip", "Keep a few.")], ["text"]),
    ([blk("para", "x"), blk("tip", "y")], [])])
def test_a_card_needs_text_and_tip(blocks, missing):
    from dnd_doc_builder.generation.schema import GenOutput
    from dnd_doc_builder.generation.validators import missing_parts
    out = GenOutput.model_validate({"blocks": blocks, "grounded_in": [], "reviewer_notes": ""})
    assert missing_parts(out, ["text", "tip"]) == missing


def test_a_library_section_needs_its_four_parts():
    from dnd_doc_builder.generation.schema import GenOutput
    from dnd_doc_builder.generation.validators import missing_parts
    parts = ["intro", "features-table", "levels", "how-it-plays"]
    table = {"kind": "table", "text": "", "title": "", "items": [], "header": ["Level", "Feature"], "rows": [["1", "x"]]}
    full = [blk("para", "x"), table, blk("h3", "Levels 1–2"), blk("para", "y"), blk("h3", "How it plays"), blk("para", "z")]
    out = lambda bs: GenOutput.model_validate({"blocks": bs, "grounded_in": [], "reviewer_notes": ""})
    assert missing_parts(out(full), parts) == []
    assert missing_parts(out(full[1:]), parts) == ["intro"]
    assert missing_parts(out(full[:4]), parts) == ["how-it-plays"]
    assert missing_parts(out([blk("para", "x"), blk("h3", "Notes")]), parts) == ["features-table", "levels", "how-it-plays"]


def test_the_section_layer_names_the_required_parts():
    from dnd_doc_builder.generation import pack as P
    pk = P.entry_pack(load_rules(), "srd-5.2.1:class:ranger", "library-guide")
    assert "Required parts: an opening paragraph; a table of features by level" in pk.section_text()
    assert "a 'How it plays' part" in pk.section_text()


@pytest.mark.parametrize("text, fails", [("Under the 2014 rules this app offers any feat.", True),
                                         ("The tool lists every option.", True), ("The generator assumes it.", True),
                                         ("Ask the DM whether non-Origin feats are allowed.", False),
                                         ("A tool proficiency helps here.", False)])
def test_v4_player_text_never_talks_about_the_app(text, fails):
    from dnd_doc_builder.generation import pack as P
    from dnd_doc_builder.generation import validators as V
    rules = load_rules()
    ctx = V.entry_context(rules, P.entry_pack(rules, RID))
    out = json.dumps({"blocks": [blk("para", text + " Spend Sorcery Points."), blk("tip", "Keep a few.")],
                      "grounded_in": [], "reviewer_notes": ""})
    msgs = [m for m in V.validate(ctx, out) if "about the app" in m.why]
    assert bool(msgs) == fails


def test_status_reports_prompt_drift_and_regenerates_nothing(tmp_path, capsys):
    from dnd_doc_builder.characters.sections import current_prompt_version, state_of, stamp
    from dnd_doc_builder.content_yaml import dump as d
    from test_generation_pack import make_wren
    from dnd_doc_builder.characters.resolve import resolve
    from dnd_doc_builder.characters.models import CharacterFile
    s = make_wren(tmp_path)
    rules = load_rules(private=s.private)
    data = load(s.folder / "character.yaml").data
    r = resolve(CharacterFile.model_validate(data), rules, check_fields=False)
    blocks = [{"para": "Keep the lantern lit."}]
    sec = stamp(blocks, "test", "guide.intro", [], data, r, rules)
    path = s.folder / "guide" / "slots" / "intro.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    for pv, drift in ((current_prompt_version(), False), ("style-1+000000000000", True)):
        sec["generated"]["prompt_version"] = pv
        path.write_bytes(d(sec).encode("utf-8"))
        st = state_of(path, data, r, rules)
        assert (st.state, st.prompt_drift) == ("generated-current", drift)
    assert main(["claude", "status"]) == 0
    assert "nothing is regenerated unless asked" in capsys.readouterr().out
