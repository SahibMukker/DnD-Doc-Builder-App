"""check_math honours {{const(N)}}: the renderer logs each one it prints (a sidecar next to the PDF)
and check_math skips exactly those occurrences; a plain number in the same document is still a
mention. Wren (invented) at level 5: her spell save DC is 15, so "DC 10" is a mention unless marked."""
from __future__ import annotations

import pytest

import json

from dnd_doc_builder.check_math import check_math
from dnd_doc_builder.common import Character
from dnd_doc_builder.content_yaml import dump
from dnd_doc_builder.render import consts_sidecar
from dnd_doc_builder.rules.loader import load_rules
from test_base_layouts import CAMPAIGNS, LIB, RULES, build, make_wren


def test_a_const_number_passes_and_a_plain_one_is_still_flagged(tmp_path):
    rules = load_rules(private=[RULES])
    folder = make_wren(tmp_path, rules, 5)
    (folder / "guide" / "slots" / "tips.yaml").write_bytes(dump([
        {"para": "Taking damage forces a Constitution save at DC {{const(10)}} or half the damage."},
        {"para": "A shove needs a DC 10 Strength check here."}]).encode("utf-8"))
    out = build(folder, tmp_path / "out", docs=["guide"])
    pdf = out["guide"]
    side = json.loads(consts_sidecar(pdf).read_text(encoding="utf-8"))["consts"]
    assert [(x["value"], x["before"].endswith("save at DC ")) for x in side] == [("10", True)]
    ch = Character(folder, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS])
    _, scanned = check_math(ch, tmp_path / "out")
    hits = [h for hits in scanned.values() for h in hits if (h.label, h.value) == ("DC", "10")]
    assert len(hits) == 1 and "shove" in hits[0].context


@pytest.mark.slow
def test_no_const_no_sidecar(tmp_path):
    rules = load_rules(private=[RULES])
    folder = make_wren(tmp_path, rules, 5)
    out = build(folder, tmp_path / "out", docs=["v2"])
    assert not consts_sidecar(out["v2"]).exists()


@pytest.mark.slow
def test_a_const_right_after_another_template_still_matches(tmp_path):
    rules = load_rules(private=[RULES])
    folder = make_wren(tmp_path, rules, 5)
    (folder / "guide" / "slots" / "tips.yaml").write_bytes(dump([
        {"para": "You make a Constitution save ({{sgn(save.con)}}) against DC {{const(10)}} or half the damage."}]
    ).encode("utf-8"))
    build(folder, tmp_path / "out", docs=["guide"])
    ch = Character(folder, library_dirs=[LIB], campaign_dirs=[CAMPAIGNS])
    _, scanned = check_math(ch, tmp_path / "out")
    assert not [h for hits in scanned.values() for h in hits if (h.label, h.value) == ("DC", "10")]
