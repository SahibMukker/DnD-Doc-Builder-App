"""Step 13: a dry run for a character without base layouts (as Elias is). The invented Tess stands in: she
has bespoke sections, no named slots. `claude guide --swap SLOT=FILE --out DIR` writes into DIR only, V5
builds a scratch copy with the approved file swapped out, V7 reads DIR, and her folder doesn't change."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import run as R
from dnd_doc_builder.generation.validators import swap_into
from test_generation_guide import PLAYBOOK_BODY
from test_generation_validators import Seq, blk, output

TESS = P.FIXTURES / "characters" / "tess-example"
SWAP = "guide.combat=guide/03-playing.yaml"
STEPS = ["**Is an ally down?** Bonus action: Kindle, then your action on Spark.",
         "**Otherwise:** cast Spark at the nearest enemy you can see."]
FILL = ("Stand behind the ally at the front and keep the lantern lit, so the light reaches whoever needs it "
        "and nobody has to stumble in the dark. ")
COMBAT = output(blk("h3", "Your job in a fight"), blk("para", FILL * 18), blk("numbered", items=STEPS),
                blk("table", header=["Combo", "How it works", "When"],
                    rows=[["Kindle, then Spark", "Kindle first, then Spark at range", "Every fight (level 5: more uses)"]]),
                grounded=["fixture:class:warden/kindle"])
CLAIMS = json.dumps({"claims": [{"location": "[1]", "claim": f"c{i}", "verdict": "supported", "quote": "Warden"}
                                for i in range(20)], "reviewer_notes": ""})


def checksum(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


@pytest.fixture
def tess_playbook(tmp_path, monkeypatch):
    """A current playbook for Tess outside her folder (a dry run's, as Elias's is), and the failed-reply
    folder out of the repo."""
    from dnd_doc_builder.characters import playbook as PBF
    subj = P.locate("tess-example")
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    p = tmp_path / "dry" / "playbook.yaml"
    p.parent.mkdir(parents=True)
    data = PBF.stamp(PLAYBOOK_BODY, "test", [], d, r, rules)
    data["generated"]["status"] = "approved"                 # 3c: the guide writes only from an approved one
    p.write_bytes(dump(data).encode("utf-8"))
    monkeypatch.setattr(R, "FAILED", tmp_path / "failed")
    return p


def fake(monkeypatch, texts):
    f = Seq(texts)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    return f


def test_swap_into_keeps_the_section_bar_and_drops_a_generated_bar(tmp_path):
    (tmp_path / "v2").mkdir()
    (tmp_path / "v2" / "06.yaml").write_bytes(dump([{"space": 8}, {"bar": {"title": "Concentration", "sub": "x"}},
                                                    {"para": "the approved text"}]).encode("utf-8"))
    swap_into(tmp_path, "v2/06.yaml", [{"bar": "Concentration"}, {"para": "generated"}])
    assert load(tmp_path / "v2" / "06.yaml").data == [{"space": 8}, {"bar": {"title": "Concentration", "sub": "x"}},
                                                      {"para": "generated"}]


def test_a_non_base_character_takes_only_a_dry_run_with_swap(tess_playbook, monkeypatch, capsys):
    f = fake(monkeypatch, [])
    base = ["claude", "guide", "tess-example", "--mode", "live", "--section", "guide.combat", "--playbook",
            str(tess_playbook)]
    assert main(base + ["--write", "--swap", SWAP]) == 1
    assert "--write needs named slots" in capsys.readouterr().err
    assert main(base) == 1
    assert "--swap guide.combat=<doc>/<file>.yaml" in capsys.readouterr().err and f.sent == []


def test_the_pack_leaves_the_swapped_file_out_of_the_other_sections():
    subj = P.locate("tess-example")
    assert "Playing Tess" in P.character_pack(subj, "guide.combat").layer("section")
    subj.swaps = {"guide.combat": "guide/03-playing.yaml"}
    assert "Playing Tess" not in P.character_pack(subj, "guide.combat").layer("section")


@pytest.mark.slow        # V5 builds the scratch copy twice
def test_a_dry_run_writes_only_the_out_folder_and_v5_builds_a_swapped_copy(tess_playbook, tmp_path, monkeypatch,
                                                                         capsys):
    before = checksum(TESS)
    out = tmp_path / "dry"
    f = fake(monkeypatch, [COMBAT, CLAIMS])
    assert main(["claude", "guide", "tess-example", "--mode", "live", "--section", "guide.combat", "--swap", SWAP,
                 "--playbook", str(tess_playbook), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "stands for guide/03-playing.yaml" in text and "V5" not in text.split("attempt 1:")[1].split("\n")[1]
    data = load(out / "guide" / "slots" / "combat.yaml").data
    assert data["generated"]["task"] == "guide.combat" and data["blocks"][2] == {"numbered": STEPS}
    assert checksum(TESS) == before                                   # her folder: untouched
    assert len(f.sent) == 2                                           # the section and V6; V5 is offline


def test_v7_reads_the_dry_run_folder(tess_playbook, tmp_path, monkeypatch, capsys):
    out = tmp_path / "dry"
    for slot, text in (("guide.combat", "Stand behind the ally."), ("v2.concentration", "Keep Steady Light up.")):
        doc, name = slot.split(".", 1)
        p = out / doc / ("slots/" if slot.startswith("guide") else "") / f"{name}.yaml"
        p.parent.mkdir(parents=True, exist_ok=True)
        gen = {"by": "test", "task": slot, "grounded_in": [], "inputs_sha256": "0" * 64, "text_sha256": "0" * 64}
        p.write_bytes(dump({"generated": gen, "blocks": [{"para": text}]}).encode("utf-8"))
    f = fake(monkeypatch, [json.dumps({"findings": [], "reviewer_notes": ""})])
    assert main(["claude", "guide", "tess-example", "--consistency", "--mode", "live", "--playbook",
                 str(tess_playbook), "--out", str(out)]) == 0
    sent = f.sent[0]["messages"][0]["content"]
    assert "## guide.combat" in sent and "## v2.concentration" in sent and "# The playbook (field: decision)" in sent
    assert f"({out})" in capsys.readouterr().out
