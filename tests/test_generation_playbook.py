"""D16: the playbook (characters/playbook.py, generation/playbook.py). Its schema, its form check, its
storage and lock, the sections going stale when it's edited, V7 against it, and `claude guide`
refusing without a current one. Offline: a fake transport answers."""
from __future__ import annotations

import json

from dnd_doc_builder.characters import playbook as PBF
from dnd_doc_builder.characters.sections import state_of, stamp
from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation import claims as V6
from dnd_doc_builder.generation import consistency as V7
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import playbook as GP
from dnd_doc_builder.generation.validators import character_context, errors
from test_generation_guide import PLAYBOOK_BODY, REASON, put_playbook, wren   # noqa: F401  (the fixture)
from test_generation_validators import Seq

CLAIMS = json.dumps({"claims": [{"location": "[1]", "claim": f"c{i}", "verdict": "supported", "quote": "Warden"}
                                for i in range(12)], "reviewer_notes": ""})


def reply(body=None, grounded=("fixture:class:warden/kindle", "fixture:spell:spark"), notes=""):
    return json.dumps({**(body or PLAYBOOK_BODY), "grounded_in": list(grounded), "reviewer_notes": notes})


def subject():
    return P.locate("wren-example")


def check(text):
    subj = subject()
    pk = P.character_pack(subj, "playbook")
    return GP.validate(character_context(subj, pk), text)


def fake(monkeypatch, texts):
    f = Seq(texts)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    return f


# ---------------------------------------------------------------- the schema and the form check
def test_the_schema_is_flat_strict_and_all_required():
    unions = []

    def walk(v, path="$"):
        if isinstance(v, dict):
            if "anyOf" in v or "oneOf" in v:
                unions.append(path)
            if v.get("type") == "object":
                assert v.get("additionalProperties") is False, path
                assert set(v["required"]) == set(v["properties"]), path      # 0 optional parameters
            for k, x in v.items():
                walk(x, f"{path}.{k}")
        elif isinstance(v, list):
            for x in v:
                walk(x, path)
    walk(GP.SCHEMA)
    assert unions == []
    assert list(GP.SCHEMA["properties"]) == list(PBF.FIELDS) + ["grounded_in", "reviewer_notes"]


def test_a_good_playbook_passes(wren):
    assert errors(check(reply())) == []


def test_slot_levels_choices_and_picks_must_match_the_pack(wren):
    bad = json.loads(json.dumps(PLAYBOOK_BODY))
    bad["slot_plan"] = [{"slot_level": 1, "use": "Mend.", "reason": REASON},
                        {"slot_level": 3, "use": "Lantern Ward.", "reason": REASON}]
    bad["next_choices"] = [{"level": 8, "choice": "fixture:class:warden/ability-score-improvement/feat@8",
                            "picks": ["srd-5.2.1:feat:alert", "srd-5.2.1:feat:grappler"], "reason": REASON}]
    bad["healing_order"] = []
    msgs = [(m.location, m.what) for m in errors(check(reply(bad)))]
    assert ("slot_plan", "slot_level 3") in msgs                          # no level 3 slots at level 5
    assert ("slot_plan", "slot_level 2 given 0 time(s)") in msgs          # every slot level once
    assert ("next_choices[0].picks", "srd-5.2.1:feat:alert") in msgs      # not one of the choice's options
    assert ("next_choices[0].picks", "2 pick(s)") in msgs                 # the choice takes one
    assert any(loc == "next_choices" and "@12" in what for loc, what in msgs)   # the level 12 choice is missing
    assert ("healing_order", "empty") in msgs


def test_messages_name_the_playbook_field(wren):
    bad = json.loads(json.dumps(PLAYBOOK_BODY))
    bad["position"]["reason"] = "Your spell save DC 15 is high enough to stand there."      # a literal current DC
    v3 = [m for m in errors(check(reply(bad))) if m.validator == "V3"]
    assert v3 and v3[0].location == "position.reason"


def test_the_claim_check_reads_the_labelled_fields():
    out, _ = GP.parse(reply())
    blocks = GP.claim_blocks(out)
    assert blocks[0] == {"para": "role.decision: You keep the party standing and the lantern lit."}
    assert not any(".picks" in b["para"] or ".choice" in b["para"] for b in blocks)


