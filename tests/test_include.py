"""Include blocks.

Oracle (needs the resources folder): a small test guide that calls the skill library's aasimar,
cleric and life_domain sections from Python, against the same guide written with include blocks
(content-1b/library/guide/*.yaml), with the same slots: zero story diff. Run at Elias's numbers,
at the level-shifted ones, at every level 1-20, and with each Divine Order.

Unit tests (no resources): slot substitution, defaults, if_slot, errors.
"""
from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

import pytest
import yaml

import story
from conftest import ELIAS_SLUG
from dnd_doc_builder.content_yaml import ContentError, load_data
from test_level_shift import shift_character

# ---------------------------------------------------------------- the test guide, both ways
PY_GUIDE = '''\
from guide_lib import *  # noqa
import aasimar, cleric, life_domain
C = SECTION_COLOURS
story = cover("Include test", "Library sections", "one line", C["intro"]) + [NextPageTemplate("body"), PageBreak()]
{calls}
build_guide(story, OUT, footer="Footer", title="Include test", author="Tests")
'''
PY_DEFAULT = """\
story += aasimar.section(ch, C)
story += cleric.section(ch, C)
story += life_domain.section(ch, C)
"""
# `extra` holds only colour-independent blocks (para): Python builds the extra flowables before the
# section function runs, so an h3 / bullets / table there would take the PREVIOUS section's colour.
# An include block builds them in place, in the section's own colour (the intended result).
PY_CUSTOM = """\
story += aasimar.section(ch, C, number=5, intro="Custom <b>intro</b> for {0}.".format(ch.short),
                         ties=["<b>Tie</b> one", "Tie two"], which_to_use="Use <i>wings</i> to fly.",
                         extra=[para("Extra para.")])
story += cleric.section(ch, C, number=6, intro="Cleric intro.", order_note="An <b>order</b> note.",
                        extra=[para("Extra <b>para</b>."), para("More.")])
story += life_domain.section(ch, C, number=None, intro="Life intro.", extra=[])
"""
YAML_DEFAULT = """\
- include: aasimar
- include: {name: cleric}
- include: {name: life_domain, slots: {}}
"""
YAML_CUSTOM = """\
- include:
    name: aasimar
    slots:
      number: 5
      intro: "Custom **intro** for {{short}}."
      ties: ["**Tie** one", "Tie two"]
      which_to_use: "Use *wings* to fly."
      extra: [{para: "Extra para."}]
- include:
    name: cleric
    slots: {number: 6, intro: "Cleric intro.", order_note: "An **order** note.", extra: [{para: "Extra **para**."}, {para: "More."}]}
- include: {name: life_domain, slots: {number: null, intro: "Life intro.", extra: []}}
"""
GUIDE_DOC = {"sections": ["00-test.yaml"], "cover": {"title": "Include test", "subtitle": "Library sections",
                                                       "line": "one line", "colour": "intro"},
             "title": "Include test", "author": "Tests", "footer": "Footer"}


def variants(base: dict) -> dict[str, dict]:
    """Characters the oracle runs at: Elias, the level shift, every level 1-20 (shifted scores),
    and the other Divine Orders."""
    out = {"elias": base, "shifted": shift_character(base)}
    for lvl in range(1, 21):
        d = shift_character(base)
        d["classes"][0]["level"] = lvl
        out[f"level{lvl}"] = d
    t = shift_character(base)
    t["classes"][0]["order"] = "Thaumaturge"
    out["thaumaturge"] = t
    n = yaml.safe_load(yaml.safe_dump(base))
    n["classes"][0].pop("order", None)
    out["no_order"] = n
    return out


