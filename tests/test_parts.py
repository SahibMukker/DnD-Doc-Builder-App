"""Multi-part guide / v2 files: the first file's own loader block runs its parts; the engine runs
only the first file and checks that every part next to it is named in it.

Synthetic folders test the rules. Elias's real files test that splitting and merging don't
change the output: his guide merged into one file, and his v2 split into parts with a loader
tail, must both still match the approved PDFs on all four checks.
"""
import ast
import shutil
import textwrap

import pytest

from conftest import ELIAS_DOCS, LIVE_DATA
from dnd_doc_builder.parts import MissingPartError, mentions, part_files, validate_parts
from dnd_doc_builder.render import build_documents
from pdf_compare import CHECKS

MINIMAL_CHARACTER = textwrap.dedent("""\
    name: Test Person
    classes:
      - {class: Cleric, level: 1, hit_die: 8}
    abilities: {str: 10, dex: 10, con: 10, int: 10, wis: 10, cha: 10}
    """)


def loader_tail(parts):
    """The loader block a multi-part first file ends with (same shape as Elias's guide.py)."""
    names = ", ".join(f'"{p}"' for p in parts)
    return textwrap.dedent(f"""\

        import os as _os
        for _part in ({names},):
            with open(_os.path.join(_os.path.dirname(__file__), _part), encoding="utf-8") as _f:
                exec(compile(_f.read(), _part, "exec"))
        """)


