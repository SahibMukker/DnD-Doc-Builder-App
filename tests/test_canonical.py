"""The canonical YAML writer (content_yaml.dump), the committed JSON Schema, and that every
content-1b file is canonical (load -> dump is byte-identical)."""
from __future__ import annotations

from pathlib import Path

import pytest

from dnd_doc_builder.cli import main as cli
from dnd_doc_builder.content_yaml import ContentError, canonical_text, dump, format_tree, load
from dnd_doc_builder.schema import schema_text

REPO = Path(__file__).resolve().parents[1]


def test_quoting_rule():
    text = dump({"a": "plain text", "b": "+4", "c": "No", "d": "18", "e": "a: b", "f": "it's", "g": "",
                 "h": "**bold**", "i": "{{dc}}", "j": "line 1\nline 2", "k": 3, "l": None, "m": True})
    assert text == ("a: plain text\nb: '+4'\nc: 'No'\nd: '18'\ne: 'a: b'\nf: it's\ng: ''\nh: '**bold**'\n"
                    "i: '{{dc}}'\nj: |-\n  line 1\n  line 2\nk: 3\nl: null\nm: true\n")
    assert '"' not in text


def test_table_rows_one_per_line():
    text = dump([{"table": {"widths": [0.5, 0.5], "header": ["A", "B"],
                            "rows": [["x", {"text": "y", "style": "cell"}], {"cells": ["1", "2"], "when": "{{level > 1}}"}]}},
                 {"bullets": ["one", "two"]}, "page_break"])
    assert text == ("- table:\n    widths: [0.5, 0.5]\n    header: [A, B]\n    rows:\n"
                    "    - [x, {text: y, style: cell}]\n    - cells: ['1', '2']\n      when: '{{level > 1}}'\n"
                    "- bullets:\n  - one\n  - two\n- page_break\n")


def test_header_comment_is_kept_and_round_trip(tmp_path):
    p = tmp_path / "f.yaml"
    p.write_text("# Header\n#   two\n\nname:   x   # an inline comment\nlist: [1,2]\n", encoding="utf-8")
    text, canon = canonical_text(p)
    assert canon == "# Header\n#   two\nname: x\nlist: [1, 2]\n"
    assert format_tree(tmp_path) == [p]
    assert p.read_text(encoding="utf-8") == canon and format_tree(tmp_path, check=True) == []
    assert load(p).data == {"name": "x", "list": [1, 2]}


def test_multiline_text_in_a_row_is_refused():
    with pytest.raises(ContentError):
        dump({"rows": [["a\nb"]]})


def test_dump_is_deterministic():
    data = [{"para": "x"}, {"table": {"widths": [1.0], "rows": [["y"]]}}]
    assert dump(data) == dump(data)


def test_format_check_exit_code(tmp_path):
    (tmp_path / "f.yaml").write_text("a:   1\n", encoding="utf-8")
    assert cli(["format", str(tmp_path), "--check"]) == 1
    assert cli(["format", str(tmp_path)]) == 0
    assert cli(["format", str(tmp_path), "--check"]) == 0


def test_committed_schema_is_current():
    committed = (REPO / "docs" / "content.schema.json").read_text(encoding="utf-8")
    assert committed == schema_text(), "regenerate: dnd-doc-builder schema --out docs/content.schema.json"


def test_every_content_1b_file_is_canonical(content_1b):
    files = sorted(content_1b.rglob("*.yaml"))
    assert len(files) > 40
    bad = [str(p.relative_to(content_1b)) for p in files if (lambda t: t[0] != t[1])(canonical_text(p))]
    assert not bad, "not canonical (run: dnd-doc-builder format <content-1b>):\n" + "\n".join(bad)
    for p in files:
        assert p.read_bytes() == canonical_text(p)[1].encode("utf-8"), p
