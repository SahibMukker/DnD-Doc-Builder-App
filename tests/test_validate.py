"""`dnd-doc-builder validate`, and Markdown-lite in character.yaml fields. A made-up character
(test_content.py's) for the unit tests; Elias's converted content must validate clean."""
from __future__ import annotations

import re

import pytest

import story
from conftest import ELIAS_SLUG, yaml_build_args
from dnd_doc_builder.cli import main as cli
from dnd_doc_builder.common import MARKDOWN_FIELDS, PLAIN_FIELDS, Character, field_values
from dnd_doc_builder.render import build_documents
from dnd_doc_builder.validate import validate
from test_content import CHARACTER, GUIDE_FILES, V2_FILES, make


def run(tmp_path, v2=V2_FILES, guide=GUIDE_FILES, character=None):
    char, lib = make(tmp_path, v2, guide)
    if character is not None:
        (char / "character.yaml").write_text(character, encoding="utf-8")
    return validate(char, library_dirs=[lib]), char, lib


def errors_matching(rep, text):
    return [e for e in rep.errors if text in e]


def test_clean_character_validates(tmp_path):
    rep, _, _ = run(tmp_path)
    assert rep.ok, rep.errors


def test_errors_name_file_line_and_block(tmp_path):
    bad = V2_FILES["one.yaml"].replace('callout: "**One slot** per turn."', 'callout: "**One slot per turn."')
    rep, _, _ = run(tmp_path, v2={**V2_FILES, "one.yaml": bad})
    (e,) = rep.errors
    assert e.startswith("v2/one.yaml:10: block 4") and "unmatched **" in e


def test_collects_every_problem(tmp_path):
    one = (V2_FILES["one.yaml"].replace('callout: "**One slot** per turn."', 'callout: "{{nope}} slot"')
           .replace("- space: 4", "- space: four"))
    intro = GUIDE_FILES["intro.yaml"].replace("title: Introduction", "title: Intro & more")
    rep, _, _ = run(tmp_path, v2={**V2_FILES, "one.yaml": one}, guide={**GUIDE_FILES, "intro.yaml": intro})
    assert errors_matching(rep, "unknown name 'nope'")
    assert errors_matching(rep, "v2/one.yaml:9: block 3 (space)")
    assert errors_matching(rep, "guide/intro.yaml:1: block 1 (section)")      # < > & refused here
    assert len(rep.errors) == 3


def test_section_list_problems(tmp_path):
    rep, _, _ = run(tmp_path, v2={**V2_FILES, "_doc.yaml": "sections: [one.yaml]\n"})
    assert errors_matching(rep, "not listed in sections: two.yaml")
    rep, _, _ = run(tmp_path / "b", v2={**V2_FILES, "_doc.yaml": "sections: [one.yaml, two.yaml, three.yaml]\n"})
    assert errors_matching(rep, "listed but missing: three.yaml")


def test_raw_markup_and_tags_are_refused(tmp_path):
    two = V2_FILES["two.yaml"].replace('"Born **here**."', '"Born <b>here</b>."')
    rep, _, _ = run(tmp_path, v2={**V2_FILES, "two.yaml": two})
    assert errors_matching(rep, "looks like a markup tag")


def test_library_problems_name_the_entry(tmp_path):
    char, lib = make(tmp_path, V2_FILES, GUIDE_FILES)
    p = lib / "spells.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("{{dc}}", "{{dcc}}"), encoding="utf-8")
    rep = validate(char, library_dirs=[lib])
    assert any("spells.yaml:2: Spark" in e and "dcc" in e for e in rep.errors), rep.errors


def test_python_content_is_an_error(tmp_path):
    char, lib = make(tmp_path, V2_FILES, GUIDE_FILES)
    (char / "guide.py").write_text("x = 1\n", encoding="utf-8")
    rep = validate(char, library_dirs=[lib])
    assert errors_matching(rep, "Python content (guide.py)")


