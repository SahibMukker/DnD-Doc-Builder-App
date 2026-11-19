"""Tests of the comparator itself: it must pass a PDF against itself and catch a real difference.

Without the second test, a comparator that silently passes everything would make the
identical-rebuild test meaningless.
"""
import pytest

from conftest import APPROVED, ELIAS_DOCS
from pdf_compare import CHECKS

pytestmark = pytest.mark.slow      # renders every page of the PDFs

# An earlier draft of the same three documents (before the session 2 corrections).
DRAFT = APPROVED.parent / "archive" / "compass-draft-nov16"


@pytest.mark.parametrize("doc", list(ELIAS_DOCS))
def test_approved_matches_itself(doc, approved_dir):
    p = approved_dir / ELIAS_DOCS[doc]
    for name, check in CHECKS.items():
        assert check(p, p) == [], f"{doc} / {name} fails against itself"


@pytest.mark.parametrize("doc", list(ELIAS_DOCS))
def test_comparator_catches_the_draft(doc, approved_dir, resources):
    draft = resources / DRAFT / ELIAS_DOCS[doc]
    if not draft.exists():
        pytest.skip(f"no draft copy at {draft}")
    approved = approved_dir / ELIAS_DOCS[doc]
    failed = {name for name, check in CHECKS.items() if check(draft, approved)}
    assert failed, f"{doc}: no check tells the Nov 16 draft apart from the approved version"
    # The pixel check is the required one: it must catch any visible change on its own.
    assert "pixels" in failed, f"{doc}: text/fields differ ({failed}) but the pixel check passed"