def write(folder, files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


# ---------------------------------------------------------------- rules (synthetic folders)
def test_part_files_numeric_order(tmp_path):
    write(tmp_path, {n: "" for n in ("guide.py", "guide_10.py", "guide_2.py", "guide_3.py",
                                     "guide_x.py", "my_guide_2.py", "v2_2.py")})
    assert [p.name for p in part_files(tmp_path / "guide.py")] == ["guide_2.py", "guide_3.py", "guide_10.py"]
    assert [p.name for p in part_files(tmp_path / "v2.py")] == ["v2_2.py"]


def test_mentions_whole_names_only():
    assert mentions('for _part in ("guide_2.py", "guide_3.py"):', "guide_2.py")
    assert not mentions('("guide_22.py",)', "guide_2.py")
    assert not mentions('("my_guide_2.py",)', "guide_2.py")


def test_no_parts_is_valid(tmp_path):
    write(tmp_path, {"guide.py": "x = 1\n"})
    assert validate_parts(tmp_path / "guide.py") == []


def test_good_split_is_valid(tmp_path):
    write(tmp_path, {"guide.py": "x = 1\n" + loader_tail(["guide_2.py", "guide_3.py"]),
                     "guide_2.py": "", "guide_3.py": ""})
    assert [p.name for p in validate_parts(tmp_path / "guide.py")] == ["guide_2.py", "guide_3.py"]


def test_tail_missing_a_part_fails(tmp_path):
    write(tmp_path, {"v2.py": "x = 1\n" + loader_tail(["v2_2.py"]), "v2_2.py": "", "v2_3.py": ""})
    with pytest.raises(MissingPartError, match=r"v2\.py doesn't load v2_3\.py"):
        validate_parts(tmp_path / "v2.py")


def test_build_runs_each_part_once(tmp_path):
    """The tail runs the parts; the engine must not run them again."""
    folder = write(tmp_path / "char", {
        "character.yaml": MINIMAL_CHARACTER,
        "guide.py": "RUNS = ['guide.py']\n" + loader_tail(["guide_2.py", "guide_3.py"]),
        "guide_2.py": "RUNS.append('guide_2.py')\n",
        "guide_3.py": "RUNS.append('guide_3.py')\nopen(OUT, 'w').write(','.join(RUNS))\n",
    })
    out = build_documents(folder, tmp_path / "out", docs=["guide"], log=lambda *a: None)["guide"]
    assert out.read_text() == "guide.py,guide_2.py,guide_3.py"


def test_build_fails_on_missing_part(tmp_path):
    folder = write(tmp_path / "char", {
        "character.yaml": MINIMAL_CHARACTER,
        "guide.py": "open(OUT, 'w').write('built')\n",   # no tail, but a part exists
        "guide_2.py": "",
    })
    with pytest.raises(MissingPartError, match=r"guide_2\.py"):
        build_documents(folder, tmp_path / "out", docs=["guide"], log=lambda *a: None)
    assert not (tmp_path / "out").exists() or not any((tmp_path / "out").iterdir())


# ---------------------------------------------------------------- Elias's real files
def split_source(text, n):
    """Split a Python file into n pieces at top-level statement boundaries, roughly equal size."""
    lines = text.splitlines(keepends=True)
    starts = [node.lineno - 1 for node in ast.parse(text).body]
    total = len(text)
    cuts, pos, offsets = [], 0, []
    for ln in lines:
        offsets.append(pos)
        pos += len(ln)
    for k in range(1, n):
        target = total * k / n
        cut = min(starts, key=lambda s: abs(offsets[s] - target))
        cuts.append(cut)
    assert len(set(cuts)) == n - 1 and all(c > 0 for c in cuts), "couldn't find distinct split points"
    bounds = [0] + sorted(cuts) + [len(lines)]
    return ["".join(lines[a:b]) for a, b in zip(bounds, bounds[1:])]


@pytest.fixture
def elias_folder(resources, tmp_path):
    """A temp character folder with Elias's character.yaml (content files added per test)."""
    folder = tmp_path / "elias"
    folder.mkdir()
    shutil.copy2(resources / LIVE_DATA / "character.yaml", folder)
    return folder


def build_one(folder, doc, skill_workdir, out):
    return build_documents(folder, out, docs=[doc], library_dirs=[skill_workdir / "library"],
                           campaign_dirs=[skill_workdir / "campaigns"], log=lambda *a: None)[doc]


def assert_identical(built, approved):
    for name, check in CHECKS.items():
        problems = check(built, approved)
        assert not problems, f"{built.name} / {name}:\n" + "\n".join(problems)


@pytest.mark.filterwarnings("ignore::dnd_doc_builder.limits.CharacterFileSizeWarning")  # merged on purpose
def test_elias_guide_merged_into_one_file(resources, elias_folder, skill_workdir, approved_dir, tmp_path):
    live = resources / LIVE_DATA
    first = (live / "guide.py").read_text(encoding="utf-8")
    cut = first.rindex("import os as _os")
    tail = first[cut:]
    assert mentions(tail, "guide_2.py") and mentions(tail, "guide_3.py"), "guide.py's loader block moved"
    merged = first[:cut] + "".join("\n" + (live / p).read_text(encoding="utf-8") for p in ("guide_2.py", "guide_3.py"))
    write(elias_folder, {"guide.py": merged})
    built = build_one(elias_folder, "guide", skill_workdir, tmp_path / "out")
    assert_identical(built, approved_dir / ELIAS_DOCS["guide"])


def test_elias_v2_split_with_loader_tail(resources, elias_folder, skill_workdir, approved_dir, tmp_path):
    pieces = split_source((resources / LIVE_DATA / "v2.py").read_text(encoding="utf-8"), 3)
    names = ["v2_2.py", "v2_3.py"]
    write(elias_folder, {"v2.py": pieces[0] + loader_tail(names), names[0]: pieces[1], names[1]: pieces[2]})
    built = build_one(elias_folder, "v2", skill_workdir, tmp_path / "out")
    assert_identical(built, approved_dir / ELIAS_DOCS["v2"])


def test_elias_v2_split_with_part_missing_from_tail(resources, elias_folder, skill_workdir, tmp_path):
    pieces = split_source((resources / LIVE_DATA / "v2.py").read_text(encoding="utf-8"), 3)
    write(elias_folder, {"v2.py": pieces[0] + loader_tail(["v2_2.py"]), "v2_2.py": pieces[1], "v2_3.py": pieces[2]})
    with pytest.raises(MissingPartError, match=r"v2_3\.py"):
        build_one(elias_folder, "v2", skill_workdir, tmp_path / "out")