def test_size_limits(tmp_path):
    big = V2_FILES["two.yaml"] + "".join(f"- para: '{'x' * 200}'\n" for _ in range(220))
    rep, _, _ = run(tmp_path, v2={**V2_FILES, "two.yaml": big})
    assert any(w.startswith("v2/two.yaml") and "40 KB" in w for w in rep.warnings)


def test_cli_exit_codes(tmp_path, capsys):
    char, lib = make(tmp_path, V2_FILES, GUIDE_FILES)
    assert cli(["validate", str(char), "--library", str(lib)]) == 0
    (char / "v2" / "two.yaml").write_text("- glossaryy\n", encoding="utf-8")
    assert cli(["validate", str(char), "--library", str(lib)]) == 1
    assert "unknown block type 'glossaryy'" in capsys.readouterr().out


# ---------------------------------------------------------------- character.yaml fields
def test_character_markdown_fields(tmp_path):
    ch_text = CHARACTER.replace('ac: {value: 18, sub: "16 without shield"}',
                                'ac: {value: 18, sub: "**16** without shield"}\nclass_line: "Cleric & *Life*"')
    v2 = {**V2_FILES, "_doc.yaml": "sections: [p1.yaml, one.yaml, two.yaml]\n", "p1.yaml": "- page_one\n"}
    rep, char, lib = run(tmp_path, v2=v2, character=ch_text)
    assert rep.ok, rep.errors
    with story.recording(build=False) as rec:
        build_documents(char, tmp_path / "out", docs=["v2"], library_dirs=[lib], log=lambda *a: None)
    sub = rec["v2"]["story"][1]["frags"]
    assert [f["text"] for f in sub[:3]] == ["Level 4 Cleric & ", "Life", " · · background ·"]
    assert sub[1]["attrs"]["italic"] and not sub[0]["attrs"]["italic"]
    assert '"text": "16"' in story.dumps(rec)


def test_character_plain_fields_are_escaped_and_strict(tmp_path):
    rep, _, _ = run(tmp_path, character=CHARACTER.replace("name: Test Person", "name: Tess & Co"))
    assert rep.ok, rep.errors
    rep, _, _ = run(tmp_path / "b", character=CHARACTER.replace("name: Test Person", "name: Tess <b>Co</b>"))
    assert any(e.startswith("character.yaml:1: name") for e in rep.errors), rep.errors
    rep, _, _ = run(tmp_path / "c", character=CHARACTER.replace('sub: "16 without shield"', 'sub: "<b>16</b>"'))
    assert any(e.startswith("character.yaml:8: ac.sub") and "markup tag" in e for e in rep.errors), rep.errors


def test_field_helpers_refuse_unlisted_paths(tmp_path):
    char, lib = make(tmp_path, V2_FILES, GUIDE_FILES)
    ch = Character(char, library_dirs=[lib])
    with pytest.raises(KeyError):
        ch.field_md("x", "faction")
    with pytest.raises(KeyError):
        ch.field_plain("x", "class_line")
    assert set(MARKDOWN_FIELDS).isdisjoint(PLAIN_FIELDS)


def test_field_values_patterns():
    d = {"skill_proficiencies": {"Medicine": "Hermit"}, "extra_skills": [{"name": "Instinct", "note": "x"}],
         "spellcasting": {"spells": [{"name": "A", "source": "B"}, {"name": "C"}]}}
    assert field_values(d, "skill_proficiencies.*") == [("skill_proficiencies.Medicine", "Hermit")]
    assert field_values(d, "skill_proficiencies (names)") == [("skill_proficiencies key 'Medicine'", "Medicine")]
    assert field_values(d, "extra_skills[].note") == [("extra_skills[0].note", "x")]
    assert field_values(d, "spellcasting.spells[].source") == [("spellcasting.spells[0].source", "B")]
    assert field_values(d, "class_line") == []


# ---------------------------------------------------------------- Elias
# Not in SRD 5.2.1: book content for the private layer (Phase 2b). Until then validate warns about
# exactly these names.
ELIAS_UNRESOLVED = [("species", "Aasimar"), ("background", "Hermit"), ("feat", "Healer"), ("feat", "War Caster"),
                    ("spell", "Toll the Dead"), ("spell", "Word of Radiance")]
