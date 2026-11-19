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
    guide_lib.reset_state()
    guide_lib.section(1, "T", "s", guide_lib.SECTION_COLOURS["combat"])
    r = rec(guide_lib.checklist(["one"]))
    box = r[0]["cells"][0][0]
    assert box["type"] == "Box" and box["snapshot_colour"]["colour"][0] == pytest.approx(0x8A / 255)
    guide_lib.reset_state()


def test_length_difference_names_the_extra_item():
    d = story.diff(rec([Spacer(1, 2)]), rec([Spacer(1, 2), Paragraph("extra", v2_lib.body)]))
    assert d == ["<root>: length 1 != 2; first extra on the right: Paragraph 'extra'"] or \
        d == [": length 1 != 2; first extra on the right: Paragraph 'extra'"]


def test_recording_is_json():
    r = rec([v2_lib.callout("x"), Spacer(1, 3)])
    assert json.loads(story.dumps({"story": r})) == {"story": r}


# ---------------------------------------------------------------- Elias (oracle)
@pytest.mark.parametrize("doc", ["v2", "guide"])
def test_oracle_recording_is_deterministic(doc, resources, skill_workdir, oracle_stories, tmp_path):
    """Recording the Python path twice in one process gives the same story (no state leaks)."""
    from conftest import LIVE_DATA
    from dnd_doc_builder.render import build_documents

    with story.recording(build=False) as again:
        build_documents(resources / LIVE_DATA, tmp_path, docs=[doc], library_dirs=[skill_workdir / "library"],
                        campaign_dirs=[skill_workdir / "campaigns"], log=lambda *a: None)
    assert story.diff(oracle_stories[doc], again[doc]) == []
    assert len(oracle_stories[doc]["story"]) > 50


# ---------------------------------------------------------------- YAML content vs the oracle
@pytest.mark.parametrize("doc", ["v2", "guide"])
def test_yaml_story_matches_oracle(doc, oracle_stories, yaml_stories):
    """Zero story diff: the YAML content builds exactly what the Python content builds."""
    if doc not in yaml_stories:
        pytest.skip(f"{doc} is not converted to YAML yet")
    d = story.diff(oracle_stories[doc], yaml_stories[doc])
    assert d == [], "story differs (oracle != yaml):\n" + "\n".join(d)


# ---------------------------------------------------------------- YAML content vs its snapshot
def test_yaml_stories_match_snapshot(yaml_stories, snapshot_dir, update_snapshots):
    """Elias's v2 and guide from YAML, against content-1b/snapshots/elias-level4.json."""
    import snapshots
    d = snapshots.compare(snapshot_dir / "elias-level4.json", yaml_stories, update_snapshots)
    assert d == [], "story differs from the snapshot:\n" + "\n".join(d)
