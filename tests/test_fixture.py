"""The invented fixture character (tests/fixtures/): runs without the resources folder.

tests/fixtures/ holds a made-up character (Tess Example, a "Warden" of an invented class), a
made-up library (spells, features, a guide section for include blocks) and a campaign. Nothing in
it is rules content. Its v2 and guide use every block type; their stories are committed as
snapshots (tests/fixtures/snapshots/), at level 4 and shifted to level 7 (where a min_level
feature and a `when` table row appear). Rewrite them with `python -m pytest --update-snapshots`.
"""
from __future__ import annotations

import re

import shutil
from pathlib import Path

import pytest
import yaml

import snapshots
import story
from dnd_doc_builder import blocks as B
from dnd_doc_builder.content_yaml import canonical_text, load, load_data
from dnd_doc_builder.render import build_documents
from dnd_doc_builder.validate import validate

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TESS = FIXTURES / "characters" / "tess-example"
LIB, CAMPAIGNS = FIXTURES / "library", FIXTURES / "campaigns"
SNAPSHOTS = FIXTURES / "snapshots"


def record(folder, out):
    with story.recording(build=False) as rec:
        build_documents(folder, out, docs=["v2", "guide"], library_dirs=[LIB], campaign_dirs=[CAMPAIGNS], log=lambda *a: None)
    return rec


def shifted(tmp_path, level=7, wis=2):
    """Tess at another level, with Wisdom changed (copied to a temp folder)."""
    dst = tmp_path / "tess-example"
    shutil.copytree(TESS, dst)
    d = load_data(TESS / "character.yaml")
    d["classes"][0]["level"] = level
    d["abilities"]["wis"] += wis
    (dst / "character.yaml").write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return dst


# The fixture's rules names are invented, so none is in the rules data (Phase 2a): validate warns
# about exactly these, and nothing else.
FIXTURE_UNRESOLVED = [("class", "Warden"), ("subclass", "Lantern Path"), ("species", "Fenling"),
                      ("background", "Ferryhand"), ("spell", "Spark"), ("spell", "Glimmer"), ("spell", "Mend"),
                      ("spell", "Steady Light"), ("spell", "Lantern Ward")]


FIXTURE_UNRESOLVED_BUILD = [("class", "fixture:class:warden"), ("subclass", "fixture:subclass:lantern-path"),
                            ("species", "fixture:species:fenling"), ("background", "fixture:background:ferryhand")]


def test_fixture_validates_clean():
    rep = validate(TESS, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS])
    assert rep.errors == [], rep.lines()
    names = [re.match(r"character\.yaml:\d+: (\w+) '(.+)' isn't in the rules data \(.*\): unresolved$", w) for w in rep.warnings]
    build = [re.match(r"character\.yaml:\d+: build\.(\w+) '(.+)' isn't in the rules data: unresolved$", w) for w in rep.warnings]
    assert all(a or b for a, b in zip(names, build)), rep.lines()   # no other kind of warning
    assert [(m.group(1), m.group(2)) for m in names if m] == FIXTURE_UNRESOLVED
    assert [(m.group(1), m.group(2)) for m in build if m] == FIXTURE_UNRESOLVED_BUILD


def test_fixture_validates_with_zero_warnings_with_its_rules_layer():
    """tests/fixtures/rules/ (source `fixture`, a private-style layer) resolves all 9 names."""
    rep = validate(TESS, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS], private_rules=[FIXTURES / "rules"])
    assert rep.errors == [] and rep.warnings == [], rep.lines()


def test_fixture_cards_have_rules_ids():
    """The fixture's feature cards carry rules_id (metadata, never printed: the story snapshots
    above are unchanged by it)."""
    cards = load_data(LIB / "features" / "warden.yaml")["features"]
    assert all(c["rules_id"].startswith("fixture:") for c in cards)


def test_fixture_files_are_canonical():
    files = sorted(FIXTURES.rglob("*.yaml"))
    assert len(files) > 15
    bad = [str(p.relative_to(FIXTURES)) for p in files if (lambda t: t[0] != t[1])(canonical_text(p))]
    assert not bad, "run: dnd-doc-builder format tests/fixtures\n" + "\n".join(bad)


def _block_names(items, kinds, out):
    for item in items:
        name = item if isinstance(item, str) else next(iter(item))
        out.add(name)
        body = None if isinstance(item, str) else item[name]
        if isinstance(body, dict):
            for key in ("content", "left", "right"):
                if isinstance(body.get(key), list):
                    _block_names(body[key], kinds, out)
            if name == "include":
                sec = load_data(LIB / "guide" / f"{body['name']}.yaml")
                _block_names([b for b in sec["blocks"] if not ({"slot"} == set(b) or "if_slot" in b)], kinds, out)
                for b in sec["blocks"]:
                    if "if_slot" in b:
                        _block_names(b["then"], kinds, out)
                for v in body.get("slots", {}).values():
                    if isinstance(v, list) and v and isinstance(v[0], dict):
                        _block_names(v, kinds, out)


@pytest.mark.parametrize("doc, kinds", [("v2", B.V2_BLOCKS), ("guide", B.GUIDE_BLOCKS)])
def test_fixture_uses_every_block_type(doc, kinds):
    used = set()
    for p in sorted((TESS / doc).glob("*.yaml")):
        if p.name != "_doc.yaml":
            _block_names(load(p).data, kinds, used)
    assert set(kinds) - used == set(), f"{doc}: block types the fixture doesn't use"


def test_fixture_story_matches_snapshot(update_snapshots, tmp_path):
    rec = record(TESS, tmp_path)
    d = snapshots.compare(SNAPSHOTS / "tess-level4.json", rec, update_snapshots)
    assert d == [], "\n".join(d)


def test_fixture_shifted_story_matches_snapshot(update_snapshots, tmp_path):
    rec = record(shifted(tmp_path), tmp_path / "out")
    text = story.dumps(rec)
    assert "light reaches 40 ft" in text          # the Deep Lantern feature card (min_level 6)
    assert "Lantern light to 40 ft" in text       # the library section's `when: warden_level >= 5` row
    d = snapshots.compare(SNAPSHOTS / "tess-level7.json", rec, update_snapshots)
    assert d == [], "\n".join(d)


def test_fixture_level4_hides_later_content(tmp_path):
    text = story.dumps(record(TESS, tmp_path))
    assert "light reaches 40 ft" not in text and "Lantern light to 40 ft" not in text


@pytest.mark.slow
def test_fixture_builds_pdfs(tmp_path):
    written = build_documents(TESS, tmp_path, docs=["v2", "guide"], library_dirs=[LIB], campaign_dirs=[CAMPAIGNS],
                              log=lambda *a: None)
    assert set(written) == {"v2", "guide"}
    for p in written.values():
        assert p.stat().st_size > 5000
