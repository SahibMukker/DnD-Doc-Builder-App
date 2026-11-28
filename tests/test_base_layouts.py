"""Phase 3a step 4: the base layouts (characters/layouts.py, dnd_doc_builder/layouts/base/), on the
fixture Wren created from her answers files at levels 1 and 5 (tests/fixtures/answers/), with
invented slot text (tests/fixtures/wren-slots/). Story snapshots: tests/fixtures/snapshots/wren-*.json
(rewrite with --update-snapshots). No resources needed."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import snapshots
import story
from dnd_doc_builder import blocks as B
from dnd_doc_builder import check_math
from dnd_doc_builder.characters.create import create
from dnd_doc_builder.characters.layouts import BASE, official_values, write_base_layout_files
from dnd_doc_builder.common import Character
from dnd_doc_builder.content_yaml import ContentError, dump, load
from dnd_doc_builder.render import build_documents
from dnd_doc_builder.rules.loader import load_rules
from dnd_doc_builder.validate import validate

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LIB, CAMPAIGNS, RULES = FIXTURES / "library", FIXTURES / "campaigns", FIXTURES / "rules"
SNAPSHOTS = FIXTURES / "snapshots"


@pytest.fixture(scope="module")
def rules():
    return load_rules(private=[RULES])


def make_wren(tmp_path, rules, level, slots=True, companions=None, name="wren-example"):
    ans = load(FIXTURES / "answers" / f"wren-level{level}.yaml").data
    if companions:
        ans["companions"] = companions
    data, problems = create(ans, rules)
    assert problems == [], problems
    folder = tmp_path / name
    folder.mkdir(parents=True)
    (folder / "character.yaml").write_text(dump(data), encoding="utf-8")
    write_base_layout_files(folder, data)
    if slots:
        shutil.copytree(FIXTURES / "wren-slots", folder, dirs_exist_ok=True)
    return folder


def build(folder, out, **kw):
    return build_documents(folder, out, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS], private_rules=[RULES],
                           log=lambda *a: None, **kw)


def record(folder, out, **kw):
    with story.recording(build=False) as rec:
        build(folder, out, docs=["v2", "guide"], **kw)
    return rec


# ---------------------------------------------------------------- the layouts themselves
def _names(items, out):
    for item in items:
        name = item if isinstance(item, str) else next(iter(item))
        out.add(name)


@pytest.mark.parametrize("doc, kinds", [("v2", B.V2_DATA_BLOCKS), ("guide", B.GUIDE_DATA_BLOCKS)])
def test_the_base_layouts_use_every_data_block(doc, kinds):
    used = set()
    for p in sorted((BASE / doc).glob("*.yaml")):
        if p.name != "_doc.yaml":
            _names(load(p).data, used)
    assert set(kinds) - used == set()


def test_the_base_layouts_hold_no_character_text():
    """Generic: every name in them is a template, never a character's or a book's words."""
    text = "".join(p.read_text(encoding="utf-8") for p in sorted(BASE.rglob("*.yaml")))
    for word in ("Elias", "Wren", "Tess", "Cleric", "Warden", "Aasimar"):
        assert word not in text


# ---------------------------------------------------------------- the fixture at levels 1 and 5
@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
@pytest.mark.parametrize("level", [1, 5])
def test_wren_story_matches_snapshot(tmp_path, rules, update_snapshots, level):
    rec = record(make_wren(tmp_path, rules, level), tmp_path / "out")
    d = snapshots.compare(SNAPSHOTS / f"wren-level{level}.json", rec, update_snapshots)
    assert d == [], "\n".join(d)


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_level_5_has_what_level_1_hasnt(tmp_path, rules):
    one = story.dumps({"v2": record(make_wren(tmp_path / "1", rules, 1), tmp_path / "o1")["v2"]})
    five = story.dumps({"v2": record(make_wren(tmp_path / "5", rules, 5), tmp_path / "o5")["v2"]})
    for text in ("Keeper's Watch", "Lantern Path Spells", "Ability Score Improvement", "Kindle", "Lantern Ward"):
        assert text in five and text not in one, text


@pytest.mark.parametrize("level", [1, 5])
def test_wren_validates_clean(tmp_path, rules, level):
    rep = validate(make_wren(tmp_path, rules, level), library_dirs=[LIB], campaign_dirs=[CAMPAIGNS],
                   private_rules=[RULES])
    assert rep.errors == [] and rep.warnings == [], rep.lines()


def test_official_mapping(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    ch = Character(folder, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS])
    from dnd_doc_builder.characters.layouts import context_for
    context_for(ch, rules)
    off = official_values(ch, {"extends": "base", "fields": {"Treasure": "Mine"}})
    assert [r["name"] for r in off["weapon_rows"]] == ["Dagger", "Unarmed Strike"]
    assert ch.t(off["weapon_rows"][0]["bonus"]) == "+5" and ch.t(off["weapon_rows"][0]["damage"]) == "1d4+2 piercing"
    assert off["fields"]["Treasure"] == "Mine"                                # the character's own field wins
    prof = ch.t(off["fields"]["ProficienciesLang"])
    assert prof.startswith("Armour: light, medium, shields\nWeapons: simple, boathook")
    assert "Saves: Constitution, Wisdom" in prof and "'" in prof and "’" not in prof
    assert ch.t(off["fields"]["Features and Traits"]).startswith("WARDEN: Lantern Bearer, Kindle, Ward Techniques")


# ---------------------------------------------------------------- missing pieces
def test_a_normal_build_lists_every_missing_piece_and_writes_nothing(tmp_path, rules, monkeypatch):
    from dnd_doc_builder import common
    folder = make_wren(tmp_path, rules, 5, slots=False)
    (LIB_COPY := tmp_path / "lib").mkdir()
    shutil.copytree(LIB, LIB_COPY, dirs_exist_ok=True)
    (LIB_COPY / "features" / "feats.yaml").unlink()                      # no ASI card
    shutil.copytree(common.BUILTIN_LIBRARY, tmp_path / "builtin", ignore=shutil.ignore_patterns("feats.yaml"))
    monkeypatch.setattr(common, "BUILTIN_LIBRARY", tmp_path / "builtin")  # 3c: the committed library has one now
    with pytest.raises(ContentError) as e:
        build_documents(folder, tmp_path / "out", library_dirs=[LIB_COPY], campaign_dirs=[CAMPAIGNS],
                        private_rules=[RULES], log=lambda *a: None)
    msg = str(e.value)
    for piece in ("card missing: srd-5.2.1:feat:ability-score-improvement", "slot empty: v2/roleplay",
                  "slot empty: guide/intro", "slot empty: guide/summary"):
        assert piece in msg
    assert not list((tmp_path / "out").glob("*.pdf")) if (tmp_path / "out").exists() else True


def test_a_draft_build_shows_placeholders(tmp_path, rules):
    text = story.dumps(record(make_wren(tmp_path, rules, 5, slots=False), tmp_path / "out", draft=True))
    assert "slot empty: v2/roleplay" in text and "slot empty: guide/intro" in text and "draft placeholder" in text


# ---------------------------------------------------------------- companions
COMPANION = [{"name": "Pike", "source": "invented", "kind": "Tiny Beast", "ac": 13, "hp": "{{2 * level}}",
              "speeds": {"walk": 20, "swim": 40}, "abilities": {"str": 4, "dex": 16, "con": 10, "int": 3, "wis": 12, "cha": 5},
              "attacks": [{"name": "Bite", "to_hit": "{{sgn(pb + 3)}}", "damage": "1d4+3 piercing"}],
              "traits": [{"name": "Hold Breath", "text": "Stays under for an hour."}]}]


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_the_companion_page(tmp_path, rules):
    with_pike = story.dumps(record(make_wren(tmp_path / "a", rules, 5, companions=COMPANION), tmp_path / "oa"))
    assert "Companions" in with_pike and "Pike (Tiny Beast)" in with_pike and "Hold Breath." in with_pike
    assert "swim 40 ft" in with_pike and "10" in with_pike                     # hp: {{2 * level}} at level 5
    without = story.dumps(record(make_wren(tmp_path / "b", rules, 5), tmp_path / "ob"))
    assert "Pike" not in without and "COMPANIONS" not in without.upper().replace("COMPANION PAGE", "")


# ---------------------------------------------------------------- extends: add / replace / remove
def test_extends_add_replace_remove(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    v2 = folder / "v2"
    (v2 / "notes.yaml").write_text(dump([{"bar": "Notes"}, {"para": "Wren's own section."}]), encoding="utf-8")
    (v2 / "my-glossary.yaml").write_text(dump([{"bar": "Words"}, {"glossary": [["Ferry", "A boat."]]}]), encoding="utf-8")
    (v2 / "_doc.yaml").write_text(dump({"extends": "base", "add": [{"file": "notes.yaml", "after": "attacks"}],
                                        "replace": {"glossary": "my-glossary.yaml"}, "remove": ["resting"]}),
                                  encoding="utf-8")
    text = story.dumps(record(folder, tmp_path / "out"))
    assert "Wren's own section." in text and "A boat." in text and "What you get back" not in text
    from dnd_doc_builder.characters.layouts import doc_paths
    d = B.parse_doc(load(v2 / "_doc.yaml").data, B.V2Doc, "v2")
    assert [p.name for p in doc_paths(v2, d, "v2")] == [
        "page-one.yaml", "attacks.yaml", "notes.yaml", "tracker.yaml", "spellcasting.yaml", "features.yaml",
        "companions.yaml", "equipment.yaml", "story.yaml", "roleplay.yaml", "my-glossary.yaml"]


@pytest.mark.parametrize("doc, message", [
    ({"extends": "base", "remove": ["nope"]}, "remove: no base section 'nope'"),
    ({"extends": "base", "replace": {"glossary": "gone.yaml"}}, "listed but missing: gone.yaml"),
    ({"extends": "base", "add": [{"file": "x.yaml", "after": "nope"}]}, "no base section 'nope'"),
    ({"extends": "base", "sections": ["a.yaml"]}, "with extends: base, the sections come from the base layout"),
])
def test_extends_errors(tmp_path, rules, doc, message):
    folder = make_wren(tmp_path, rules, 5)
    (folder / "v2" / "x.yaml").write_text(dump([{"para": "x"}]), encoding="utf-8")
    (folder / "v2" / "_doc.yaml").write_text(dump(doc), encoding="utf-8")
    rep = validate(folder, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS], private_rules=[RULES])
    assert any(message in e for e in rep.errors), rep.lines()


def test_an_unused_own_file_is_an_error(tmp_path, rules):
    folder = make_wren(tmp_path, rules, 5)
    (folder / "v2" / "stray.yaml").write_text(dump([{"para": "x"}]), encoding="utf-8")
    rep = validate(folder, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS], private_rules=[RULES])
    assert any("section files not used by add / replace: stray.yaml" in e for e in rep.errors), rep.lines()


# ---------------------------------------------------------------- the PDFs (slow)
@pytest.mark.slow
@pytest.mark.parametrize("level", [1, 5])
def test_wren_builds_all_three_documents_and_check_math_passes(tmp_path, rules, level):
    folder = make_wren(tmp_path, rules, level)
    written = build(folder, tmp_path / "out")
    assert sorted(written) == ["guide", "official", "v2"]
    ch = Character(folder, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS])
    assert check_math.check_ac(ch) + check_math.check_hp(ch) + check_math.check_hit_dice(ch) == []
    _, scanned = check_math.check_math(ch, tmp_path / "out")
    assert len(scanned) == 3 and all(hits == [] for hits in scanned.values()), scanned
