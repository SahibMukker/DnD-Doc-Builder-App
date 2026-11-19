"""The package never runs code from content: no exec / eval / compile, no dynamic imports, no
pickle, no unsafe YAML loading, no subprocesses anywhere in src/. (Templates are evaluated by
common.safe_eval, a whitelist over the parsed expression tree.)

Python content (v2.py, guide.py) in a character folder is refused with an error that points to
the converter."""
import re
from pathlib import Path

import pytest

from dnd_doc_builder.render import PythonContentError, build_documents

SRC = Path(__file__).resolve().parents[1] / "src"

FORBIDDEN = [
    (r"\bexec\s*\(", "exec("),
    (r"(?<![\w.])eval\s*\(", "eval("),                 # safe_eval( and .eval_template( are fine
    (r"(?<![\w.])compile\s*\(", "compile("),           # re.compile( is fine
    (r"__import__", "__import__"),
    (r"\bimportlib\b", "importlib"),
    (r"\brunpy\b", "runpy"),
    (r"\bpickle\b|\bcPickle\b|\bshelve\b|\bmarshal\b", "pickle / shelve / marshal"),
    (r"\bsubprocess\b|\bos\.system\b|\bos\.popen\b", "subprocess / os.system"),
    (r"\byaml\.(?:load|load_all|unsafe_load|full_load)\s*\(", "a non-safe yaml.load("),
    (r"\byaml\.(?:Loader|UnsafeLoader|FullLoader)\b", "a non-safe YAML loader"),
]


def _code_lines(path):
    """Lines of a source file with comments and docstring-only lines dropped."""
    out, in_doc = [], False
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        quotes = stripped.count('"""')
        if in_doc:
            if quotes:
                in_doc = False
            continue
        if stripped.startswith('"""'):
            in_doc = quotes == 1
            continue
        out.append((n, line.split("#", 1)[0] if "#" in line and not re.search(r"['\"].*#.*['\"]", line) else line))
    return out


def test_src_has_no_code_execution():
    files = sorted(SRC.rglob("*.py"))
    assert len(files) > 10
    hits = []
    for f in files:
        for n, line in _code_lines(f):
            for pat, what in FORBIDDEN:
                if re.search(pat, line):
                    hits.append(f"{f.relative_to(SRC)}:{n}: {what}: {line.strip()}")
    assert not hits, "\n".join(hits)


def test_the_scan_finds_what_it_looks_for(tmp_path):
    """The patterns themselves catch the forbidden calls (and pass the allowed look-alikes)."""
    bad = ["exec(x)", "eval(x)", "compile(x, 'f', 'exec')", "__import__('os')", "import importlib",
           "import runpy", "import pickle", "import subprocess", "yaml.load(s)", "yaml.unsafe_load(s)",
           "yaml.Loader", "os.system('x')"]
    ok = ["re.compile(r'x')", "safe_eval(x, ns)", "ch.eval_template(x)", "yaml.safe_load(s)", "yaml.SafeLoader"]
    for line in bad:
        assert any(re.search(p, line) for p, _ in FORBIDDEN), line
    for line in ok:
        assert not any(re.search(p, line) for p, _ in FORBIDDEN), line


@pytest.mark.parametrize("name", ["v2.py", "guide.py", "guide_2.py"])
def test_python_content_is_refused(tmp_path, name):
    (tmp_path / "character.yaml").write_text(
        "name: X\nclasses: [{class: Cleric, level: 1, hit_die: 8}]\n"
        "abilities: {str: 10, dex: 10, con: 10, int: 10, wis: 10, cha: 10}\nac: {value: 10}\n", encoding="utf-8")
    (tmp_path / name).write_text("print('this must never run')\n", encoding="utf-8")
    with pytest.raises(PythonContentError, match=r"tools/convert_1b"):
        build_documents(tmp_path, tmp_path / "out", log=lambda *a: None)
    assert not (tmp_path / "out").exists()