UNRESOLVED_RE = re.compile(r"character\.yaml:\d+: (\w+) '(.+)' isn't in the rules data \(.*\): unresolved$")
# ... and, since Phase 3a, the two book entries his build names by rules_id
ELIAS_UNRESOLVED_BUILD = [("species", "phb-2024:species:aasimar"), ("background", "phb-2024:background:hermit")]
BUILD_RE = re.compile(r"character\.yaml:\d+: build\.(\w+) '(.+)' isn't in the rules data: unresolved$")


def test_elias_validates_clean(content_1b):
    """No errors; the only warnings are the six expected unresolved names and the two unresolved
    build rules_ids: no more, no fewer, no other warnings."""
    a = yaml_build_args(content_1b)
    rep = validate(a["folder"], library_dirs=a["library_dirs"], campaign_dirs=a["campaign_dirs"])
    assert rep.errors == [], rep.lines()
    names = [UNRESOLVED_RE.match(w) for w in rep.warnings]
    build = [BUILD_RE.match(w) for w in rep.warnings]
    assert all(a or b for a, b in zip(names, build)), rep.lines()
    assert [(m.group(1), m.group(2)) for m in names if m] == ELIAS_UNRESOLVED
    assert [(m.group(1), m.group(2)) for m in build if m] == ELIAS_UNRESOLVED_BUILD
    assert (content_1b / "characters" / ELIAS_SLUG / "v2").is_dir()


def test_elias_validates_with_zero_unresolved_names_with_the_private_and_campaign_layers(content_1b, private_rules):
    """With dnd-app-resources/private/rules/ (the six book entries) and the Sallow campaign's
    rules/ layer, every rules name in Elias's character.yaml resolves."""
    a = yaml_build_args(content_1b)
    rep = validate(a["folder"], library_dirs=a["library_dirs"], campaign_dirs=a["campaign_dirs"],
                   private_rules=[private_rules])
    assert rep.errors == [] and rep.warnings == [], rep.lines()


def test_elias_cli_exits_0_with_the_warnings(content_1b, capsys):
    from dnd_doc_builder.cli import main
    a = yaml_build_args(content_1b)
    args = (["validate", str(a["folder"])] + [x for d in a["library_dirs"] for x in ("--library", str(d))]
            + [x for d in a["campaign_dirs"] for x in ("--campaigns", str(d))])
    assert main(args) == 0
    assert "0 error(s), 8 warning(s)" in capsys.readouterr().out


def test_a_private_layer_resolves_a_name(tmp_path):
    """A rules entry in a private layer (or the character's rules/ folder) resolves the name."""
    from dnd_doc_builder.content_yaml import dump
    folder = tmp_path / "c"
    folder.mkdir()
    (folder / "character.yaml").write_text(
        "name: X\nclasses: [{class: Cleric, level: 1, hit_die: 8}]\nspecies: Fenling\n"
        "abilities: {str: 10, dex: 10, con: 10, int: 10, wis: 10, cha: 10}\nac: {value: 10}\n", encoding="utf-8")
    rep = validate(folder)
    names_only = ["character.yaml:2: class 'Cleric' has no rules_id: add build.class (the names-only form still "
                  "builds; the resolver needs build)",
                  "character.yaml:3: species 'Fenling' has no rules_id: add build.species (the names-only form "
                  "still builds; the resolver needs build)"]
    assert rep.warnings == ["character.yaml:3: species 'Fenling' isn't in the rules data (srd-5.2.1): unresolved"] + names_only
    priv = tmp_path / "private"
    priv.mkdir()
    (priv / "fenling.yaml").write_text(dump({"id": "fenling", "kind": "species", "name": "Fenling",
                                             "source": "homebrew-sallow", "ref": "notes", "verified": "memory",
                                             "size": ["Small"], "speed": 30}), encoding="utf-8")
    rep = validate(folder, private_rules=[priv])
    assert rep.errors == [] and rep.warnings == names_only, rep.lines()
