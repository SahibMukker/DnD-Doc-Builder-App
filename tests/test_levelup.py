"""Phase 3a step 6: level-up with diff + confirm (characters/levelup.py). The fixture tests need no
resources; Elias's dry run reads his folder by path (and must leave it byte-identical), and the
applied level-up runs on a temporary copy, never on the real folder."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from dnd_doc_builder import check_math
from dnd_doc_builder.characters.create import create
from dnd_doc_builder.characters.levelup import LevelUpError, plan
from dnd_doc_builder.cli import main
from dnd_doc_builder.common import Character
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.render import build_documents
from dnd_doc_builder.rules.loader import load_rules

from conftest import ELIAS_SLUG
from test_base_layouts import CAMPAIGNS, FIXTURES, RULES, make_wren
from test_sections import generate

ANSWERS = FIXTURES / "answers"


@pytest.fixture(scope="module")
def rules():
    return load_rules(private=[RULES])


def checksum(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def level_up(folder, to, *extra, answers=None):
    args = ["characters", "level-up", str(folder), "--to", str(to), "--private", str(RULES), "--campaigns", str(CAMPAIGNS)]
    if answers:
        args += ["--answers", str(answers)]
    return main(args + list(extra))


# ---------------------------------------------------------------- the fixture
def test_levelling_up_equals_creating_at_that_level(rules):
    """Wren levelled 1 -> 5 is the Wren created at 5: the same data, and the same canonical text."""
    one, _ = create(load(ANSWERS / "wren-level1.yaml").data, rules)
    five, _ = create(load(ANSWERS / "wren-level5.yaml").data, rules)
    up, report = plan(one, rules, 5, load(ANSWERS / "wren-level1-to-5.yaml").data)
    assert report["unanswered"] == [] and report["hand_fields"] == []
    assert up == five and dump(up) == dump(five)                  # the same data, written the same way


def test_levelling_up_writes_the_same_bytes_as_creating(tmp_path, rules):
    """`characters new` at 5 and `characters new` at 1 then `level-up --to 5 --apply` write the
    same character.yaml, byte for byte (the canonical writer sorts the choice keys)."""
    for level in (1, 5):
        assert main(["characters", "new", "wren-example", "--answers", str(ANSWERS / f"wren-level{level}.yaml"),
                     "--out", str(tmp_path / f"new{level}"), "--private", str(RULES),
                     "--campaigns", str(CAMPAIGNS)]) == 0
    up = tmp_path / "new1" / "wren-example"
    assert level_up(up, 5, "--apply", "--yes", answers=ANSWERS / "wren-level1-to-5.yaml") == 0
    assert (up / "character.yaml").read_bytes() == (tmp_path / "new5" / "wren-example" / "character.yaml").read_bytes()


def test_a_file_out_of_the_canonical_key_order_keeps_its_order(rules):
    """3c: an imported character.yaml (equipment after companions) is levelled up in its own key order: only
    the changed values move in the diff."""
    one, _ = create(load(ANSWERS / "wren-level1.yaml").data, rules)
    keys = list(one)
    moved = {k: one[k] for k in keys if k != "name"} | {"name": one["name"]}     # name last: not canonical
    up, _ = plan(moved, rules, 2, load(ANSWERS / "wren-level1-to-5.yaml").data)
    assert list(up)[-1] == "name" and [k for k in up if k in moved] == [k for k in moved if k in up]
    up2, _ = plan(one, rules, 2, load(ANSWERS / "wren-level1-to-5.yaml").data)
    assert list(up2)[0] == "name"                                    # a canonical file stays canonical


def test_the_plan_lists_features_and_choices(rules):
    one, _ = create(load(ANSWERS / "wren-level1.yaml").data, rules)
    _, report = plan(one, rules, 5)
    assert [f.rid for f in report["new_features"]] == [
        "fixture:class:warden/kindle", "fixture:class:warden/ward-techniques", "fixture:class:warden/warden-subclass",
        "fixture:class:warden/ability-score-improvement"]
    assert {ch.key: n for ch, n in report["unanswered"]} == {
        "fixture:class:warden/ward-techniques/ward-techniques": 2,
        "fixture:class:warden/ability-score-improvement/feat@4": 1,
        "fixture:class:warden/spellcasting/prepared": 2,
        "fixture:class:warden/subclass": 1}
    assert report["hp"] == {"old": 10, "new": 38, "method": "fixed average"}    # 8+2, then 4 x (5+2)


def test_a_level_that_isnt_higher(rules):
    one, _ = create(load(ANSWERS / "wren-level1.yaml").data, rules)
    with pytest.raises(LevelUpError, match="already level 1"):
        plan(one, rules, 1)


def test_dry_run_writes_nothing_and_lists_stale_sections(tmp_path, rules, capsys):
    folder = make_wren(tmp_path, rules, 1)
    generate(folder, rules)                                     # guide/slots/combat.yaml, generated-current
    before = checksum(folder)
    assert level_up(folder, 5, answers=ANSWERS / "wren-level1-to-5.yaml") == 0
    out = capsys.readouterr().out
    assert checksum(folder) == before
    assert "guide/slots/combat.yaml: generated (guide.combat): its inputs change" in out
    assert "-  level: 1\n" in out.replace("  -  level", "-  level") or "-  level: 1" in out
    assert "Dry run: nothing written." in out


def test_a_hand_written_literal_of_a_changed_number_is_listed(tmp_path, rules, capsys):
    """Wren 1 -> 5: spell DC 13 -> 15, spell attack +5 -> +7, HP 10 -> 38. A hand-written section
    that copies those numbers is listed; one that templates them isn't."""
    folder = make_wren(tmp_path, rules, 1)
    (folder / "guide" / "slots" / "tips.yaml").write_text(dump([{"para": "Save DC 13, spell attack +5, HP 10."}]),
                                                         encoding="utf-8")
    (folder / "guide" / "slots" / "summary.yaml").write_text(dump([{"para": "Save DC {{dc}}, attack {{sgn(atk)}}. "
                                                                    "Concentration: DC {{const(13)}}."}]),
                                                            encoding="utf-8")
    assert level_up(folder, 5, answers=ANSWERS / "wren-level1-to-5.yaml") == 0
    lines = capsys.readouterr().out.splitlines()
    tips = next(x for x in lines if "guide/slots/tips.yaml" in x)
    assert "holds 'DC 13' (spell save DC 13 -> 15; 8 + PB + Wis 13 -> 15)" in tips
    assert "holds 'attack +5' (spell attack +5 -> +7; PB + Wis +5 -> +7)" in tips and "holds 'HP 10' (hp 10 -> 38)" in tips
    assert not any("guide/slots/summary.yaml" in x for x in lines)      # templates and const() follow no number


