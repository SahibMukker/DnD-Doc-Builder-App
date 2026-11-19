"""YAML content: the safe loader, the block schema and the block renderer, on a made-up character
(no resources needed)."""
import textwrap

import pytest
from reportlab.platypus import PageBreak, Spacer

import story
from dnd_doc_builder import content_yaml, guide_lib, v2_lib
from dnd_doc_builder.common import Character, TemplateError
from dnd_doc_builder.content_yaml import ContentError
from dnd_doc_builder.markdown_lite import MarkdownError
from dnd_doc_builder.render import build_documents

CHARACTER = textwrap.dedent("""\
    name: Test Person
    short_name: Tess
    player: Pat
    classes:
      - {class: Cleric, subclass: Life Domain, level: 4, hit_die: 8}
    abilities: {str: 15, dex: 11, con: 17, int: 9, wis: 20, cha: 9}
    save_proficiencies: [wis, cha]
    ac: {value: 18, sub: "16 without shield"}
    spellcasting:
      ability: wis
      prepared_count: 1
      slots: {1: 4}
      cantrips:
        - {name: Spark}
      spells:
        - {name: Mend, level: 1}
    """)

LIBRARY_SPELLS = textwrap.dedent("""\
    spells:
    - name: Spark
      level: 0
      school: Evocation
      casting_time: Action
      range: 60 ft
      duration: Instantaneous
      components: V, S
      desc: A spark. Targets make a **DC {{dc}}** save.
    - name: Mend
      level: 1
      school: Abjuration
      casting_time: Action
      range: Touch
      duration: Instantaneous
      components: V
      desc: Heal **1d4 + your {{cast_name}} modifier** · no slot.
    """)

LIBRARY_FEATURES = textwrap.dedent("""\
    source: Made up
    features:
      - name: Glow
        src: Made up 1
        uses: "{{2 if cleric_level < 6 else 3}} uses"
        text: ["You glow **{{pb}}** ft.", "• and *shine*."]
        tip: Generic tip.
    """)

V2_DOC = "sections: [one.yaml, two.yaml]\n"
V2_ONE = textwrap.dedent("""\
    - bar: {title: Attacks & things, sub: "save vs your DC {{dc}}"}
    - table:
        widths: [0.5, 0.2, 0.3]
        header: [Attack, To hit, Notes]
        cols: [cell/b, cellc/b, small]
        rows:
          - [Sword, "+4", "Free · main weapon"]
          - [Bolt, "{{sgn(atk)}}", {text: "*special*", style: tiny}]
    - space: 4
    - callout: "**One slot** per turn."
    - callout:
        colour: green
        content:
          - subhead: Tess in one sentence
          - space: 2
          - para: {text: "A *calm* medic.", style: small}
    - table:
        widths: [0.3, 0.1, 0.6]
        header: [Resource, Max, Used]
        cols: [cell/b, cellbc/b, cell]
        rows:
          - [Slots, "{{slots[1]}}", {boxes: "{{slots[1]}}", key: 1stSlot}]
        align_top: false
    - field_row: {text: "**Aid on**:", fields: [{name: Aid, width: 0.55cw}]}
    - cond_page_break: 3.2in
    """)
V2_TWO = textwrap.dedent("""\
    - page_break
    - spell_strip
    - spell_cards: {notes: {Spark: "DC {{dc}}."}}
    - feature_cards:
        groups: [{heading: Mine, features: [Glow]}]
        tips: {Glow: "Glow **brightly**."}
        overrides: {Glow: {name: "Glow (made up)"}}
    - coins
    - two_cols:
        left: [{para: {text: Left, style: h3}}, {bullets: [a, b]}]
        right: [{bullets: [c]}]
    - stages: [[Start, "Born **here**."]]
    - glossary
    """)

GUIDE_DOC = textwrap.dedent("""\
    sections: [intro.yaml]
    cover: {title: Playing Tess, subtitle: A Guide, line: "Level {{level}} · D&D 2024 rules", colour: intro}
    title: "Playing Tess: Guide"
    author: "{{player}}"
    footer: Playing Tess  |  Guide
    """)
GUIDE_INTRO = textwrap.dedent("""\
    - section: {title: Introduction, sub: What this covers, colour: intro}
    - para: "AC {{ac}}, {{hp}} HP."
    - h3: The short version
    - callout: {text: "You heal.", title: Short, strong: true}
    - table:
        widths: [0.5, 0.5]
        header: [Stat, Value]
        rows: [[AC, "{{ac}}"], [HP, "{{hp}}"]]
        highlight_rows: [1]
    - bullets: ["**At the table:** read it."]
    - page_break
    - section: {number: 1, title: At a glance, sub: Now, colour: glance}
    - stat_tiles: {colour: glance, tiles: [[Armour Class, "{{ac}}", sword], [Hit Points, "{{hp}}", "{{hit_dice}} Hit Dice"]]}
    - numbered: [one, two]
    - checklist: [a diamond]
    - spell_table: {widths: [0.3, 0.5, 0.2], header: [Cantrip, What, Rating], rows: [[Spark, zap, "Core"], [Glow, light, "Good: fine"]]}
    - gap: 4
    - path_cards: {paths: [[A. One, first, desc], [B. Two, second, desc]], best: B. Two}
    - turn_flow: {colour: combat, questions: [["Ally down?", null]], actions: [[Heal, then attack]], otherwise: [Attack, swing]}
    - level_timeline: {colour: paths, rows: [{level: "4", title: Now, lines: [x], choice: chosen}, {level: "5", title: Next, hot: true}]}
    - callout: {content: [{bullets: {items: [q1, q2], style: small}}], title: Questions}
    - summary_table: [{label: "1. Glance", colour: glance, text: "AC {{ac}}"}]
    """)


