"""Step 12d: reviewer's notes build up (generation/notes.py), and V7 regenerates a section that contradicts
the playbook once, with a note quoting the field. Offline: a fake transport answers."""
from __future__ import annotations

import json

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import notes as N
from test_generation_guide import GEN, PLAYBOOK_BODY, wren   # noqa: F401  (the fixture)
from test_generation_validators import Seq

CLAIMS = json.dumps({"claims": [{"location": "[1]", "claim": f"c{i}", "verdict": "supported", "quote": "Warden"}
                                for i in range(8)], "reviewer_notes": ""})


def fake(monkeypatch, texts):
    f = Seq(texts)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    return f


def test_update_adds_drops_and_clears():
    prev = [{"date": "2026-11-20", "text": "one"}, {"date": "2026-11-21", "text": "two"}]
    assert [n["text"] for n in N.update(prev, add=["three"])] == ["one", "two", "three"]
    assert [n["text"] for n in N.update(prev, drop=[1])] == ["two"]
    assert [n["text"] for n in N.update(prev, add=["new"], clear=True)] == ["new"]
    with pytest.raises(ValueError):
        N.update(prev, drop=[3])
    assert N.existing({"review_note": "old"}) == [{"date": "", "text": "old"}]          # before step 12d


@pytest.mark.slow        # V5's draft builds
def test_a_second_note_keeps_the_first_and_both_reach_the_request(wren, monkeypatch, capsys):
    f = fake(monkeypatch, [GEN, CLAIMS, GEN, CLAIMS])
    base = ["claude", "guide", "wren-example", "--mode", "live", "--section", "guide.intro", "--write"]
    assert main(base + ["--note", "First ruling."]) == 0
    assert main(base + ["--note", "Second ruling."]) == 0
    sent = f.sent[2]["messages"][0]["content"]
    assert "1. First ruling.\n2. Second ruling." in sent                               # oldest first, both sent
    g = load(wren / "guide" / "slots" / "intro.yaml").data["generated"]
    assert [n["text"] for n in g["review_notes"]] == ["First ruling.", "Second ruling."]
    assert main(["content", "status", str(wren), "--notes", "--private", "tests/fixtures/rules",
                 "--campaigns", "tests/fixtures/campaigns"]) == 0
    out = capsys.readouterr().out
    assert "note 1 [" in out and "]: First ruling." in out and "note 2 [" in out


def test_v7_regenerates_a_section_that_contradicts_the_playbook(wren, monkeypatch, capsys):
    """A section sentence against a playbook field: that section is regenerated once, with a note quoting
    the field. A contradiction between two sections triggers nothing."""
    front = "Stand at the front, in reach of every enemy."
    for slot, text in (("guide.combat", front), ("guide.summary", "Heal with Kindle first.")):
        doc, name = slot.split(".", 1)
        p = wren / doc / "slots" / f"{name}.yaml"
        p.parent.mkdir(parents=True, exist_ok=True)
        gen = {"by": "test", "task": slot, "grounded_in": [], "inputs_sha256": "0" * 64, "text_sha256": "0" * 64}
        p.write_bytes(dump({"generated": gen, "blocks": [{"para": text}]}).encode("utf-8"))
    pos = PLAYBOOK_BODY["position"]["decision"]
    rep = {"findings": [
        {"topic": "positioning", "section_a": "guide.combat", "sentence_a": front, "section_b": "playbook",
         "sentence_b": pos, "playbook_field": "position.decision", "why": "The front isn't the second rank."},
        {"topic": "healing", "section_a": "guide.summary", "sentence_a": "Heal with Kindle first.",
         "section_b": "guide.combat", "sentence_b": front, "playbook_field": "", "why": "Two sections."}],
        "reviewer_notes": ""}
    bad = json.dumps({"blocks": [], "grounded_in": [], "reviewer_notes": ""})          # the regeneration (fails V4)
    f = fake(monkeypatch, [json.dumps(rep), bad, bad])
    assert main(["claude", "guide", "wren-example", "--consistency", "--mode", "live"]) == 1  # the regeneration failed
    out = capsys.readouterr().out
    assert "== V7 triggered: guide.combat contradicts the playbook" in out and "guide.summary" not in \
        out.split("== V7 triggered:")[1].split("\n")[0]
    regen = f.sent[1]["messages"][0]["content"]
    assert f"Playbook `position.decision`: {pos}" in regen and f'"{front}"' in regen
    assert len(f.sent) == 3                                 # V7, then guide.combat twice (a retry); summary never


def test_every_playbook_finding_of_a_section_goes_into_its_one_regeneration():
    """Step 13: V7 found three contradictions in Elias's guide.combat; the regeneration must carry all of them."""
    from dnd_doc_builder.generation import consistency as V7
    from dnd_doc_builder.generation.pack import slot_specs
    mk = lambda field, sa: V7.Checked(V7.Finding(topic="x", section_a="guide.combat", sentence_a=sa, section_b="playbook",
                                                 sentence_b="-", playbook_field=field, why="-"), True)
    other = V7.Checked(V7.Finding(topic="x", section_a="guide.tips", sentence_a="a", section_b="guide.combat",
                                  sentence_b="b", playbook_field="", why="-"), True)
    got = V7.triggers([mk("position.decision", "Stand at the front."), mk("off_turn.decision", "Save it."), other],
                      PLAYBOOK_BODY, slot_specs())
    assert [s for s, _ in got] == ["guide.combat"]
    assert "`position.decision`" in got[0][1] and "`off_turn.decision`" in got[0][1]
