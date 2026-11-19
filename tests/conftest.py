"""Shared fixtures: the resources folder, and the baseline build of Elias with the skill's
unchanged scripts.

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
# Phase 1b YAML content, written by tools/convert_1b (generated, never committed).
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
def package_build(resources: Path, skill_workdir: Path, tmp_path_factory) -> Path:
    """Build Elias with the package, reading his live data in place (nothing copied, nothing
    written there). The rules library and the Sallow campaign still come from the skill zip
    (they're not SRD-clean, so they never enter the repo)."""
    from dnd_doc_builder.render import build_documents

    live = resources / LIVE_DATA
    before = folder_snapshot(live)
    out = tmp_path_factory.mktemp("package_out")
    written = build_documents(live, out, library_dirs=[skill_workdir / "library"],
                              campaign_dirs=[skill_workdir / "campaigns"],
                              template=resources / EDITED_SHEET)
    assert folder_snapshot(live) == before, "the build changed files in the live-data folder"
    assert {d: p.name for d, p in written.items()} == ELIAS_DOCS
    return out


@pytest.fixture(scope="session")
def oracle_stories(resources: Path, skill_workdir: Path, tmp_path_factory) -> dict:
    """The oracle for the YAML content path: Elias's v2 and guide stories recorded from his
    Python content (live data + the skill's library), regenerated every run (Elias's text is
    private, so no snapshot is committed). No PDFs are written."""
    from dnd_doc_builder.render import build_documents
    from story import recording

    out = tmp_path_factory.mktemp("oracle_out")
    with recording(build=False) as rec:
        build_documents(resources / LIVE_DATA, out, docs=["v2", "guide"],
                        library_dirs=[skill_workdir / "library"],
                        campaign_dirs=[skill_workdir / "campaigns"], log=lambda *a: None)
    assert set(rec) == {"v2", "guide"}
    return rec


@pytest.fixture(scope="session")
def content_1b(resources: Path) -> Path:
    """The converted content folder (characters/, library/, campaigns/); skip if not generated."""
    root = resources / CONTENT_1B
    if not (root / "characters" / ELIAS_SLUG / "character.yaml").exists():
        pytest.skip(f"{root} not generated (run: python -m tools.convert_1b.main --resources ... --out .../content-1b)")
    return root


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


BUILDERS = ("baseline_build", "package_build", "yaml_build")