def test_apply_needs_every_new_choice(tmp_path, rules, capsys):
    folder = make_wren(tmp_path, rules, 1)
    before = checksum(folder)
    assert level_up(folder, 5, "--apply", "--yes") == 1
    assert "unanswered; nothing written" in capsys.readouterr().out
    assert checksum(folder) == before and not (folder / ".backup").exists()


def test_apply_asks_first(tmp_path, rules, monkeypatch, capsys):
    folder = make_wren(tmp_path, rules, 1)
    before = checksum(folder)
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert level_up(folder, 5, "--apply", answers=ANSWERS / "wren-level1-to-5.yaml") == 1
    assert checksum(folder) == before


def test_apply_backs_up_and_a_locked_section_survives(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 1)
    combat = generate(folder, rules)
    d = load(combat).data
    d["blocks"].append({"para": "Wren's player added this."})          # now locked
    combat.write_text(dump(d), encoding="utf-8")
    locked = combat.read_bytes()
    old = (folder / "character.yaml").read_bytes()
    assert level_up(folder, 5, "--apply", "--yes", answers=ANSWERS / "wren-level1-to-5.yaml") == 0
    assert combat.read_bytes() == locked
    (backup,) = list((folder / ".backup").iterdir())
    assert (backup / "character.yaml").read_bytes() == old
    assert load(folder / "character.yaml").data["classes"][0]["level"] == 5
    assert main(["content", "status", str(folder), "--private", str(RULES), "--campaigns", str(CAMPAIGNS)]) == 0


# ---------------------------------------------------------------- Elias
ELIAS_ANSWERS = {"choices": {"srd-5.2.1:class:cleric/spellcasting/prepared": [
    "srd-5.2.1:spell:spirit-guardians", "srd-5.2.1:spell:dispel-magic"]}}


