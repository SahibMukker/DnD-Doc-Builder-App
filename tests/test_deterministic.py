"""Two package builds of the same data are byte-identical (ReportLab invariant mode; pypdf's fill
is deterministic). The second build runs in the same process as the first, so this also catches
state leaking from one build into the next."""
import pytest

from conftest import EDITED_SHEET, ELIAS_DOCS, yaml_build_args
from dnd_doc_builder.render import build_documents

pytestmark = pytest.mark.slow


@pytest.fixture(scope="session")
def second_yaml_build(resources, content_1b, yaml_build, tmp_path_factory):
    out = tmp_path_factory.mktemp("yaml_out_2")
    a = yaml_build_args(content_1b)
    build_documents(a["folder"], out, library_dirs=a["library_dirs"], campaign_dirs=a["campaign_dirs"],
                    template=resources / EDITED_SHEET, log=lambda *x: None)
    return out


@pytest.mark.parametrize("doc", list(ELIAS_DOCS))
def test_two_builds_byte_identical(doc, yaml_build, second_yaml_build):
    a = (yaml_build / ELIAS_DOCS[doc]).read_bytes()
    b = (second_yaml_build / ELIAS_DOCS[doc]).read_bytes()
    assert a == b, f"{doc}: builds differ ({len(a)} vs {len(b)} bytes)"
