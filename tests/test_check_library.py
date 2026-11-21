"""`dnd-doc-builder check-library`: library spell / feature cards vs the SRD entries they name.
The synthetic cards below have made-up text; only their names and mechanical fields matter."""
import hashlib

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump
from dnd_doc_builder.rules.check import check_library

BLESS = {"name": "Bless", "level": 1, "school": "Enchantment", "casting_time": "Action", "range": "30 ft",
         "duration": "Up to 1 minute", "components": "V, S, M", "concentration": True, "desc": "x"}


def library(tmp_path, spells=(), features=None):
    lib = tmp_path / "lib"
    (lib / "features").mkdir(parents=True)
    (lib / "spells.yaml").write_text(dump({"spells": list(spells)}), encoding="utf-8")
    if features:
        (lib / "features" / "cleric.yaml").write_text(dump(features), encoding="utf-8")
    return lib


def test_matching_cards_and_display_forms(tmp_path):
    hw = {"name": "Healing Word", "level": 1, "school": "Abjuration", "casting_time": "Bonus action",
          "range": "60 ft", "duration": "Instantaneous", "components": "V", "desc": "x"}
    dp = {"name": "Detect Poison and Disease", "level": 1, "school": "Divination", "casting_time": "Action",
          "range": "Self", "duration": "Up to 10 minutes", "components": "V, S, M", "concentration": True,
          "ritual": True, "desc": "x"}
    out = check_library(library(tmp_path, [BLESS, hw, dp]))
    assert [l.split(": ")[-1] for l in out[:3]] == ["matches"] * 3, out
    assert out[-1].startswith("3 card(s) checked against the rules data, 0 difference(s)")


def test_differences_are_reported(tmp_path):
    wrong = {**BLESS, "level": 2, "range": "60 ft", "concentration": False, "components": "V, S"}
    out = check_library(library(tmp_path, [wrong, {"name": "Made-up Spell", "level": 1}]))
    assert "level: library 2, srd-5.2.1 1" in out[0] and "range: library '60 feet', srd-5.2.1 '30 feet'" in out[0]
    assert "concentration: library False, srd-5.2.1 True" in out[0] and "components: library 'vs'" in out[0]
    assert out[1] == "spells.yaml: spell 'Made-up Spell': no spell with this name in the rules data; not checked"
    assert out[-1].startswith("1 card(s) checked against the rules data, 4 difference(s)")


def test_feature_cards(tmp_path):
    feats = {"source": "Cleric", "features": [
        {"name": "Sear Undead", "src": "Cleric 6", "text": "x"},
        {"name": "Divine Order: Protector", "src": "Cleric 1", "text": "x"},
        {"name": "Channel Divinity", "src": "Cleric 2", "min_level": 3, "text": "x"}]}
    out = check_library(library(tmp_path, features=feats))
    assert "feature sear-undead (level 5): level: library 6 (src 'Cleric 6'), srd-5.2.1 5" in out[0]
    assert out[1].endswith("feature divine-order (level 1): matches")
    assert "min_level: library 3, srd-5.2.1 level 2" in out[2]


def test_elias_library(content_1b, capsys):
    lib = content_1b / "library"
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in lib.rglob("*.yaml")}
    assert main(["check-library", str(lib)]) == 0
    out = capsys.readouterr().out
    assert ("spells.yaml: spell 'Detect Poison and Disease' -> srd-5.2.1:detect-poison-and-disease (p. 123): "
            "range: library 'self (30 feet)', srd-5.2.1 'self'") in out
    assert "24 card(s) checked against the rules data, 1 difference(s)" in out
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in lib.rglob("*.yaml")} == before   # unchanged