def elias_args(content_1b, private_rules):
    return ["--private", str(private_rules), "--campaigns", str(content_1b / "campaigns")]


def test_elias_level_5_dry_run(content_1b, private_rules, capsys):
    folder = content_1b / "characters" / ELIAS_SLUG
    before = checksum(folder)
    assert main(["characters", "level-up", str(folder), "--to", "5"] + elias_args(content_1b, private_rules)) == 0
    out = capsys.readouterr().out
    assert checksum(folder) == before
    assert "   5  srd-5.2.1:class:cleric/sear-undead  (Sear Undead)" in out
    assert "New always-prepared spells: mass-healing-word, revivify (from srd-5.2.1:subclass:life-domain)" in out
    assert "slots {1: 4, 2: 3} -> {1: 4, 2: 3, 3: 2}; cantrips 4 -> 4; prepared 7 -> 9" in out
    assert "OPEN     srd-5.2.1:class:cleric/spellcasting/prepared: pick 2 more" in out
    assert "HP 35 -> 43 (fixed average)" in out and "Proficiency bonus +2 -> +3" in out
    assert "-  level: 4" in out and "+  level: 5" in out
    # his checklist's level-4 history line copies the numbers the level-up changes
    assert ("guide/12-level-by-level-checklist.yaml: hand-written: mentions level 4; mentions spell slots; "
            "holds 'HP 35' (hp 35 -> 43); holds 'DC 15' (spell save DC 15 -> 16; 8 + PB + Wis 15 -> 16); "
            "holds 'attack +7' (spell attack +7 -> +8; PB + Wis +7 -> +8)") in out
    # his concentration rule's DC 10 carries the rule-constant marker (Phase 3b step 0)
    tips = next(x for x in out.splitlines() if "guide/13-tips-tricks-and-things-to-know.yaml" in x)
    assert "DC 10" not in tips and tips.endswith("hand-written: mentions spell slots (a person, or 3b, updates it)")


@pytest.mark.slow
def test_elias_applied_to_a_copy_builds_and_check_math_passes(content_1b, private_rules, tmp_path):
    real = content_1b / "characters" / ELIAS_SLUG
    before = checksum(real)
    folder = tmp_path / ELIAS_SLUG
    shutil.copytree(real, folder)
    answers = tmp_path / "answers.yaml"
    answers.write_text(dump(ELIAS_ANSWERS), encoding="utf-8")
    assert main(["characters", "level-up", str(folder), "--to", "5", "--answers", str(answers), "--apply", "--yes"]
                + elias_args(content_1b, private_rules)) == 0
    assert checksum(real) == before                                        # the real folder is never touched
    # his library has cards for his level-4 spells only: invented cards for the four new ones
    (folder / "library").mkdir()
    (folder / "library" / "spells_extra.yaml").write_text(dump({"source": "test", "spells": [
        {"name": n, "level": 3, "school": "Abjuration", "casting_time": "Action", "range": "Self",
         "duration": "Instantaneous", "components": "V", "desc": "Invented test card."}
        for n in ("Mass Healing Word", "Revivify", "Spirit Guardians", "Dispel Magic")]}), encoding="utf-8")
    out = tmp_path / "out"
    written = build_documents(folder, out, library_dirs=[content_1b / "library"],
                              campaign_dirs=[content_1b / "campaigns"], log=lambda *a: None)
    assert sorted(written) == ["guide", "official", "v2"]
    ch = Character(folder, library_dirs=[content_1b / "library"], campaign_dirs=[content_1b / "campaigns"])
    assert (ch.level, ch.dc, ch.atk, ch.hp_max) == (5, 16, 8, 43)
    lines, scanned = check_math.check_math(ch, out)
    # passes as Elias's approved level 4 PDFs do (test_check_math.test_elias_approved_pdfs): no data
    # problem, the current DC and attack never flagged, AC and Hit Dice all match; what's left is his
    # own text (grapple / Necrotic Shroud DCs, the guide's history and projections)
    assert not any(line.startswith("  !!") for line in lines), lines
    found = {(h.label, h.value) for hits in scanned.values() for h in hits}
    assert len(scanned) == 3 and ("DC", "16") not in found and ("spell attack", "+8") not in found
    assert not any(label in ("AC", "Hit Dice") for label, _ in found), found
    assert {v for label, v in found if label == "HP"} <= {"35", "51", "59", "16"}
