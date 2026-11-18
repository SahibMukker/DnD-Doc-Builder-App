"""Two package builds of the same data are byte-identical (ReportLab invariant mode; pypdf's fill
is deterministic). The second build runs in the same process as the first, so this also catches
state leaking from one build into the next."""
import pytest

from conftest import EDITED_SHEET, ELIAS_DOCS, LIVE_DATA
from dnd_doc_builder.render import build_documents


@pytest.fixture(scope="session")
def second_package_build(resources, skill_workdir, package_build, tmp_path_factory):
    out = tmp_path_factory.mktemp("package_out_2")
    build_documents(resources / LIVE_DATA, out, library_dirs=[skill_workdir / "library"],
                    campaign_dirs=[skill_workdir / "campaigns"], template=resources / EDITED_SHEET,
                    log=lambda *a: None)
    return out


@pytest.mark.parametrize("doc", list(ELIAS_DOCS))
def test_two_builds_byte_identical(doc, package_build, second_package_build):
    a = (package_build / ELIAS_DOCS[doc]).read_bytes()
    b = (second_package_build / ELIAS_DOCS[doc]).read_bytes()
    assert a == b, f"{doc}: builds differ ({len(a)} vs {len(b)} bytes)"