# ---------------------------------------------------------------- storage, the lock, the command
def test_claude_playbook_writes_a_stamped_current_playbook(wren, monkeypatch, capsys):
    PBF.path_of(wren).unlink()
    f = fake(monkeypatch, [reply(), CLAIMS])
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write"]) == 0
    data = load(wren / "playbook.yaml").data
    g = data["generated"]
    assert g["task"] == "playbook" and len(g["request_sha256"]) == 64 and g["prompt_version"].startswith("style-")
    assert data["playbook"] == PLAYBOOK_BODY
    assert [x["output_config"]["effort"] for x in f.sent] == ["high", "medium"]     # playbook, then V6
    assert f.sent[0]["output_config"]["format"]["schema"] == GP.SCHEMA
    assert "# The playbook (this" not in json.dumps(f.sent[0]["system"])                 # its own pack holds none
    out = capsys.readouterr().out
    assert "V6: 12 claims" in out and out.index("thin entries in wren-example: none") < out.index("attempt 1")
    assert g["status"] == "proposed"                                            # 3c: until approved
    assert main(["content", "status", str(wren), "--private", str(P.FIXTURES / "rules"),
                 "--campaigns", str(P.FIXTURES / "campaigns")]) == 0
    assert "playbook.yaml  proposed  (playbook)" in capsys.readouterr().out
    assert main(["claude", "playbook", "wren-example", "--approve"]) == 0
    assert load(wren / "playbook.yaml").data["generated"]["status"] == "approved"
    assert main(["content", "status", str(wren), "--private", str(P.FIXTURES / "rules"),
                 "--campaigns", str(P.FIXTURES / "campaigns")]) == 0
    assert "playbook.yaml  generated-current  (playbook)" in capsys.readouterr().out


def test_a_hand_edited_playbook_is_locked_and_needs_force_and_a_yes(wren, monkeypatch, capsys):
    p = PBF.path_of(wren)
    data = load(p).data
    data["playbook"]["position"]["decision"] = "Stand at the front, beside the fighter."
    p.write_bytes(dump(data).encode("utf-8"))
    subj = subject()
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    assert PBF.state_of(p, d, r, rules).state == "locked"
    assert PBF.current(p, d, r, rules) == (True, "locked")                 # the player's decision: still current
    f = fake(monkeypatch, [reply(), CLAIMS])
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write"]) == 0
    assert "locked" in capsys.readouterr().out and f.sent == []
    monkeypatch.setattr("builtins.input", lambda q: "n")
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write", "--force"]) == 0
    assert "kept" in capsys.readouterr().out and f.sent == []
    assert load(p).data["playbook"]["position"]["decision"] == "Stand at the front, beside the fighter."
    monkeypatch.setattr("builtins.input", lambda q: "y")
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write", "--force"]) == 0
    assert load(p).data["playbook"] == PLAYBOOK_BODY and len(f.sent) == 2


def test_a_hand_written_playbook_is_never_replaced(wren, monkeypatch, capsys):
    p = PBF.path_of(wren)
    p.write_bytes(dump({"playbook": PLAYBOOK_BODY}).encode("utf-8"))
    f = fake(monkeypatch, [])
    assert main(["claude", "playbook", "wren-example", "--mode", "live", "--write", "--force"]) == 0
    assert "hand-written: never replaced" in capsys.readouterr().out and f.sent == []


def test_editing_the_playbook_marks_the_sections_stale(wren):
    subj = subject()
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    path = wren / "guide" / "slots" / "combat.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = [{"para": "Stand in the second rank."}]
    path.write_bytes(dump(stamp(blocks, "test", "guide.combat", [], d, r, rules,
                                playbook=P.playbook_body(subj))).encode("utf-8"))
    assert state_of(path, d, r, rules).state == "generated-current"
    body = json.loads(json.dumps(PLAYBOOK_BODY))
    body["position"]["decision"] = "Stand at the front."
    put_playbook(subj, body)
    assert state_of(path, d, r, rules).state == "stale"
    assert "Stand at the front." in P.character_pack(subj, "guide.combat").layers[1].text     # the sections' pack


def test_the_playbook_supports_no_claim(wren):
    pk = P.character_pack(subject(), "guide.combat")
    assert "# The playbook (this" in pk.layers[1].text and "# The playbook (this" not in V6.pack_text(pk)


