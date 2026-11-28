"""Shared fixtures: the resources folder, the baseline build of Elias with the skill's unchanged
scripts, and builds of Elias from his YAML content (content-1b).

The resources folder (`dnd-app-resources`) is read by path only and never copied into the repo.
Set DND_RESOURCES to point somewhere else; the default is the repo's sibling folder. Tests that
need it skip when it's missing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
RESOURCES = Path(os.environ.get("DND_RESOURCES", REPO.parent / "dnd-app-resources")).resolve()

SKILL_ZIP = Path("01-skill/dnd-character-docs-skill.zip")
SKILL_ROOT = "dnd-character-docs"          # top folder inside the zip
LIVE_DATA = Path("02-elias-golden/live-data")
EDITED_SHEET = Path("02-elias-golden/edited_sheet.pdf")
APPROVED = Path("02-elias-golden/approved-level4-session2")
ELIAS_SLUG = "elias-lumeri"
# Phase 1b YAML content, written by tools/convert_1b (private, never committed).
CONTENT_1B = Path("content-1b")

ELIAS_DOCS = {
    "official": "Elias_Lumeri_Character_Sheet_Level4.pdf",
    "v2": "Elias_Lumeri_Character_Sheet_v2_Level4.pdf",
    "guide": "Playing_Elias_Life_Domain_Cleric_Guide_Level4.pdf",
}

# Character source files the skill's render.py reads from a character folder.
CHARACTER_FILE_GLOBS = ("character.yaml", "official.yaml", "v2*.py", "guide*.py")


def pytest_addoption(parser):
    parser.addoption("--update-snapshots", action="store_true",
                     help="rewrite the story snapshots (tests/snapshots.py) from the current build")


# ---------------------------------------------------------------- the Claude layer (Phase 3b)
# The default suite (quick and full) never reaches the network: outbound sockets are refused
# (loopback is allowed), generation runs in replay mode, and the ledger is a throwaway file.
# Tests marked `live` (real API calls, real money) run only when -m selects them: `pytest -m live`.
BLOCKED: list = []          # every outbound address the guard refused (tests/test_generation_client.py)


def live_selected(config) -> bool:
    expr = (config.getoption("markexpr") or "").replace("(", " ").replace(")", " ").split()
    return "live" in expr and not any(a == "not" and b == "live" for a, b in zip(expr, expr[1:]))


def _guard_sockets():
    import socket

    def local(address):
        host = address[0] if isinstance(address, tuple) else address
        return isinstance(host, str) and (host in ("localhost", "::1") or host.startswith("127."))

    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def connect(self, address):
        if self.family != getattr(socket, "AF_UNIX", None) and not local(address):
            BLOCKED.append(address)
            raise ConnectionRefusedError(f"network blocked in the default test suite: {address!r} (run pytest -m live)")
        return real_connect(self, address)

    def connect_ex(self, address):
        if self.family != getattr(socket, "AF_UNIX", None) and not local(address):
            BLOCKED.append(address)
            raise ConnectionRefusedError(f"network blocked in the default test suite: {address!r} (run pytest -m live)")
        return real_connect_ex(self, address)

    real_getaddrinfo = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):       # no DNS lookups either
        h = host.decode() if isinstance(host, bytes) else host
        if h is not None and not local((h,)) and h not in ("0.0.0.0", ""):
            BLOCKED.append(h)
            raise socket.gaierror(f"network blocked in the default test suite: no DNS lookup of {h!r} (run pytest -m live)")
        return real_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    socket.getaddrinfo = getaddrinfo


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    if not config.option.basetemp:          # 3c write guard: tmp_path is under .cache/ (gitignored)
        config.option.basetemp = str(REPO / ".cache" / "pytest-tmp")
    if live_selected(config):
        return
    _guard_sockets()
    os.environ["DND_GEN_MODE"] = "replay"
    import tempfile
    os.environ["DND_GEN_LEDGER"] = str(Path(tempfile.mkdtemp(prefix="dnd-ledger-")) / "api-ledger.jsonl")


def pytest_collection_modifyitems(config, items):
    if live_selected(config):
        return
    skip = pytest.mark.skip(reason="live API test: run with pytest -m live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def update_snapshots(request) -> bool:
    return request.config.getoption("--update-snapshots")


@pytest.fixture(scope="session")
def snapshot_dir(content_1b: Path) -> Path:
    """Elias's story snapshots (private text: in the resources folder, never in the repo)."""
    return content_1b / "snapshots"


@pytest.fixture(scope="session")
def resources() -> Path:
    needed = [SKILL_ZIP, LIVE_DATA, EDITED_SHEET, APPROVED]
    missing = [str(p) for p in needed if not (RESOURCES / p).exists()]
    if missing:
        pytest.skip(f"resources folder not available at {RESOURCES} (missing: {', '.join(missing)})")
    return RESOURCES


@pytest.fixture(scope="session")
def approved_dir(resources: Path) -> Path:
    return resources / APPROVED


@pytest.fixture(scope="session")
def debug_dir(tmp_path_factory) -> Path:
    """Where failing checks save diff images."""
    return tmp_path_factory.mktemp("debug")


