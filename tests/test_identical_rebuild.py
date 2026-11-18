"""The identical-rebuild test: Elias rebuilt from his live data must match his approved level 4
PDFs on all four checks (page count, text, form fields, rendered pixels).

Baseline: built with the skill's scripts unchanged (see conftest.baseline_build). As the code
moves into the package, the package build is added here and must pass the same checks.
"""
import pytest

from conftest import ELIAS_DOCS
from pdf_compare import CHECKS, check_pixels


@pytest.mark.parametrize("check", list(CHECKS))
@pytest.mark.parametrize("doc", list(ELIAS_DOCS))
def test_baseline_matches_approved(doc, check, baseline_build, approved_dir, debug_dir):
    built = baseline_build / ELIAS_DOCS[doc]
    approved = approved_dir / ELIAS_DOCS[doc]
    if check == "pixels":
        problems = check_pixels(built, approved, debug_dir=debug_dir / doc)
    else:
        problems = CHECKS[check](built, approved)
    assert not problems, f"{doc} / {check}:\n" + "\n".join(problems)
