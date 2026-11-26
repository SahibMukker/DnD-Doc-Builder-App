"""Phase 3b step 6: `claude guide` (T2) on the invented Wren. D7 (hand-written never touched, a locked
section only with --force and a yes), the committed sections against their stored replays, and the
committed Wren building (not a draft) with no check_math mention. Offline: a fake transport."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import mapper as M
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import run as R
from test_generation_validators import Seq, blk, output

FIX = Path(__file__).resolve().parent / "fixtures"
WREN = FIX / "characters" / "wren-example"
PARA = ("Wren Example is a Fenling Warden of the Lantern Path who keeps the light burning for the party. "
        "Raised on a river ferry, she guards others with her lantern and heals them with Kindle. ") * 4
GEN = output(blk("para", PARA), grounded=["fixture:class:warden"])
CLAIMS = json.dumps({"claims": [{"location": "[1]", "claim": f"c{i}", "verdict": "supported", "quote": "Warden"}
                                for i in range(8)], "reviewer_notes": ""})


REASON = "it keeps the lantern near the ally who needs it and costs nothing you need later in the fight."
PLAYBOOK_BODY = {
    "role": {"decision": "You keep the party standing and the lantern lit.", "reason": REASON},
    "position": {"decision": "Stand in the second rank, within 5 feet of the ally at the front.", "reason": REASON},
    "healing_order": [{"step": "Kindle first, as a bonus action.", "reason": REASON},
                      {"step": "Then Mend with a level 1 spell slot.", "reason": REASON}],
    "slot_plan": [{"slot_level": 1, "use": "Mend and Steady Light.", "reason": REASON},
                  {"slot_level": 2, "use": "Lantern Ward, and Mend when the hit was big.", "reason": REASON}],
    "concentration_plan": {"decision": "Steady Light at the start of a hard fight.", "reason": REASON},
    "combat_mode": {"default": "Shield on one arm, lantern in the other hand, Spark at range.",
                    "switch_when": "Stow the shield only when you need a free hand.", "reason": REASON},
    "off_turn": {"decision": "Keep your reaction for Keeper's Watch.", "reason": REASON},
    "next_choices": [{"level": 8, "choice": "fixture:class:warden/ability-score-improvement/feat@8",
                      "picks": ["srd-5.2.1:feat:ability-score-improvement"], "reason": REASON},
                     {"level": 12, "choice": "fixture:class:warden/ability-score-improvement/feat@12",
                      "picks": ["srd-5.2.1:feat:ability-score-improvement"], "reason": REASON}],
    # 3c
    "hold_back": [{"step": "Leave an ally who is only scratched to a Short Rest.", "reason": REASON}],
    "party_play": [],
    "skipped": [{"rules_id": "fixture:spell:glimmer", "reason": "a light for between fights, no use in a fight"}],
    "next_level_plan": [{"gain": "fixture:subclass:lantern-path/deep-lantern",
                         "decision": "Use Deep Lantern when the lantern is already lit.", "reason": REASON}],
}


def put_playbook(subj, body=None, status="approved"):
    """A current (stamped) playbook in the subject's folder, so `claude guide` runs (D16); approved
    unless `status` says otherwise (3c)."""
    from dnd_doc_builder.characters import playbook as PBF
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    data = PBF.stamp(body or PLAYBOOK_BODY, "test", [], d, r, rules)
    data["generated"]["status"] = status
    PBF.path_of(subj.folder).write_bytes(dump(data).encode("utf-8"))
    return PBF.path_of(subj.folder)


@pytest.fixture
def wren(tmp_path, monkeypatch):
    """A copy of the committed Wren (without her generated files; with a crafted current playbook),
    located as the fixture."""
    folder = tmp_path / "wren-example"
    shutil.copytree(WREN, folder, ignore=shutil.ignore_patterns("slots", "combat-modes.yaml", "your-turn.yaml",
                                                                "concentration.yaml", "playbook.yaml"))
    d = load(folder / "v2" / "_doc.yaml").data
    d.pop("add", None)
    (folder / "v2" / "_doc.yaml").write_bytes(dump(d).encode("utf-8"))
    subj = P.Subject("wren-example", folder, True, [FIX / "library"], [FIX / "campaigns"], [FIX / "rules"])
    monkeypatch.setattr(P, "locate", lambda s, c=(): subj)
    monkeypatch.setattr(R, "FAILED", tmp_path / "failed")
    put_playbook(subj)
    return folder


def fake(monkeypatch, texts):
    f = Seq(texts)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    return f


def run(*args):
    return main(["claude", "guide", "wren-example", "--mode", "live", *args])


@pytest.mark.slow        # V5's draft builds
def test_a_new_section_is_written_with_its_stamp(wren, monkeypatch):
    fake(monkeypatch, [GEN, CLAIMS])
    assert run("--section", "guide.intro", "--write") == 0
    data = load(wren / "guide" / "slots" / "intro.yaml").data
    g = data["generated"]
    assert g["task"] == "guide.intro" and len(g["request_sha256"]) == 64 and g["prompt_version"].startswith("style-")
    assert data["blocks"] == [{"para": PARA}]


@pytest.mark.slow        # V5's draft builds
def test_an_own_v2_section_is_added_to_doc_yaml(wren, monkeypatch):
    table = output(blk("table", header=["Mode", "AC", "When"], rows=[["Lantern and shield", "{{ac}}", "Front"],
                                                                     ["Spark at range", "{{ac_modes.no_shield}}", "Back"]]),
                   blk("para", "Pick by distance: shield up when foes close in, Spark when they stay back. " * 4))
    fake(monkeypatch, [table, CLAIMS])
    assert run("--section", "v2.combat-modes", "--write") == 0
    assert load(wren / "v2" / "combat-modes.yaml").data["blocks"][0] == {"bar": "Combat Modes"}
    assert {"file": "combat-modes.yaml", "after": "attacks"} in load(wren / "v2" / "_doc.yaml").data["add"]


def test_a_hand_written_section_is_never_touched(wren, monkeypatch, capsys):
    f = fake(monkeypatch, [])
    p = wren / "guide" / "slots" / "intro.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("- para: My own words.\n", encoding="utf-8")
    assert run("--section", "guide.intro", "--write", "--force") == 0
    assert "hand-written: never replaced" in capsys.readouterr().out
    assert p.read_text(encoding="utf-8") == "- para: My own words.\n" and f.sent == []


@pytest.mark.slow        # V5's draft builds
def test_a_locked_section_needs_force_and_a_yes(wren, monkeypatch, capsys):
    fake(monkeypatch, [GEN, CLAIMS])
    assert run("--section", "guide.intro", "--write") == 0
    p = wren / "guide" / "slots" / "intro.yaml"
    data = load(p).data
    data["blocks"] = [{"para": "Edited by hand."}]                     # the text no longer matches its stamp
    p.write_bytes(dump(data).encode("utf-8"))
    f = fake(monkeypatch, [GEN, CLAIMS])
    assert run("--section", "guide.intro", "--write") == 0 and "locked" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda q: "n")
    assert run("--section", "guide.intro", "--write", "--force") == 0 and "kept" in capsys.readouterr().out
    assert f.sent == [] and load(p).data["blocks"] == [{"para": "Edited by hand."}]
    monkeypatch.setattr("builtins.input", lambda q: "y")
    assert run("--section", "guide.intro", "--write", "--force") == 0
    assert load(p).data["blocks"] == [{"para": PARA}] and len(f.sent) == 2


# ---------------------------------------------------------------- the committed Wren
def _sections():
    for p in sorted(WREN.glob("*/slots/*.yaml")) + sorted(WREN.glob("v2/*.yaml")):
        data = load(p).data
        if isinstance(data, dict) and data.get("generated"):
            yield p, data


def test_wrens_sections_are_their_stored_replays_through_the_mapper():
    from dnd_doc_builder.characters.sections import text_hash
    from dnd_doc_builder.generation.client import text_of
    from dnd_doc_builder.generation.replay import COMMITTED, Store
    from dnd_doc_builder.generation.schema import parse_output
    specs = P.slot_specs()
    store = Store(COMMITTED, COMMITTED)
    n = 0
    for p, data in _sections():
        g = data["generated"]
        out, why = parse_output(text_of(store.load(g["request_sha256"])["response"]))
        assert out is not None, (p, why)
        assert M.to_section(out, specs[g["task"]]) == data["blocks"], p
        assert text_hash(data["blocks"]) == g["text_sha256"]
        n += 1
    assert n == 12


def test_wrens_content_status(capsys):
    """Step 12: her playbook and all 12 sections are current (the sections written from the playbook, D16)."""
    assert main(["content", "status", str(WREN), "--private", str(FIX / "rules"),
                 "--campaigns", str(FIX / "campaigns")]) == 0
    out = capsys.readouterr().out
    assert "13 generated-current" in out and "playbook.yaml" in out and "stale" not in out and "locked" not in out


@pytest.mark.slow
def test_wren_builds_and_check_math_finds_nothing(tmp_path):
    from dnd_doc_builder.check_math import check_math
    from dnd_doc_builder.common import Character
    from dnd_doc_builder.render import build_documents
    build_documents(WREN, tmp_path, library_dirs=[FIX / "library"], campaign_dirs=[FIX / "campaigns"],
                    private_rules=[FIX / "rules"], log=lambda *a: None)
    assert len(list(tmp_path.glob("*.pdf"))) == 3
    _, scanned = check_math(Character(WREN, library_dirs=[FIX / "library"], campaign_dirs=[FIX / "campaigns"]), tmp_path)
    assert {k: [f"{h.label} {h.value}" for h in v] for k, v in scanned.items() if v} == {}
