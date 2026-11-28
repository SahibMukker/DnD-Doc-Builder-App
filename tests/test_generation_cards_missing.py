"""Phase 3c step 0: `claude cards --missing` (the 3b prompt's, never built in 3b), spell cards and feat
cards. The invented Rook (tests/fixtures/answers/ranger-level1.yaml: SRD entries only) misses four
cards; their replays are committed (SRD packs hold nothing private)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import cards as K
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import mapper as M
from dnd_doc_builder.generation import notes as N
from dnd_doc_builder.generation import run as R
from dnd_doc_builder.generation.schema import GenBlock, GenOutput
from dnd_doc_builder.rules.check import check_library
from dnd_doc_builder.rules.loader import load_rules
from test_generation_client import Fake

ROOT = Path(__file__).resolve().parent
ANSWERS = ROOT / "fixtures" / "answers" / "ranger-level1.yaml"
MISSING = ["srd-5.2.1:spell:hunters-mark", "srd-5.2.1:spell:cure-wounds", "srd-5.2.1:spell:goodberry",
           "srd-5.2.1:feat:alert", "srd-5.2.1:feat:savage-attacker"]     # Hunter's Mark: always prepared (3c step 3)


@pytest.fixture(scope="module")
def rules():
    return load_rules()


def out_of(*blocks):
    return GenOutput(blocks=[GenBlock(kind=k, text=t, title="", items=[], header=[], rows=[]) for k, t in blocks],
                     grounded_in=[], reviewer_notes="")


# ---------------------------------------------------------------- spell cards: the rules data's fields
def test_every_srd_spell_card_field_passes_check_library(rules):
    """The mechanical fields (D2) of a card for every SRD spell match check-library's view of the entry."""
    cards = [M.spell_card_fields(e) for e in rules.all("spell") if e.source == "srd-5.2.1"]
    assert len(cards) == 339
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "spells.yaml").write_bytes(dump({"spells": cards}).encode("utf-8"))
        lines = check_library(d)
    bad = [x for x in lines[:-1] if not x.rstrip().endswith("matches")]
    assert bad == []


def test_a_spell_card_maps_desc_and_higher(rules):
    out = out_of(("para", "A creature you touch regains **2d8 Hit Points**."), ("tip", "+2d8 per slot level above 1."))
    card = M.to_spell_card(out, rules, "srd-5.2.1:spell:cure-wounds")
    assert (card["name"], card["level"], card["school"], card["casting_time"], card["range"], card["duration"],
            card["components"]) == ("Cure Wounds", 1, "Abjuration", "Action", "Touch", "Instantaneous", "V, S")
    assert card["higher"] == "+2d8 per slot level above 1." and "concentration" not in card


@pytest.mark.parametrize("rid, blocks, want", [
    ("srd-5.2.1:spell:cure-wounds", [("para", "Heals **2d8** plus your modifier.")], ["no tip"]),
    ("srd-5.2.1:spell:goodberry", [("para", "Ten berries appear."), ("tip", "More berries.")], ["a tip"]),
    ("srd-5.2.1:spell:goodberry", [("para", "Ten berries appear; each restores **1 Hit Point**.")], []),
])
def test_the_spell_check_wants_a_tip_exactly_when_the_spell_scales(rules, rid, blocks, want):
    msgs = K.spell_card_check(rules, rid)(out_of(*blocks))
    assert [m.what for m in msgs] == want


def test_a_feat_card_is_a_whole_entry_filed_with_the_feats(rules):
    assert M.card_fields(rules, "srd-5.2.1:feat:alert") == {"name": "Alert", "rules_id": "srd-5.2.1:feat:alert",
                                                            "src": "Origin feat"}
    with pytest.raises(ValueError, match="not a whole spell"):
        M.card_fields(rules, "srd-5.2.1:spell:cure-wounds")
    assert K.destination("srd-5.2.1:feat:alert", True, rules, True) == K.LIBRARY / "features" / "feats.yaml"
    assert K.destination("srd-5.2.1:spell:goodberry", True, rules, True) == K.LIBRARY / "spells.yaml"
    assert K.destination("srd-5.2.1:spell:goodberry", False, rules, True) == K.private_library() / "spells.yaml"


def test_notes_are_read_back_from_a_spells_file(tmp_path):
    p = tmp_path / "spells.yaml"
    p.write_bytes(dump({"spells": [{"name": "Goodberry", "rules_id": "srd-5.2.1:spell:goodberry",
                                    "generated": {"review_notes": [{"date": "2026-11-25", "text": "shorter"}]}}]})
                  .encode("utf-8"))
    assert N.of_file(p, "srd-5.2.1:spell:goodberry") == [{"date": "2026-11-25", "text": "shorter"}]


# ---------------------------------------------------------------- --missing
def library_before_3c_cards(folder, monkeypatch) -> Path:
    """The committed library as it was before 3c step 6 wrote the real characters' cards (no spells.yaml,
    no feats.yaml): Rook's five cards are missing from it. Base layouts read it, and --write writes to it."""
    import shutil
    from dnd_doc_builder import common
    shutil.copytree(K.LIBRARY, folder, ignore=shutil.ignore_patterns("spells.yaml", "feats.yaml"))
    monkeypatch.setattr(common, "BUILTIN_LIBRARY", folder)
    monkeypatch.setattr(K, "LIBRARY", folder)
    return folder


