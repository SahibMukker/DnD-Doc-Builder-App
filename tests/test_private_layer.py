"""The private rules layer (dnd-app-resources/private/rules/) and the Sallow campaign's homebrew
rules (content-1b/campaigns/sallow/rules/). Both are read by path and never copied: these tests
check ids, kinds, sources and verified states only (no entry text), and skip without them."""
from __future__ import annotations

from dnd_doc_builder.rules.check import validate_rules
from dnd_doc_builder.rules.loader import load_rules

PRIVATE_ENTRIES = {
    ("species", "aasimar"): "phb-2024", ("background", "hermit"): "phb-2024", ("feat", "healer"): "phb-2024",
    ("feat", "war-caster"): "phb-2024", ("spell", "toll-the-dead"): "phb-2024",
    ("spell", "word-of-radiance"): "phb-2024", ("species", "variant-human"): "phb-2014",
    ("background", "outlander"): "phb-2014", ("background", "haunted-one"): "vrgr",
    ("subclass", "drakewarden"): "ftod", ("spell", "frostbite"): "xge"}     # Frostbite: 3c step 4
# 3c step 7: checked against the printed books (page_basis: printed, checked_by)
CHECKED_IN_PRINT = {("subclass", "drakewarden"), ("background", "haunted-one"), ("spell", "frostbite")}


def test_the_private_layer_has_exactly_the_eleven_stubs(private_rules):
    rules = load_rules(private=[private_rules])
    got = {k: x.entry.source for k, x in rules.entries.items() if x.layer.name == "private"}
    assert got == PRIVATE_ENTRIES
    for k, x in rules.entries.items():
        if x.layer.name == "private":
            e = x.entry
            assert e.verified in ("memory", "book") and not rules.sources[e.source].shippable, k
            if rules.edition(e) == "2014":                   # no 2014 PDF here: memory, or book once Sahib
                assert e.verified == ("book" if k in CHECKED_IN_PRINT else "memory"), k   # checked his copy
    assert rules.get("subclass", "drakewarden").parent == "ranger"


def test_every_layer_validates_with_its_cross_references(private_rules, content_1b):
    rep = validate_rules(private=[private_rules], campaign=content_1b / "campaigns" / "sallow")
    assert rep.ok, rep.lines()
    assert any(line.startswith("layer campaign") and "1 gear, 1 boon" in line for line in rep.info), rep.info


def test_the_sallow_campaign_layer(content_1b):
    rules = load_rules(campaign=content_1b / "campaigns" / "sallow")
    mark, compass = rules.get("boon", "defender-mark"), rules.get("gear", "defenders-compass")
    for e in (mark, compass):
        assert e.source == "homebrew-sallow" and e.page_list == [] and e.ref and e.verified == "document"   # 3c
    assert mark.uses.count == 1 and mark.uses.recharge == "long"
