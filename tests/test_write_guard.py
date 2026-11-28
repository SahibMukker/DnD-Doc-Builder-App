"""Phase 3c: the write guard. Anything written from a real character's data (replays, packs, candidates,
generated text, builds) resolves under the repo's .cache/ or under that character's own folder in the
resources folder; anything else is refused before it is written. "Real" here is a copy of the invented
fixture character inside a stand-in resources folder (DND_RESOURCES), so nothing private is read."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from dnd_doc_builder.content_yaml import dump
from dnd_doc_builder.paths import CACHE_DIR, REPO_DIR, WriteRefused, guard_write, is_real_character

FIX = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def real(monkeypatch):
    """A stand-in resources folder holding a copy of the fixture character: the guard treats it as real.
    It sits in the system temp folder, outside the repo (tmp_path is under .cache/, which the guard allows)."""
    with tempfile.TemporaryDirectory(prefix="dnd-guard-") as d:
        res = Path(d) / "resources"
        folder = res / "content-1b" / "characters" / "tess-example"
        shutil.copytree(FIX / "characters" / "tess-example", folder)
        monkeypatch.setenv("DND_RESOURCES", str(res))
        yield folder


def test_the_guard_allows_cache_and_the_characters_own_folder(real):
    assert is_real_character(real)
    guard_write(CACHE_DIR / "builds" / "tess" / "x.pdf", real)
    guard_write(real / "guide" / "section.yaml", real)
    guard_write(REPO_DIR / "somewhere" / "x.pdf", FIX / "characters" / "tess-example")   # a fixture: not guarded


@pytest.mark.parametrize("where", [
    lambda real: REPO_DIR / "SERSstray" / "review.md",                 # the stray replay: inside the repo
    lambda real: CACHE_DIR / ".." / "escaped" / "review.md",            # .. out of .cache
    lambda real: real.parent / "another-character" / "character.yaml",  # another character's folder
    lambda real: Path(os.path.relpath(REPO_DIR / "rel-escape", Path.cwd())) / "x",   # a relative path
])
def test_the_guard_refuses_a_path_that_escapes(real, where):
    with pytest.raises(WriteRefused):
        guard_write(where(real), real)
    with pytest.raises(WriteRefused):
        guard_write(where(real), real=True)


def test_a_real_build_outside_cache_is_refused_before_writing(real):
    from dnd_doc_builder.render import build_documents
    out = REPO_DIR / "guard-escape-test"
    with pytest.raises(WriteRefused):
        build_documents(real, out, library_dirs=[FIX / "library"], campaign_dirs=[FIX / "campaigns"])
    assert not out.exists()


def test_a_real_import_outside_cache_is_refused_before_reading(real, tmp_path):
    from dnd_doc_builder.generation import client as C
    from dnd_doc_builder.importer.run import run_import
    out = REPO_DIR / "guard-escape-import"
    plan = {"slug": "tess-example", "campaign": "hollow", "rules": "2024", "out": str(out),
            "files": [{"path": "content-1b/characters/tess-example/character.yaml", "pages": {4: [1]}}]}
    (tmp_path / "plan.yaml").write_bytes(dump(plan).encode("utf-8"))
    with pytest.raises(WriteRefused):
        run_import("tess-example", tmp_path / "plan.yaml", C.Client("characters import", mode="replay"),
                   log=lambda *a: None)
    assert not out.exists()


def _untracked() -> set[str]:
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=REPO_DIR, capture_output=True,
                       text=True, check=True)
    return {line[3:] for line in r.stdout.splitlines() if line.startswith("??")}


@pytest.mark.slow
def test_the_importer_and_guide_tests_leave_nothing_untracked():
    if shutil.which("git") is None or not (REPO_DIR / ".git").exists():
        pytest.skip("no git checkout")
    before = _untracked()
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        f"--basetemp={CACHE_DIR / 'pytest-tmp-nested'}",     # not the outer run's basetemp
                        "tests/test_import.py", "tests/test_generation_guide.py"],
                       cwd=REPO_DIR, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:]
    assert _untracked() - before == set()
