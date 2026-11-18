"""check_math: derived numbers, and stale DC / spell attack mentions found with pypdf."""
from types import SimpleNamespace

from conftest import ELIAS_DOCS, LIVE_DATA
from dnd_doc_builder import check_math
from dnd_doc_builder.common import Character


def test_flags_only_numbers_that_differ():
    ch = SimpleNamespace(dc=15, atk=7)
    text = "Spell save DC 13, spell attack +5. Now DC 15 and Spell attack +7."
    hits = check_math.mentions_to_review(ch, text)
    assert [(h.label, h.value) for h in hits] == [("DC", "13"), ("spell attack", "+5")]
    assert "Spell save DC 13" in hits[0].context


def test_elias_approved_pdfs(resources, skill_workdir, approved_dir):
    ch = Character(resources / LIVE_DATA, library_dirs=[skill_workdir / "library"],
                   campaign_dirs=[skill_workdir / "campaigns"])
    lines, scanned = check_math.check_math(ch, approved_dir)
    assert "Spellcasting (Wisdom): DC 15 = 8 + 2 + 5;  attack +7" in lines
    assert not any(line.startswith("  !!") for line in lines), lines
    assert set(scanned) == set(ELIAS_DOCS.values())
    found = {name: {(h.label, h.value) for h in hits} for name, hits in scanned.items()}
    assert all(v != "15" for hits in found.values() for _, v in hits), "the current DC must not be flagged"
    # The official sheet's text is in form fields: grapple DC 12 and Necrotic Shroud DC 9.
    assert {("DC", "12"), ("DC", "9")} <= found[ELIAS_DOCS["official"]]
    assert ("DC", "9") in found[ELIAS_DOCS["v2"]]
    assert ("DC", "16") in found[ELIAS_DOCS["guide"]]   # the level 5 projection