def make(tmp_path, v2=None, guide=None):
    char = tmp_path / "char"
    lib = tmp_path / "lib"
    (lib / "features").mkdir(parents=True)
    (lib / "spells.yaml").write_text(LIBRARY_SPELLS, encoding="utf-8")
    (lib / "features" / "made-up.yaml").write_text(LIBRARY_FEATURES, encoding="utf-8")
    char.mkdir()
    (char / "character.yaml").write_text(CHARACTER, encoding="utf-8")
    for name, files in (("v2", v2), ("guide", guide)):
        if files:
            (char / name).mkdir()
            for fn, text in files.items():
                (char / name / fn).write_text(text, encoding="utf-8")
    return char, lib


V2_FILES = {"_doc.yaml": V2_DOC, "one.yaml": V2_ONE, "two.yaml": V2_TWO}
GUIDE_FILES = {"_doc.yaml": GUIDE_DOC, "intro.yaml": GUIDE_INTRO}


def build(tmp_path, v2=V2_FILES, guide=GUIDE_FILES, docs=("v2", "guide"), pdf=False):
    char, lib = make(tmp_path, v2, guide)
    with story.recording(build=pdf) as rec:
        written = build_documents(char, tmp_path / "out", docs=list(docs), library_dirs=[lib], log=lambda *a: None)
    return rec, written, char, lib


# ---------------------------------------------------------------- loader
def test_loader_refuses_aliases_anchors_merge_and_duplicates(tmp_path):
    for text, problem in [("a: &x 1\nb: *x\n", "anchors"), ("- *x\n", "aliases"),
                          ("a: {b: 1}\nc:\n  <<: {b: 2}\n", "merge keys"), ("a: 1\na: 2\n", "duplicate key")]:
        p = tmp_path / "f.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ContentError, match=problem):
            content_yaml.load(p)


def test_loader_size_cap_and_utf8(tmp_path):
    p = tmp_path / "big.yaml"
    p.write_text("x: '" + "a" * (256 * 1024) + "'\n", encoding="utf-8")
    with pytest.raises(ContentError, match="256"):
        content_yaml.load(p)
    q = tmp_path / "bad.yaml"
    q.write_bytes(b"x: \xff\n")
    with pytest.raises(ContentError, match="UTF-8"):
        content_yaml.load(q)


def test_loader_refuses_python_tags(tmp_path):
    p = tmp_path / "f.yaml"
    p.write_text("x: !!python/object/apply:os.system ['echo hi']\n", encoding="utf-8")
    with pytest.raises(ContentError):
        content_yaml.load(p)


def test_loader_item_lines(tmp_path):
    p = tmp_path / "f.yaml"
    p.write_text("# c\n- a\n\n- b: 1\n", encoding="utf-8")
    assert content_yaml.load(p).item_lines == [2, 4]


# ---------------------------------------------------------------- renderer
def test_builds_pdfs(tmp_path):
    rec, written, _, _ = build(tmp_path, pdf=True)
    assert set(rec) == {"v2", "guide"}
    for p in written.values():
        assert p.exists() and p.stat().st_size > 1000


def test_v2_blocks_match_direct_calls(tmp_path):
    rec, _, char, lib = build(tmp_path, docs=["v2"])
    ch = Character(char, library_dirs=[lib])
    L = v2_lib
    direct = [
        L.SectionBar("Attacks & things", "save vs your DC 15"),
        L.grid_table([[L.P("Attack", L.th), L.P("To hit", L.thc), L.P("Notes", L.th)],
                      [L.P("<b>Sword</b>", L.cell), L.P("<b>+4</b>", L.cellc), L.P("Free &middot; main weapon", L.small)],
                      [L.P("<b>Bolt</b>", L.cell), L.P("<b>+7</b>", L.cellc), L.P("<i>special</i>", L.tiny)]],
                     [0.5 * L.CW, 0.2 * L.CW, 0.3 * L.CW]),
        Spacer(1, 4),
        L.callout("<b>One slot</b> per turn."),
        L.callout([L.P("<font face='Head' size='11' color='#2E5A4C'>Tess in one sentence</font>", L.body), Spacer(1, 2),
                   L.P("A <i>calm</i> medic.", L.small)], bg=L.GREEN_L, border=L.GREEN),
        L.grid_table([[L.P("Resource", L.th), L.P("Max", L.thc), L.P("Used", L.th)],
                      [L.P("<b>Slots</b>", L.cell), L.P("<b>4</b>", L.cellbc), L.Boxes(4, "1stSlot", size=10, gap=3)]],
                     [0.3 * L.CW, 0.1 * L.CW, 0.6 * L.CW], align_top=False),
        L.field_row("<b>Aid on</b>:", [("Aid", 0.55 * L.CW, "")]),
        L.CondPageBreak(3.2 * L.inch),
        PageBreak(),
        L.spell_strip(ch),
    ]
    got = rec["v2"]["story"]
    assert story.diff(got[:len(direct)], story.story(direct)) == []
    text = story.dumps(got)
    assert "DC 15." in text and "Glow (made up)" in text and "3 uses" not in text and "2 uses" in text