@pytest.fixture(scope="session")
def skill_workdir(resources: Path, tmp_path_factory) -> Path:
    """The skill's layout, rebuilt in pytest's temp folder (outside the repo, deleted by pytest):

        <tmp>/dnd-character-docs/
          scripts/  library/  assets/  campaigns/      from the skill zip, unchanged
          characters/elias-lumeri/                     Elias's live data + his edited sheet

    The zip's own seed copy of Elias is replaced: the live data (session 2) is the source.
    """
    root = tmp_path_factory.mktemp("skill")
    with zipfile.ZipFile(resources / SKILL_ZIP) as z:
        z.extractall(root)
    skill = root / SKILL_ROOT
    char = skill / "characters" / ELIAS_SLUG
    shutil.rmtree(char)
    char.mkdir(parents=True)
    live = resources / LIVE_DATA
    for pattern in CHARACTER_FILE_GLOBS:
        for f in sorted(live.glob(pattern)):
            shutil.copy2(f, char / f.name)
    shutil.copy2(resources / EDITED_SHEET, char / "edited_sheet.pdf")
    return skill


@pytest.fixture(scope="session")
def baseline_build(skill_workdir: Path, tmp_path_factory) -> Path:
    """Build all three of Elias's documents with the skill's scripts exactly as shipped:
    `python scripts/render.py characters/elias-lumeri --out <dir>`."""
    out = tmp_path_factory.mktemp("baseline_out")
    cmd = [sys.executable, "-I", str(skill_workdir / "scripts" / "render.py"),
           str(skill_workdir / "characters" / ELIAS_SLUG), "--out", str(out)]
    r = subprocess.run(cmd, cwd=out, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(r.stdout)
    if r.returncode != 0:
        pytest.fail(f"render.py failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    for name in ELIAS_DOCS.values():
        assert (out / name).exists(), f"render.py did not write {name}; output:\n{r.stdout}"
    return out


def folder_snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    """relative path -> (size, mtime_ns) for every file under folder."""
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture(scope="session")
def content_1b(resources: Path) -> Path:
    """The converted content folder (characters/, library/, campaigns/); skip if not generated."""
    root = resources / CONTENT_1B
    if not (root / "characters" / ELIAS_SLUG / "character.yaml").exists():
        pytest.skip(f"{root} not generated (run: python -m tools.convert_1b.main --resources ... --out .../content-1b)")
    return root


@pytest.fixture(scope="session")
def private_rules(resources: Path) -> Path:
    """dnd-app-resources/private/rules/ (the private rules layer, read by path); skip without it."""
    root = resources / "private" / "rules"
    if not root.is_dir():
        pytest.skip(f"no private rules layer at {root}")
    return root


@pytest.fixture(scope="session")
def phb_2024(resources: Path) -> Path:
    """The 2024 Player's Handbook PDF in private/books/ (read by path, never copied); skip without it."""
    books = sorted((resources / "private" / "books").glob("*Player*Handbook*.pdf")) if (resources / "private" / "books").is_dir() else []
    if not books:
        pytest.skip("no 2024 Player's Handbook PDF in private/books/")
    pytest.importorskip("pdfplumber", reason="install the tools extra: python -m pip install -e .[tools]")
    return books[0]


SRD_PDF = Path("05-rules/SRD_CC_v5.2.1.pdf")


@pytest.fixture(scope="session")
def srd_pdf() -> Path:
    """The SRD 5.2.1 PDF (read by path) and the extractor's dependency (pdfplumber, the `tools`
    extra); skip without either."""
    path = RESOURCES / SRD_PDF
    if not path.exists():
        pytest.skip(f"SRD PDF not available at {path}")
    pytest.importorskip("pdfplumber", reason="install the tools extra: python -m pip install -e .[tools]")
    return path


def yaml_build_args(content_1b: Path):
    return dict(folder=content_1b / "characters" / ELIAS_SLUG, library_dirs=[content_1b / "library"],
                campaign_dirs=[content_1b / "campaigns"])


@pytest.fixture(scope="session")
def yaml_stories(content_1b: Path, tmp_path_factory) -> dict:
    """Elias's v2 / guide stories recorded from the YAML content (no PDFs written)."""
    from dnd_doc_builder.render import build_documents
    from story import recording

    a = yaml_build_args(content_1b)
    docs = [d for d in ("v2", "guide") if (a["folder"] / d).is_dir()]
    with recording(build=False) as rec:
        build_documents(a["folder"], tmp_path_factory.mktemp("yaml_story_out"), docs=docs,
                        library_dirs=a["library_dirs"], campaign_dirs=a["campaign_dirs"], log=lambda *x: None)
    return rec


@pytest.fixture(scope="session")
def yaml_build(resources: Path, content_1b: Path, tmp_path_factory) -> Path:
    """Build Elias from the converted YAML content (content-1b), nothing written there."""
    from dnd_doc_builder.render import build_documents

    a = yaml_build_args(content_1b)
    before = folder_snapshot(content_1b)
    out = tmp_path_factory.mktemp("yaml_out")
    build_documents(a["folder"], out, library_dirs=a["library_dirs"], campaign_dirs=a["campaign_dirs"],
                    template=resources / EDITED_SHEET, log=lambda *x: None)
    assert folder_snapshot(content_1b) == before, "the build changed files in content-1b"
    return out


BUILDERS = ("baseline_build", "yaml_build")