def _write_character(folder: Path, data: dict) -> Path:
    folder.mkdir(parents=True)
    (folder / "character.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return folder


def _record(folder, lib, camp, out):
    from dnd_doc_builder.render import build_documents
    with story.recording(build=False) as rec:
        build_documents(folder, out, docs=["guide"], library_dirs=[lib], campaign_dirs=[camp], log=lambda *a: None)
    return rec


def build_yaml(data: dict, kind: str, root: Path, content_1b: Path):
    ym = _write_character(root / "yaml" / ELIAS_SLUG, data)
    (ym / "guide").mkdir()
    (ym / "guide" / "_doc.yaml").write_text(yaml.safe_dump(GUIDE_DOC, sort_keys=False), encoding="utf-8")
    (ym / "guide" / "00-test.yaml").write_text(YAML_DEFAULT if kind == "default" else YAML_CUSTOM, encoding="utf-8")
    return _record(ym, content_1b / "library", content_1b / "campaigns", root / "out_yaml")


def build_python(data: dict, kind: str, root: Path, skill_workdir: Path):
    py = _write_character(root / "py" / ELIAS_SLUG, data)
    (py / "guide.py").write_text(PY_GUIDE.format(calls=PY_DEFAULT if kind == "default" else PY_CUSTOM), encoding="utf-8")
    return _record(py, skill_workdir / "library", skill_workdir / "campaigns", root / "out_py")


@pytest.fixture(scope="session")
def include_characters(content_1b):
    if not (content_1b / "library" / "guide").is_dir():
        pytest.skip("content-1b/library/guide not converted")
    return variants(load_data(content_1b / "characters" / ELIAS_SLUG / "character.yaml"))


@pytest.fixture(scope="session")
def include_yaml(include_characters, content_1b, tmp_path_factory):
    """{(kind, character name): recording} of the include test guide, from YAML."""
    root = tmp_path_factory.mktemp("include_yaml")
    return {(kind, name): build_yaml(data, kind, root / kind / name, content_1b)
            for kind in ("default", "custom") for name, data in include_characters.items()}


def _located(diffs, rec):
    spans = rec.spans.get("guide")
    return "\n".join("  " + story.locate(x.split(": ", 1)[0], spans) + ": " + x.split(": ", 1)[-1] for x in diffs)


@pytest.mark.parametrize("kind", ["default", "custom"])
def test_include_matches_python_sections(kind, include_characters, include_yaml, skill_workdir, tmp_path):
    failures = []
    for name, data in include_characters.items():
        py = build_python(data, kind, tmp_path / name, skill_workdir)
        ym = include_yaml[(kind, name)]
        d = story.diff(py["guide"], ym["guide"], limit=10)
        if d:
            failures.append(f"{name}:\n" + _located(d, ym))
    assert not failures, "include != Python section:\n" + "\n".join(failures)


FULL_SNAPSHOTS = ("elias", "shifted")      # kept whole; every variant also has a digest


def test_include_matches_snapshots(include_yaml, snapshot_dir, update_snapshots):
    """The include test guide from YAML, against content-1b/snapshots/: whole recordings for
    Elias and the shift, a sha256 digest for every variant."""
    import json

    import snapshots
    digests_path = snapshot_dir / "include-digests.json"
    digests = {f"{kind}/{name}": snapshots.digest(rec) for (kind, name), rec in include_yaml.items()}
    problems = []
    for (kind, name), rec in include_yaml.items():
        if name in FULL_SNAPSHOTS:
            problems += snapshots.compare(snapshot_dir / f"include-{kind}-{name}.json", rec, update_snapshots)
    if update_snapshots:
        digests_path.write_text(json.dumps(digests, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    else:
        if not digests_path.exists():
            pytest.fail(f"{digests_path} is missing (run: python -m pytest --update-snapshots)")
        saved = json.loads(digests_path.read_text(encoding="utf-8"))
        problems += [f"{k}: story differs from the snapshot digest" for k in sorted(set(saved) | set(digests))
                     if saved.get(k) != digests.get(k)]
    assert not problems, "\n".join(problems)


# ---------------------------------------------------------------- unit tests (no resources)
SECTION = """\
slots:
  number: 3
  intro: Default intro.
  notes: null
  extra: []
blocks:
- section: {number: {slot: number}, title: Test section, sub: "for {{short}}", colour: class}
- para: {slot: intro}
- if_slot: notes
  then:
  - h3: Notes
  - bullets: {slot: notes}
- table:
    widths: [0.5, 0.5]
    header: [Level, Bonus]
    rows:
    - {cells: ['1', '+2'], highlight: '{{level == 1}}'}
    - {cells: ['2', '+2'], when: '{{level >= 2}}', highlight: '{{level == 2}}'}
    - ['3', '+2']
- slot: extra
"""


def make_char(tmp_path: Path, guide: str, section: str = SECTION, level: int = 1) -> Path:
    char = tmp_path / "char"
    (char / "guide").mkdir(parents=True)
    (char / "character.yaml").write_text(textwrap.dedent(f"""\
        name: Test Person
        classes: [{{class: Cleric, level: {level}, hit_die: 8}}]
        abilities: {{str: 10, dex: 10, con: 10, int: 10, wis: 10, cha: 10}}
        ac: {{value: 10}}
        """), encoding="utf-8")
    lib = tmp_path / "lib" / "guide"
    lib.mkdir(parents=True)
    (lib / "testsec.yaml").write_text(section, encoding="utf-8")
    (char / "guide" / "_doc.yaml").write_text(yaml.safe_dump(GUIDE_DOC, sort_keys=False), encoding="utf-8")
    (char / "guide" / "00-test.yaml").write_text(guide, encoding="utf-8")
    return char


def render(tmp_path, guide, section=SECTION, level=1):
    from dnd_doc_builder.render import build_documents
    char = make_char(tmp_path, guide, section, level)
    with story.recording(build=False) as rec:
        build_documents(char, tmp_path / "out", docs=["guide"], library_dirs=[tmp_path / "lib"], log=lambda *a: None)
    return rec["guide"]["story"]


def texts(st):
    out = []

    def walk(v):
        if isinstance(v, dict):
            if "frags" in v:
                out.append("".join(f["text"] for f in v["frags"]))
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(st)
    return out


def test_defaults_and_short_form(tmp_path):
    t = texts(render(tmp_path, "- include: testsec\n"))
    assert "Default intro." in t and "Notes" not in t


def test_slots_fill_and_splice(tmp_path):
    st = render(tmp_path, '- include: {name: testsec, slots: {intro: "Mine.", notes: ["a **b**"], extra: [{para: "Tail."}]}}\n')
    t = texts(st)
    assert "Mine." in t and "Notes" in t and "a b" in t and t[-1] == "Tail."


def test_table_row_conditions(tmp_path):
    def table(level):
        st = render(tmp_path / str(level), "- include: testsec\n", level=level)
        return next(f for f in st if f["type"] == "Table" and texts(f["cells"][0][0])[:1] == ["Level"])

    def direct(rows, hl):
        """The same table from guide_lib.tbl with highlight_rows given directly."""
        from dnd_doc_builder import guide_lib
        guide_lib.reset_state()
        guide_lib.section(3, "x", "y", guide_lib.SECTION_COLOURS["class"])
        t = story.story(guide_lib.tbl([["Level", "Bonus"]] + rows, [0.5, 0.5], highlight_rows=hl))[0]
        guide_lib.reset_state()
        return t

    one, two = table(1), table(2)
    assert one == direct([["1", "+2"], ["3", "+2"]], (1,))                 # row 2 left out, row 1 highlighted
    assert two == direct([["1", "+2"], ["2", "+2"], ["3", "+2"]], (2,))    # all rows, row 2 highlighted


def test_unknown_slot_is_an_error(tmp_path):
    with pytest.raises(ContentError, match="has no slot"):
        render(tmp_path, "- include: {name: testsec, slots: {nope: 1}}\n")


def test_unknown_section_is_an_error(tmp_path):
    with pytest.raises(ContentError, match="no library guide section"):
        render(tmp_path, "- include: missing\n")


def test_bad_name_is_refused(tmp_path):
    with pytest.raises(ContentError, match="name"):
        render(tmp_path, "- include: ../../etc\n")


def test_condition_must_be_boolean(tmp_path):
    sec = SECTION.replace("highlight: '{{level == 1}}'", "highlight: '{{level}}'")
    with pytest.raises(ContentError, match="true or false"):
        render(tmp_path, "- include: testsec\n", section=sec)


def test_nested_include_is_refused(tmp_path):
    with pytest.raises(ContentError, match="can't include another"):
        render(tmp_path, '- include: {name: testsec, slots: {extra: [{include: testsec}]}}\n')


def test_slot_values_are_not_substituted_again(tmp_path):
    """A slot value is inserted as given: {slot: intro} inside it is not a reference, so the
    bullets block refuses it (bullet items are text)."""
    with pytest.raises(ContentError):
        render(tmp_path, '- include: {name: testsec, slots: {notes: [{slot: intro}]}}\n')


def test_if_slot_outside_a_block_list_is_refused(tmp_path):
    sec = SECTION.replace("- para: {slot: intro}", "- para: {if_slot: notes, then: x}")
    with pytest.raises(ContentError, match="if_slot"):
        render(tmp_path, "- include: testsec\n", section=sec)