def test_guide_blocks_render(tmp_path):
    rec, _, char, lib = build(tmp_path, docs=["guide"])
    g = rec["guide"]
    assert g["settings"] == {"footer": "Playing Tess  |  Guide", "title": "Playing Tess: Guide", "author": "Pat"}
    types = [f["type"] for f in g["story"]]
    assert types[:2] == ["Spacer", "GuardedParagraph"] and "NextPageTemplate" in types and "TurnFlow" in types
    assert "LevelTimeline" in types
    text = story.dumps(g)
    assert "AC 18, 35 HP." in text and "4d8 Hit Dice" in text and "Level 4 · D&D 2024 rules" in text


def test_library_text_is_markdown_in_yaml_builds(tmp_path):
    rec, _, _, _ = build(tmp_path, docs=["v2"])
    frags = [f for f in story.dumps(rec["v2"]).split("\n") if "DC 15" in f]
    assert frags, "library spell text was not rendered"


# ---------------------------------------------------------------- errors
def err(tmp_path, v2=None, guide=None, docs=("v2",)):
    v2 = dict(V2_FILES, **(v2 or {}))
    with pytest.raises((ContentError, TemplateError, MarkdownError)) as e:
        build(tmp_path, v2=v2, guide=dict(GUIDE_FILES, **(guide or {})), docs=docs)
    return str(e.value)


def test_unlisted_and_missing_sections(tmp_path):
    assert "not listed" in err(tmp_path / "a", v2={"three.yaml": "- space: 2\n"})
    assert "listed but missing" in err(tmp_path / "b", v2={"_doc.yaml": "sections: [one.yaml, two.yaml, gone.yaml]\n"})
    assert "not content files" in err(tmp_path / "c", v2={"x.py": "print(1)\n"})


def test_schema_error_names_file_line_and_block(tmp_path):
    msg = err(tmp_path, v2={"one.yaml": "- space: 2\n\n- table: {widths: [1], rows: [[4]]}\n"})
    assert msg.startswith("v2/one.yaml:3: block 2 (table):"), msg


def test_unknown_block_and_bad_shape(tmp_path):
    assert "unknown block type 'exec'" in err(tmp_path / "a", v2={"one.yaml": "- exec: os.system\n"})
    assert "exactly one type key" in err(tmp_path / "b", v2={"one.yaml": "- {para: x, space: 2}\n"})
    assert "needs fields" in err(tmp_path / "c", v2={"one.yaml": "- bar\n"})


def test_text_must_be_quoted_strings(tmp_path):
    assert "Input should be a valid string" in err(tmp_path, v2={"one.yaml": "- para: 18\n"})


def test_bad_markdown_and_template_errors_name_the_block(tmp_path):
    assert "v2/one.yaml:1: block 1" in err(tmp_path / "a", v2={"one.yaml": "- para: \"<b>x</b>\"\n"})
    assert "unknown name 'nope'" in err(tmp_path / "b", v2={"one.yaml": "- para: \"{{nope}}\"\n"})


def test_markdown_library_errors_name_the_file(tmp_path):
    char, lib = make(tmp_path, V2_FILES)
    (lib / "spells.yaml").write_text(LIBRARY_SPELLS.replace("A spark.", "A <b>spark</b>."), encoding="utf-8")
    with pytest.raises(MarkdownError, match="spells.yaml: Spark.desc"):
        build_documents(char, tmp_path / "out", docs=["v2"], library_dirs=[lib], log=lambda *a: None)


def test_section_title_safe_for_contents(tmp_path):
    bad = GUIDE_INTRO.replace("title: Introduction", "title: Tips & tricks")
    assert "can't contain" in err(tmp_path, guide={"intro.yaml": bad}, docs=("guide",))


def test_include_is_reserved(tmp_path):
    assert "reserved" in err(tmp_path, guide={"intro.yaml": "- include: {name: cleric}\n"}, docs=("guide",))


def test_guide_state_resets_between_builds(tmp_path):
    a, _, _, _ = build(tmp_path / "a", docs=["guide"])
    b, _, _, _ = build(tmp_path / "b", docs=["guide"])
    assert story.diff(a["guide"], b["guide"]) == []
