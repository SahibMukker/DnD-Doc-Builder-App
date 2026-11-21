"""tools/check_private: the phb-2024 stubs' structured fields against the 2024 Player's Handbook.
The helper tests use invented strings; the book tests skip without the PDF (private/books/) and
assert only outcomes (verified states, pages, counts), never the book's wording."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tools.check_private.run import canon, heading_score, norm, ocr_number, vocab  # noqa: E402


def test_ocr_fixes():
    assert ocr_number("l0 feet") == "10 feet" and ocr_number("I hour") == "1 hour" and ocr_number("2O GP") == "20 GP"
    assert ocr_number("Light") == "Light"                      # letters inside words stay
    assert norm("Duration: nstantaneous") == "Duration: Instantaneous" and norm("Range:60 feet") == "Range: 60 feet"


def test_heading_score_keeps_first_letter_and_length():
    assert heading_score("Lxcrv", "Lucky") > heading_score("Mxcrv", "Lucky")
    assert heading_score("Wn Cxsrnn", "War Caster") > 0.55 > heading_score("Zq", "War Caster")


def test_canon_maps_to_the_rules_vocabulary():
    v = vocab([("Quarterstaff", "quarterstaff"), ("Herbalism Kit", "herbalism-kit")])
    assert canon("Quarterstafl", v) == "quarterstaff" and canon("Herbalism Ki t", v) == "herbalism-kit"
    assert canon("Spyglass", v) == "Spyglass"                  # unknown: kept as is (a reported difference)


@pytest.mark.slow
def test_every_phb_2024_stub_reaches_verified_book(phb_2024, private_rules, resources):
    """The check finds every phb-2024 stub in the book and every structured field matches (one
    field confirmed by eye where the OCR text layer is misread); 2014 stubs stay memory."""
    from dnd_doc_builder.content_yaml import load
    from tools.check_private.run import run
    out = []
    assert run(resources, write=False, log=out.append) == 0, out
    report = "\n".join(out)
    assert report.count("-> verified: book") == 6, report
    for p in (private_rules / "phb-2024").rglob("*.yaml"):
        if not p.name.startswith("_"):
            e = load(p).data
            assert e["verified"] == "book" and e["page"] > 3, p.name
    for p in private_rules.rglob("*.yaml"):
        if "phb-2024" not in p.parts and not p.name.startswith("_"):
            assert load(p).data["verified"] == "memory", p.name