def test_list_finds_the_draft_builds_missing_cards_without_a_call(capsys, monkeypatch, tmp_path):
    library_before_3c_cards(tmp_path / "library", monkeypatch)
    monkeypatch.setattr(C.Client, "transport", lambda self: pytest.fail("no call with --list"))
    assert main(["claude", "cards", "--missing", str(ANSWERS), "--list"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "5 card(s) missing"
    assert [x.strip() for x in out.splitlines()[1:6]] == MISSING


# The four cards' recorded replies (step 0, live; committed: SRD packs). The tests answer with them in
# order through a fake transport rather than by today's request key, so a prompt change (style v5 in
# step 1) fails nothing here: the one test that pins today's request is the contract test.
RECORDED = {"srd-5.2.1:spell:hunters-mark": "bdbbb9607e330c17585aba0b9a620cd6171189d3e2015caca4ed0f21315dd97e",
            "srd-5.2.1:spell:cure-wounds": "5f2fd519afaffaa0fb392508aa26e27e56ea5e0ea976cb9e698c851e33ce6a95",
            "srd-5.2.1:spell:goodberry": "65aae2b967a6f2d4d9380b99fa5af88e4437ca645bd6b653d4c28ee4a2b82112",
            "srd-5.2.1:feat:alert": "afb89775f0690d2226bcec9b1f0ae8c6153f27f14a901b63cabb97f660fe002f",
            "srd-5.2.1:feat:savage-attacker": "e6478c6e15a21717efb536da2bca7c6cd645c2cb9b6abfdc2fa56421282a9728"}


def recorded_texts():
    from dnd_doc_builder.generation.client import text_of
    from dnd_doc_builder.generation.replay import COMMITTED, Store
    store = Store(COMMITTED, COMMITTED)
    return [text_of(store.load(RECORDED[rid])["response"]) for rid in MISSING]


@pytest.fixture
def libs(monkeypatch, tmp_path):
    from test_generation_validators import Seq
    f = Seq(recorded_texts())
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
    library_before_3c_cards(tmp_path / "library", monkeypatch)
    monkeypatch.setattr(R, "FAILED", tmp_path / "failed")
    from dnd_doc_builder.generation.replay import Store            # record mode saves its replays here, not tests/
    monkeypatch.setattr(Store.__init__, "__defaults__", (tmp_path / "replays", tmp_path / "replays-private"))
    return tmp_path


def test_the_recorded_replies_are_the_four_cards():
    from dnd_doc_builder.generation.schema import parse_output
    for rid, text in zip(MISSING, recorded_texts()):
        out, why = parse_output(text)
        assert out is not None and rid in out.grounded_in, (rid, why)


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_the_recorded_cards_write_every_missing_card_and_each_passes_check_library(libs, capsys):
    assert main(["claude", "cards", "--missing", str(ANSWERS), "--mode", "record", "--write"]) == 0
    assert "5 of 5 card(s) written" in capsys.readouterr().out
    spells = load(libs / "library" / "spells.yaml").data
    feats = load(libs / "library" / "features" / "feats.yaml").data
    assert sorted(c["rules_id"] for c in spells["spells"]) == sorted(MISSING[:3])
    assert feats["source"] == "Feats" and [c["rules_id"] for c in feats["features"]] == MISSING[3:]
    assert all(c["generated"]["task"] == "spell-card" for c in spells["spells"])
    assert all(c["generated"]["task"] == "card" for c in feats["features"])
    lines = check_library(libs / "library")
    assert [x for x in lines[:-1] if not x.rstrip().endswith(("matches", "matches (rules_id)", "nothing to compare"))] \
        == [], lines


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_without_write_the_cards_go_to_the_cache_only(libs):
    assert main(["claude", "cards", "--missing", str(ANSWERS), "--mode", "live"]) == 0
    assert len(list((libs / "cards").glob("*.yaml"))) == 5
    assert not (libs / "library" / "spells.yaml").exists() and not (libs / "library" / "features" / "feats.yaml").exists()


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_a_card_that_fails_is_reported_and_the_rest_are_written(libs, monkeypatch, capsys):
    bad = json.dumps({"blocks": [], "grounded_in": [], "reviewer_notes": ""})
    real = C.Client.transport
    monkeypatch.setattr(C.Client, "transport", lambda self: Fake(text=bad) if self.mode == "live" else real(self))
    assert main(["claude", "cards", "--missing", str(ANSWERS), "--mode", "live", "--cap", "0.5"]) == 1
    out = capsys.readouterr().out
    assert "0 of 5 card(s) written; failed: " + ", ".join(MISSING) in out


def test_a_boon_card_is_a_whole_entry_and_its_check_reads_the_campaign_layer(tmp_path):
    """3c: a campaign boon gets a card like a feat; check-library sees the campaign layer it lives in."""
    from dnd_doc_builder.rules.loader import load_rules
    fix = Path(__file__).resolve().parent / "fixtures"
    camp = tmp_path / "camp"
    (camp / "rules").mkdir(parents=True)
    (camp / "rules" / "favour.yaml").write_bytes((fix / "rules" / "boons" / "ferry-guild-favour.yaml").read_bytes())
    rules = load_rules(campaign=camp)
    rid = "fixture:boon:ferry-guild-favour"
    card = {**M.card_fields(rules, rid), "text": "The Ferry Guild owes you one crossing."}
    assert card["src"] == "Campaign boon" and K.campaign_of(rules) == camp
    assert K.check_library_card(card, rid, campaign=K.campaign_of(rules)) == []
    assert K.check_library_card(card, rid) != []                 # without the campaign layer it isn't found
