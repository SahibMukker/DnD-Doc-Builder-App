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
    assert set(g) == {"by", "task", "grounded_in", "inputs_sha256", "text_sha256", "prompt_version"}
    out = capsys.readouterr().out
    assert "effort low" in out and "of which thinking" in out and "cache read" in out


def test_write_puts_it_in_the_library_in_level_order(fake, tmp_path):
    assert main(["claude", "card", RID, "--mode", "live", "--write"]) == 0
    f = tmp_path / "library" / "features" / "sorcerer.yaml"
    data = load(f).data
    assert data["source"] == "Sorcerer" and [c["rules_id"] for c in data["features"]] == [RID]
    assert f.read_text(encoding="utf-8").startswith("# Library cards for SRD 5.2.1")
    fake.text = REPLY.replace("Keep a few points", "Keep some points")       # again: replaced, not added
    assert main(["claude", "card", RID, "--mode", "live", "--write"]) == 0
    data = load(f).data
    assert len(data["features"]) == 1 and data["features"][0]["tip"].startswith("Keep some points")


def test_a_card_check_library_rejects_is_never_written(fake, tmp_path, monkeypatch, capsys):
    real = M.card_fields
    monkeypatch.setattr(M, "card_fields", lambda rules, rid: {**real(rules, rid), "src": "Sorcerer 9"})
    assert main(["claude", "card", RID, "--mode", "live", "--write"]) == 1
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


@pytest.mark.parametrize("rid, owner", COMMITTED)
def test_replay_writes_the_committed_card(rid, owner, tmp_path, monkeypatch):
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
    lib = load(K.LIBRARY / "features" / f"{owner}.yaml").data["features"]
    card = next(c for c in lib if c["rules_id"] == rid)
    note = card["generated"].get("review_note")                    # the same request: the same note
    assert main(["claude", "card", rid, "--mode", "replay"] + (["--note", note] if note else [])) == 0
    (f,) = list((tmp_path / "cards").glob("*.yaml"))
    assert load(f).data["features"][0] == card


def test_the_committed_library_passes_check_library():
    from dnd_doc_builder.rules.check import check_library
    lines = check_library(K.LIBRARY)
    n = sum(len(load(f).data["features"]) for f in (K.LIBRARY / "features").glob("*.yaml"))
    assert n >= len(COMMITTED) and lines[-1].startswith(f"{n} card(s) checked against the rules data, 0 difference(s)")
    for f in (K.LIBRARY / "features").glob("*.yaml"):
        for c in load(f).data["features"]:
            assert c["verified"] == "generated" and c["generated"]["prompt_version"].startswith("style-")


def test_a_card_pack_holds_the_spells_its_text_names():
    from dnd_doc_builder.generation import pack as P
    pk = P.entry_pack(load_rules(), "srd-5.2.1:class:ranger/favored-enemy")
    assert "srd-5.2.1:spell:hunters-mark" in pk.rules_ids and "# Spell srd-5.2.1:spell:hunters-mark" in pk.layers[2].text


def test_a_note_goes_in_the_section_and_the_stamp_but_not_the_inputs(fake, tmp_path):
    assert main(["claude", "card", RID, "--mode", "live", "--note", "Label the minimum level."]) == 0
    assert "Reviewer's note on the last version (follow it): Label the minimum level." in \
        fake.sent[0]["messages"][0]["content"]
    (f,) = list((tmp_path / "cards").glob("*.yaml"))
    g = load(f).data["features"][0]["generated"]
    assert g["review_note"] == "Label the minimum level."
    plain = K.stamp({"name": "Font of Magic", "rules_id": RID, "text": "x"}, load_rules(), [RID], "m")
    noted = K.stamp({"name": "Font of Magic", "rules_id": RID, "text": "x"}, load_rules(), [RID], "m", "a note")
    assert plain["generated"]["inputs_sha256"] == noted["generated"]["inputs_sha256"]


def test_a_library_guide_section_loads_as_the_include_expects(monkeypatch, tmp_path):
    from dnd_doc_builder import blocks as B
    reply = json.dumps({"blocks": [blk("para", "Sorcerers carry magic in the blood. " * 30), blk("h3", "How it plays"),
                                   blk("para", "Lean on Font of Magic and Metamagic. " * 20)],
                        "grounded_in": ["srd-5.2.1:class:sorcerer"], "reviewer_notes": ""})
    f = Fake(text=reply)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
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


@pytest.mark.slow
def test_replay_writes_every_committed_card_and_guide_section(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
    for f in sorted((K.LIBRARY / "features").glob("*.yaml")):
        for c in load(f).data["features"]:
            n = c["generated"].get("review_note")
            assert main(["claude", "card", c["rules_id"], "--mode", "replay"] + (["--note", n] if n else [])) == 0
            assert load(K.destination(c["rules_id"], True, None, False)).data["features"][0] == c
    for f in sorted((K.LIBRARY / "guide").glob("*.yaml")):
        d = load(f).data
        n = d["generated"].get("review_note")
        assert main(["claude", "library-guide", d["rules_id"], "--mode", "replay"] + (["--note", n] if n else [])) == 0
        assert load(K.guide_destination(d["rules_id"], True, False)).data == d