# ---------------------------------------------------------------- claude guide needs a current playbook
def test_claude_guide_refuses_without_a_current_playbook(wren, monkeypatch, capsys):
    f = fake(monkeypatch, [])
    PBF.path_of(wren).unlink()
    assert main(["claude", "guide", "wren-example", "--mode", "live", "--section", "guide.intro"]) == 1
    assert "no current playbook (playbook.yaml is missing)" in capsys.readouterr().err
    put_playbook(subject())
    d = load(wren / "character.yaml").data
    d["abilities"]["base"]["wis"] -= 2                                 # the character changed: the playbook is stale
    (wren / "character.yaml").write_bytes(dump(d).encode("utf-8"))
    assert main(["claude", "guide", "wren-example", "--mode", "live", "--section", "guide.intro"]) == 1
    assert "playbook.yaml is stale" in capsys.readouterr().err and f.sent == []


def test_no_playbook_lets_a_test_run_without_one(wren, monkeypatch, capsys):
    PBF.path_of(wren).unlink()
    bad = json.dumps({"blocks": [], "grounded_in": [], "reviewer_notes": ""})       # fails V4: no LLM text needed
    f = fake(monkeypatch, [bad, bad])
    assert main(["claude", "guide", "wren-example", "--mode", "live", "--section", "guide.intro", "--no-playbook"]) == 1
    assert len(f.sent) == 2 and "# The playbook (this" not in json.dumps(f.sent[0]["system"])


# ---------------------------------------------------------------- V7 against the playbook
def section(folder, slot, text):
    doc, name = slot.split(".", 1)
    p = folder / doc / "slots" / f"{name}.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    gen = {"by": "test", "task": slot, "grounded_in": [], "inputs_sha256": "0" * 64, "text_sha256": "0" * 64}
    p.write_bytes(dump({"generated": gen, "blocks": [{"para": text}]}).encode("utf-8"))


def test_v7_reports_a_sentence_that_contradicts_the_playbook(wren, monkeypatch, capsys):
    front = "Stand at the front, in reach of every enemy."
    section(wren, "guide.combat", front)
    section(wren, "guide.summary", "Heal with Kindle first.")
    pos = PLAYBOOK_BODY["position"]["decision"]
    rep = {"findings": [
        {"topic": "positioning", "section_a": "guide.combat", "sentence_a": front, "section_b": "playbook",
         "sentence_b": pos, "playbook_field": "position.decision", "why": "The front isn't the second rank."},
        {"topic": "positioning", "section_a": "guide.combat", "sentence_a": front, "section_b": "playbook",
         "sentence_b": pos, "playbook_field": "role.decision", "why": "Names the wrong field."}],
        "reviewer_notes": ""}
    bad = json.dumps({"blocks": [], "grounded_in": [], "reviewer_notes": ""})
    f = fake(monkeypatch, [json.dumps(rep), bad, bad])        # the first finding triggers a regeneration (12d)
    assert main(["claude", "guide", "wren-example", "--consistency", "--mode", "live"]) == 1
    out = capsys.readouterr().out
    first, second = out.split("2. ")[0], out.split("2. ")[1]
    assert f'playbook position.decision: "{pos}"' in first and "check by hand" not in first
    assert "check by hand" in second                                  # its sentence isn't the field it names
    sent = f.sent[0]["messages"][0]["content"]
    assert "# The playbook (field: decision)" in sent and f"position.decision: {pos}" in sent
    assert f.sent[0]["output_config"]["format"]["schema"] == V7.SCHEMA


# ---------------------------------------------------------------- the committed Wren
def test_wrens_playbook_is_its_stored_replay():
    """Her committed playbook is exactly its recorded reply (request_sha256), stamped and current."""
    from dnd_doc_builder.characters.sections import text_hash
    from dnd_doc_builder.generation.client import text_of
    from dnd_doc_builder.generation.replay import COMMITTED, Store
    from test_generation_guide import WREN
    data = load(PBF.path_of(WREN)).data
    g = data["generated"]
    out, why = GP.parse(text_of(Store(COMMITTED, COMMITTED).load(g["request_sha256"])["response"]), legacy=True)
    assert out is not None, why
    assert GP.body(out) == data["playbook"] and text_hash(data["playbook"]) == g["text_sha256"]
    subj = P.locate(str(WREN))
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    assert PBF.state_of(PBF.path_of(WREN), d, r, rules).state == WRENS_PLAYBOOK


WRENS_PLAYBOOK = "generated-current"      # step 10e: regenerated from the completed fixture text
