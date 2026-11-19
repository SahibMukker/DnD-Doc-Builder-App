"""The story recorder (tests/story.py): what it captures, that it is deterministic, and that its
diff points at the difference."""
import json

import pytest
from reportlab.platypus import Paragraph, Spacer

import story
from dnd_doc_builder import guide_lib, v2_lib


def rec(items):
    return story.story(items)


# ---------------------------------------------------------------- synthetic
def test_entities_and_characters_record_equal():
    a = rec([Paragraph("a &middot; b &amp; c", v2_lib.body)])
    b = rec([Paragraph("a · b & c", v2_lib.body)])
    assert story.diff(a, b) == []


def test_bold_markup_is_recorded():
    a = rec([Paragraph("<b>bold</b> plain", v2_lib.body)])
    b = rec([Paragraph("bold plain", v2_lib.body)])
    d = story.diff(a, b)
    assert d and d[0].startswith("[0].frags")


def test_style_difference_is_recorded():
    d = story.diff(rec([Paragraph("x", v2_lib.cellc)]), rec([Paragraph("x", v2_lib.cellbc)]))
    assert any(".style." in line for line in d)


def test_line_breaks_stay_separate():
    r = rec([Paragraph("x<br/>y", v2_lib.body)])
    assert [f["text"] for f in r[0]["frags"]] == ["x", "", "y"]


def test_table_cells_widths_and_styles():
    t1 = v2_lib.grid_table([[v2_lib.P("A", v2_lib.th)], [v2_lib.P("b", v2_lib.cell)]], [100])
    t2 = v2_lib.grid_table([[v2_lib.P("A", v2_lib.th)], [v2_lib.P("b", v2_lib.cell)]], [101])
    t3 = v2_lib.grid_table([[v2_lib.P("A", v2_lib.th)], [v2_lib.P("b", v2_lib.cell)]], [100], pad=2)
    assert story.diff(rec([t1]), rec([t1])) == []
    assert any("colWidths" in line for line in story.diff(rec([t1]), rec([t2])))
    assert any("cellStyles" in line for line in story.diff(rec([t1]), rec([t3])))


def test_custom_flowable_attributes():
    a = rec([v2_lib.SectionBar("Attacks", "sub"), v2_lib.Boxes(3, "X")])
    b = rec([v2_lib.SectionBar("Attacks", "other"), v2_lib.Boxes(3, "X")])
    assert story.diff(a, b) == ["[0].sub: \"sub\" != \"other\""]


def test_guide_box_records_its_colour():
    with guide_lib.build_state():
        guide_lib.section(1, "T", "s", guide_lib.SECTION_COLOURS["combat"])
        r = rec(guide_lib.checklist(["one"]))
    box = r[0]["cells"][0][0]
    assert box["type"] == "Box" and box["snapshot_colour"]["colour"][0] == pytest.approx(0x8A / 255)


def test_guide_state_is_per_build():
    """Story helpers need a build state; one build's section colour never reaches another."""
    with pytest.raises(RuntimeError, match="build_state"):
        guide_lib.h3("outside a build")
    with guide_lib.build_state():
        guide_lib.section(1, "T", "s", guide_lib.SECTION_COLOURS["combat"])
        with guide_lib.build_state() as inner:
            assert inner.color == guide_lib.State().color
        assert guide_lib.h3("x").style.textColor == guide_lib.SECTION_COLOURS["combat"]


def test_length_difference_names_the_extra_item():
    d = story.diff(rec([Spacer(1, 2)]), rec([Spacer(1, 2), Paragraph("extra", v2_lib.body)]))
    assert d == ["<root>: length 1 != 2; first extra on the right: Paragraph 'extra'"] or \
        d == [": length 1 != 2; first extra on the right: Paragraph 'extra'"]


def test_recording_is_json():
    r = rec([v2_lib.callout("x"), Spacer(1, 3)])
    assert json.loads(story.dumps({"story": r})) == {"story": r}


# ---------------------------------------------------------------- Elias
def test_yaml_recording_is_deterministic(content_1b, yaml_stories, tmp_path):
    """Recording the YAML build twice in one process gives the same story (no state leaks)."""
    from conftest import yaml_build_args
    from dnd_doc_builder.render import build_documents

    a = yaml_build_args(content_1b)
    with story.recording(build=False) as again:
        build_documents(a["folder"], tmp_path, docs=["v2", "guide"], library_dirs=a["library_dirs"],
                        campaign_dirs=a["campaign_dirs"], log=lambda *x: None)
    for doc in ("v2", "guide"):
        assert story.diff(yaml_stories[doc], again[doc]) == []
        assert len(again[doc]["story"]) > 50


# ---------------------------------------------------------------- YAML content vs its snapshot
def test_yaml_stories_match_snapshot(yaml_stories, snapshot_dir, update_snapshots):
    """Elias's v2 and guide from YAML, against content-1b/snapshots/elias-level4.json."""
    import snapshots
    d = snapshots.compare(snapshot_dir / "elias-level4.json", yaml_stories, update_snapshots)
    assert d == [], "story differs from the snapshot:\n" + "\n".join(d)
