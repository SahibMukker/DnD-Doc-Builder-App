"""The SRD extractor (tools/convert_srd/extract.py) and the verbatim checker's matching rules.

The known hard cases: Bless (p. 113), whose heading and first stat lines end the left column and
whose description starts the right one (a plain text dump puts the footer and Blindness/Deafness in
between); the Cleric Features table (p. 36) and the Armor table (p. 92), which span both columns.
Needs the SRD PDF (resources folder) and pdfplumber; skips without them."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.check_srd import statlines, verbatim  # noqa: E402
from tools.convert_srd import extract  # noqa: E402

BLESS_TEXT = ("You bless up to three creatures within range. Whenever a target makes an attack roll or a "
              "saving throw before the spell ends, the target adds 1d4 to the attack roll or save.")


def texts(n):
    return [ln["text"].strip() for ln in extract.page(n)["lines"]]


# ---------------------------------------------------------------- Bless
def test_bless_reads_in_order(srd_pdf):
    t = texts(113)
    i = t.index("Bless")
    assert t[i:i + 7] == [
        "Bless",
        "Level 1 Enchantment (Cleric, Paladin)",
        "Casting Time: Action",
        "Range: 30 feet",                                     # the end of the left column
        "Components: V, S, M (a Holy Symbol worth 5+ GP)",    # the top of the right column
        "Duration: Concentration, up to 1 minute",
        "You bless up to three creatures within range. When-",
    ]
    assert t.index("Blindness/Deafness") > t.index("above 1.") > i
    assert not any("System Reference Document" in x for x in t)


def test_bless_text_and_stat_lines_match(srd_pdf):
    hay = verbatim.haystack([113])
    assert verbatim.needle(BLESS_TEXT).search(hay)
    assert verbatim.needle("You can target one additional creature for each spell slot level above 1.").search(hay)
    assert statlines.pdf_spell_lines("Bless", [113]) == [
        "Level 1 Enchantment (Cleric, Paladin)", "Casting Time: Action", "Range: 30 feet",
        "Components: V, S, M (a Holy Symbol worth 5+ GP)", "Duration: Concentration, up to 1 minute"]


def test_verbatim_catches_a_changed_word(srd_pdf):
    hay = verbatim.haystack([113])
    assert not verbatim.needle(BLESS_TEXT.replace("1d4", "1d6")).search(hay)
    assert not verbatim.needle(BLESS_TEXT.replace("three", "four")).search(hay)


# ---------------------------------------------------------------- full-width tables
def test_cleric_features_table_spans_the_page(srd_pdf):
    d = extract.page(36)
    assert d["printed"] == 36
    full = [b for b in d["bands"] if b["kind"] == "full"]
    assert len(full) == 1
    (table,) = [t for t in d["tables"] if t["col"] == "F"]
    assert table["caption"] == "Cleric Features"
    rows = [r["cells"] for r in table["rows"]]
    assert rows[0][:6] == ["Level", "Proficiency Bonus", "Class Features", "Channel Divinity", "Cantrips", "Prepared Spells"]
    assert rows[1] == ["1", "+2", "Spellcasting, Divine Order", "—", "3", "4", "2"] + ["—"] * 8
    assert rows[5] == ["5", "+3", "Sear Undead", "2", "4", "9", "4", "3", "2"] + ["—"] * 6
    assert rows[20] == ["20", "+6", "Greater Divine Intervention", "4", "5", "22", "4", "3", "3", "3", "3", "2", "2", "1", "1"]
    # the columns above the table read left, then right; the table comes after both
    t = texts(36)
    assert t.index("in the Cleric Features table.") + 1 == t.index("As a Multiclass Character")
    assert t.index("Cleric Features") > t.index("Cleric Class Features")


def test_core_cleric_traits_is_a_column_table(srd_pdf):
    (traits,) = [t for t in extract.page(36)["tables"] if t["caption"] == "Core Cleric Traits"]
    assert traits["col"] == "L"
    rows = {r["cells"][0]: r["cells"][1] for r in traits["rows"]}
    assert rows["Skill Proficiencies"] == "Choose 2: History, Insight, Medicine, Persuasion, or Religion"
    assert rows["Starting Equipment"].endswith("Priest’s Pack, and 7 GP; or (B) 110 GP")


def test_armor_table(srd_pdf):
    (armor,) = [t for t in extract.page(92)["tables"] if t["caption"] == "Armor"]
    assert armor["col"] == "F"
    rows = [r["cells"] for r in armor["rows"]]
    assert ["Chain Mail", "16", "Str 13", "Disadvantage", "55 lb.", "75 GP"] in rows
    assert ["Plate Armor", "18", "Str 15", "Disadvantage", "65 lb.", "1,500 GP"] in rows
    assert ["Shield", "+2", "—", "—", "6 lb.", "10 GP"] in rows
    assert ["Heavy Armor (10 Minutes to Don and 5 Minutes to Doff)", "", "", "", "", ""] in rows


def test_spell_list_tables_stay_apart(srd_pdf):
    caps = [t["caption"] for t in extract.page(38)["tables"]]
    assert caps == ["Cantrips (Level 0 Cleric Spells)", "Level 1 Cleric Spells", "Level 2 Cleric Spells"]


# ---------------------------------------------------------------- matching rules (no PDF)
def test_line_joining_and_hyphens():
    assert verbatim.join_lines(["an extra 1d8 Ne-", "crotic damage."]) == "an extra 1d8 Necrotic damage."
    assert verbatim.join_lines(["a level 5–6", "slot"]) == "a level 5–6 slot"
    hay = verbatim.normalise(verbatim.join_lines(["poke fun at self-", "important figures"]))
    assert verbatim.needle("poke fun at self-important figures").search(hay)   # line-end compound
    assert not verbatim.needle("poke fun at selfimportant figures").search(verbatim.normalise("poke fun at self-important figures"))
    assert verbatim.needle("the creature’s “roll”").search(verbatim.normalise("the creature's \"roll\""))
    assert verbatim.plain("**Cantrips.** You know *three*") == "Cantrips. You know three"


# ---------------------------------------------------------------- every page (slow: extracts all 364)
@pytest.mark.slow
def test_printed_page_number_is_the_pdf_index_on_every_page(srd_pdf):
    """page_offset 0 in _dataset.yaml: an entry's `page` is both the PDF index and the printed page."""
    from dnd_doc_builder.content_yaml import load
    from dnd_doc_builder.rules.loader import DATA_DIR
    ds = load(DATA_DIR / "srd-5.2.1" / "_dataset.yaml").data
    assert ds["page_offset"] == 0 and ds["pdf_sha256"] == extract.sha256(srd_pdf)
    extract.extract(srd_pdf, log=lambda *a: None)
    off = [(n, extract.page(n)["printed"]) for n in range(1, ds["pdf_pages"] + 1)
           if extract.page(n)["printed"] != n - ds["page_offset"]]
    assert not off, off
