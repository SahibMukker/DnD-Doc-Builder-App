"""The identical-rebuild test: Elias rebuilt from his data must match his approved level 4
PDFs on all four checks (page count, text, form fields, rendered pixels).

Two builders, both required to pass:
  baseline_build  the skill's scripts exactly as shipped (the reference the engine came from)
  yaml_build      the dnd_doc_builder package, from Elias's YAML content (content-1b)
"""
import pytest

from conftest import BUILDERS, ELIAS_DOCS
from pdf_compare import CHECKS, check_pixels

pytestmark = pytest.mark.slow


@pytest.mark.parametrize("check", list(CHECKS))
@pytest.mark.parametrize("doc", list(ELIAS_DOCS))
@pytest.mark.parametrize("builder", BUILDERS)
def test_rebuild_matches_approved(builder, doc, check, request, approved_dir, debug_dir):
    built = request.getfixturevalue(builder) / ELIAS_DOCS[doc]
    approved = approved_dir / ELIAS_DOCS[doc]
    if check == "pixels":
        problems = check_pixels(built, approved, debug_dir=debug_dir / builder / doc)
    else:
        problems = CHECKS[check](built, approved)
    assert not problems, f"{builder} / {doc} / {check}:\n" + "\n".join(problems)
