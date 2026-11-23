"""Phase 3a step 5: generated sections, their hashes and the lock (characters/sections.py), on
the fixture Wren. The `stamp` helper marks a section as generated without any model."""
from __future__ import annotations

from pathlib import Path

import pytest

import story
from dnd_doc_builder.characters.models import CharacterFile
from dnd_doc_builder.characters.resolve import resolve
from dnd_doc_builder.characters.sections import (LockedError, inputs, inputs_hash, stamp, state_of, status,
                                                 text_hash, write_generated)
from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.rules.loader import load_rules

from test_base_layouts import CAMPAIGNS, LIB, RULES, make_wren, record

GROUNDED = ["fixture:class:warden/kindle", "fixture:subclass:lantern-path/keepers-watch"]


@pytest.fixture(scope="module")
def rules():
    return load_rules(private=[RULES])


def setup(folder, rules):
    data = load(folder / "character.yaml").data
    return data, resolve(CharacterFile.model_validate(data), rules, check_fields=False)


def generate(folder, rules, rel="guide/slots/combat.yaml", task="guide.combat"):
    data, r = setup(folder, rules)
    path = folder / rel
    blocks = load(path).data
    path.write_text(dump(stamp(blocks, "test", task, GROUNDED, data, r, rules)), encoding="utf-8")
    return path


def test_the_four_states(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    data, r = setup(folder, rules)
    combat = generate(folder, rules)
    tips = generate(folder, rules, "guide/slots/tips.yaml", "guide.tips")
    summary = generate(folder, rules, "guide/slots/summary.yaml", "guide.summary")
    assert state_of(combat, data, r, rules).state == "generated-current"
    # locked: the text changed by hand since it was written
    d = load(tips).data
    d["blocks"][0]["bullets"][0] = "Your DC is {{dc}}, and Wren knows it."
    tips.write_text(dump(d), encoding="utf-8")
    # stale: an input changed (the character's Wisdom); combat reads abilities, so it's stale too
    data2 = {**data, "abilities": {**data["abilities"], "wis": 17}}
    states = {s.path.name: s.state for s in status(folder, data2, r, rules)}
    assert states["tips.yaml"] == "locked" and states["combat.yaml"] == "stale" and states["summary.yaml"] == "stale"
    assert states["intro.yaml"] == "hand-written" and states["roleplay.yaml"] == "hand-written"
    # stale: a grounded_in rules entry changed
    other = load_rules(private=[_changed_layer(tmp_path, rules)])
    assert state_of(summary, data, r, other).state == "stale"


def _changed_layer(tmp_path, rules):
    import shutil
    dst = tmp_path / "rules2"
    shutil.copytree(RULES, dst)
    w = load(dst / "classes" / "warden.yaml").data
    next(f for f in w["features"] if f["id"] == "kindle")["text"] = ["Changed text for the test."]
    (dst / "classes" / "warden.yaml").write_text(dump(w), encoding="utf-8")
    return dst


def test_formatting_doesnt_lock_a_section(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    path = generate(folder, rules)
    data, r = setup(folder, rules)
    path.write_text(path.read_text(encoding="utf-8").replace("\n", "\n\n"), encoding="utf-8")   # blank lines
    assert state_of(path, data, r, rules).state == "generated-current"


def test_the_inputs_are_what_the_task_reads(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    data, r = setup(folder, rules)
    i = inputs("guide.combat", data, r, rules, GROUNDED)
    assert sorted(i) == ["character", "resolver", "rules", "task"]
    assert sorted(i["character"]) == ["abilities", "build", "choices", "classes", "equipment", "spellcasting"]
    assert sorted(i["resolver"]) == ["features", "level", "spellcasting", "uses"]
    assert sorted(i["rules"]) == sorted(GROUNDED) and i["rules"][GROUNDED[0]]["name"] == "Kindle"
    # a field the task doesn't read doesn't change the hash
    assert inputs_hash("guide.combat", {**data, "story": {"traits": "x"}}, r, rules, GROUNDED) == \
        inputs_hash("guide.combat", data, r, rules, GROUNDED)
    assert inputs_hash("v2.roleplay", {**data, "story": {"traits": "x"}}, r, rules, []) != \
        inputs_hash("v2.roleplay", data, r, rules, [])


@pytest.mark.parametrize("state", ["locked", "hand-written"])
def test_a_locked_or_hand_written_section_isnt_rewritten_without_force(tmp_path, rules, state):
    folder = make_wren(tmp_path, rules, 5)
    data, r = setup(folder, rules)
    path = folder / "guide" / "slots" / "combat.yaml"
    if state == "locked":
        generate(folder, rules)
        d = load(path).data
        d["blocks"].append({"para": "A line a person added."})
        path.write_text(dump(d), encoding="utf-8")
    before = path.read_bytes()
    new = stamp([{"para": "Freshly written."}], "test", "guide.combat", GROUNDED, data, r, rules)
    with pytest.raises(LockedError, match=f"{state}; not overwritten"):
        write_generated(path, new, data, r, rules)
    assert path.read_bytes() == before
    assert write_generated(path, new, data, r, rules, force=True).state == state
    assert load(path).data["blocks"] == [{"para": "Freshly written."}]


def test_a_current_or_stale_section_is_rewritten(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    data, r = setup(folder, rules)
    path = generate(folder, rules)
    new = stamp([{"para": "Rewritten."}], "test", "guide.combat", GROUNDED, data, r, rules)
    assert write_generated(path, new, data, r, rules).state == "generated-current"
    assert text_hash(load(path).data["blocks"]) == load(path).data["generated"]["text_sha256"]


def test_the_metadata_is_never_printed(tmp_path, rules):
    plain = story.dumps(record(make_wren(tmp_path / "a", rules, 5), tmp_path / "oa"))
    folder = make_wren(tmp_path / "b", rules, 5)
    generate(folder, rules)
    stamped = story.dumps(record(folder, tmp_path / "ob"))
    assert stamped == plain and "inputs_sha256" not in stamped and "guide.combat" not in stamped


def test_cli_content_status(tmp_path, rules, capsys):
    folder = make_wren(tmp_path, rules, 5)
    generate(folder, rules)
    assert main(["content", "status", str(folder), "--private", str(RULES), "--campaigns", str(CAMPAIGNS)]) == 0
    out = capsys.readouterr().out
    assert "guide/slots/combat.yaml" in out and "generated-current  (guide.combat)" in out
    assert out.strip().splitlines()[-1] == "1 generated-current, 6 hand-written"
