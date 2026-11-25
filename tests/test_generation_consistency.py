"""V7, the consistency check (generation/consistency.py), on a crafted two-section contradiction.
Offline: a fake transport answers; findings are reported and never fail."""
from __future__ import annotations

import json

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import consistency as V7
from dnd_doc_builder.generation import ledger as L
from test_generation_guide import wren          # noqa: F401  (the fixture)
from test_generation_validators import Seq

A = "Stand at the front, within 5 feet of the enemy."
B = "Stay in the second rank, behind your allies."


def section(folder, slot, text):
    doc, name = slot.split(".", 1)
    p = folder / doc / "slots" / f"{name}.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    gen = {"by": "test", "task": slot, "grounded_in": [], "inputs_sha256": "0" * 64, "text_sha256": "0" * 64}
    p.write_bytes(dump({"generated": gen, "blocks": [{"para": text}]}).encode("utf-8"))


def report(*findings):
    return json.dumps({"findings": [dict(topic=t, section_a=a, sentence_a=sa, section_b=b, sentence_b=sb, playbook_field="", why=w)
                                    for t, a, sa, b, sb, w in findings], "reviewer_notes": ""})


def test_a_two_section_contradiction_is_reported_with_both_sentences(wren, monkeypatch, capsys, tmp_path):
    section(wren, "guide.combat", A)
    section(wren, "guide.summary", B)
    f = Seq([report(("positioning", "guide.combat", A, "guide.summary", B, "Front and second rank can't both hold."),
                    ("healing", "guide.combat", "Never said this.", "guide.summary", B, "A made-up quote."))])
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("DND_GEN_LEDGER", str(ledger))
    assert main(["claude", "guide", "wren-example", "--consistency", "--mode", "live"]) == 0
    out = capsys.readouterr().out
    assert f'guide.combat: "{A}"' in out and f'guide.summary: "{B}"' in out
    assert "isn't in its section" in out.split("2.")[1]          # the second quote is checked and isn't there
    sent = f.sent[0]["messages"][0]["content"]
    assert "## guide.combat" in sent and "## guide.summary" in sent and A in sent and B in sent
    assert f.sent[0]["output_config"]["format"]["schema"] == V7.SCHEMA
    assert [x["task"] for x in L.read(ledger)] == ["consistency"]


def test_findings_never_fail_and_one_section_isnt_checked(wren, monkeypatch, capsys):
    section(wren, "guide.combat", A)
    f = Seq([])
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    assert main(["claude", "guide", "wren-example", "--consistency", "--mode", "live"]) == 0
    assert "fewer than two generated sections" in capsys.readouterr().out and f.sent == []
