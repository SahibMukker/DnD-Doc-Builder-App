"""Rules data (Phase 2): the source registry, the models, the loader's layering rules, the CLI and
the committed SRD data. The synthetic entries below are invented (no rules text)."""
from __future__ import annotations

from pathlib import Path

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.rules.loader import DATA_DIR, Layer, RulesError, load_layer, load_rules, load_sources
from dnd_doc_builder.schema import rules_schema_text

REPO = Path(__file__).resolve().parents[1]


def spell(id_="glimmer", name="Glimmer", source="phb-2024", **kw):
    d = {"id": id_, "kind": "spell", "name": name, "source": source, "page": 12, "verified": "memory",
         "level": 1, "school": "Evocation", "classes": ["cleric"],
         "casting_time": {"unit": "action"}, "range": {"kind": "distance", "feet": 30},
         "components": {"v": True, "s": True}, "duration": {"kind": "instantaneous"},
         "text": ["A test paragraph with **bold** and *italic*."]}
    if source == "homebrew-sallow":                # unpaged: a `ref`, not a page
        d["page"], d["ref"] = None, "campaign notes"
    d.update(kw)
    return {k: v for k, v in d.items() if v is not None}


def write(folder: Path, name: str, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(dump(data), encoding="utf-8")
    return folder / name


def problems(**kw):
    return load_rules(strict=False, **kw).problems


# ---------------------------------------------------------------- registry, dataset, committed data
def test_sources_registry():
    s = load_sources()
    assert list(s) == ["srd-5.2.1", "phb-2024", "phb-2014", "vrgr", "ftod", "xge", "homebrew-sallow", "fixture"]
    assert [k for k, v in s.items() if v.shippable] == ["srd-5.2.1", "fixture"]
    assert [k for k, v in s.items() if not v.paged] == ["homebrew-sallow", "fixture"]
    assert s["fixture"].title == "Invented test fixture"
    assert s["srd-5.2.1"].edition == "2024" and s["srd-5.2.1"].licence == "CC-BY-4.0"
    assert s["vrgr"].edition == s["ftod"].edition == s["phb-2014"].edition == "2014"
    assert s["homebrew-sallow"].edition is None
    # no publisher field: the SRD's only attribution is the exact statement in _dataset.yaml
    assert "publisher" not in type(s["srd-5.2.1"]).model_fields


def test_dataset_attribution_is_license_srd_word_for_word():
    ds = load(DATA_DIR / "srd-5.2.1" / "_dataset.yaml").data
    licence = (REPO / "LICENSE-SRD").read_text(encoding="utf-8").replace("\r\n", "\n")
    statement = licence.split("\n\n")[0].strip()
    assert ds["attribution"] == statement
    assert statement in (REPO / "README.md").read_text(encoding="utf-8")


def test_committed_rules_data_validates():
    rules = load_rules()                      # strict: raises on any problem
    assert [l.name for l in rules.layers] == ["srd-5.2.1"]
    assert rules.all() and all(rules.sources[e.source].shippable for e in rules.all())


def test_committed_rules_schema_is_current():
    committed = (REPO / "docs" / "rules.schema.json").read_text(encoding="utf-8")
    assert committed == rules_schema_text(), "regenerate: dnd-doc-builder rules schema --out docs/rules.schema.json"


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_no_committed_entry_has_a_non_shippable_source():
    """Every YAML file in the repo that looks like a rules entry cites a shippable source."""
    sources = load_sources()
    bad = []
    roots = [REPO / "src", REPO / "tests", REPO / "tools", REPO / "docs"]
    for root in roots:
        for p in root.rglob("*.yaml"):
            data = load(p).data
            items = data if isinstance(data, list) else [data]
            for e in items:
                if isinstance(e, dict) and "kind" in e and "source" in e and isinstance(e["source"], str):
                    src = sources.get(e["source"])
                    if src is None or not src.shippable:
                        bad.append(f"{p.relative_to(REPO)}: {e.get('kind')} {e.get('id')}: source {e['source']}")
    assert not bad, "\n".join(bad)


# ---------------------------------------------------------------- loader rules
def test_a_private_layer_loads(tmp_path):
    write(tmp_path / "p", "glimmer.yaml", spell())
    rules = load_rules(private=[tmp_path / "p"])
    e = rules.get("spell", "glimmer")
    assert e.name == "Glimmer" and rules.edition(e) == "2024"
    assert rules.by_name("spell", "  GLIMMER ") is e
    assert rules.search("italic") == [e]


def test_a_list_file_holds_several_entries(tmp_path):
    write(tmp_path / "p", "two.yaml", [spell(), spell("glow", "Glow")])
    rules = load_rules(private=[tmp_path / "p"])
    assert {e.id for e in rules.all("spell") if e.source == "phb-2024"} == {"glimmer", "glow"}


def test_same_id_in_a_later_layer_needs_replaces(tmp_path):
    write(tmp_path / "a", "x.yaml", spell())
    write(tmp_path / "b", "x.yaml", spell(name="Glimmer (homebrew)", source="homebrew-sallow"))
    ps = problems(private=[tmp_path / "a", tmp_path / "b"])
    assert any("already in layer" in p and "replaces: phb-2024:glimmer" in p for p in ps), ps


def test_replaces_takes_the_earlier_entrys_place(tmp_path):
    write(tmp_path / "a", "x.yaml", spell())
    write(tmp_path / "b", "x.yaml", spell(name="Glimmer (homebrew)", source="homebrew-sallow",
                                          replaces="phb-2024:glimmer"))
    rules = load_rules(private=[tmp_path / "a", tmp_path / "b"])
    assert rules.get("spell", "glimmer").name == "Glimmer (homebrew)"
    assert [x.entry.source for x in rules.replaced] == ["phb-2024"]


def test_replaces_must_name_an_earlier_entry(tmp_path):
    write(tmp_path / "b", "x.yaml", spell(replaces="phb-2014:glimmer"))
    assert any("no earlier layer" in p for p in problems(private=[tmp_path / "b"]))


def test_duplicate_id_in_one_layer(tmp_path):
    write(tmp_path / "p", "a.yaml", spell())
    write(tmp_path / "p", "b.yaml", spell())
    assert any("duplicate spell id 'glimmer'" in p for p in problems(private=[tmp_path / "p"]))


def test_same_id_in_another_kind_is_fine(tmp_path):
    write(tmp_path / "p", "a.yaml", spell())
    write(tmp_path / "p", "b.yaml", {"id": "glimmer", "kind": "condition", "name": "Glimmered",
                                     "source": "homebrew-sallow", "ref": "notes", "verified": "memory", "text": ["x"]})
    write(tmp_path / "p", "c.yaml", {"id": "gleam", "kind": "condition", "name": "Gleaming",   # 3c: checked
                                     "source": "homebrew-sallow", "ref": "notes", "verified": "document", "text": ["x"]})
    assert problems(private=[tmp_path / "p"]) == []


@pytest.mark.parametrize("change, message", [
    ({"text": ["an **unclosed bold"]}, "unmatched **"),
    ({"text": ["a <b>tag</b>"]}, "looks like a markup tag"),
    ({"text": ["level {{level}}"]}, "can't contain {{ }} templates"),
    ({"higher_level": "*oops"}, "unmatched *"),
    ({"source": "phb-2099"}, "isn't in sources.yaml"),
    ({"verified": None}, "verified: memory | book | document"),
    ({"verified": "document"}, "verified: document is for an unpaged source"),     # 3c: a paged source
    ({"page": None}, "give page or pages"),
    ({"pages": [3, 4]}, "exactly one of page / pages"),
    ({"ref": "notes"}, "`ref` is for unpaged sources"),
    ({"page": None, "pages": [3, 2]}, "ascending"),
    ({"id": "Not Kebab"}, "id"),
    ({"school": "Pyromancy"}, "school"),
    ({"level": "1"}, "level"),
    ({"range": {"kind": "distance"}}, "exactly one of feet / miles"),
    ({"casting_time": {"unit": "minute"}}, "needs an amount"),
    ({"bogus": 1}, "bogus"),
    ({"text": [{"table": {"columns": ["a", "b"], "rows": [["1"]]}}]}, "has 1 cells"),
])
def test_entry_problems_name_the_file_and_line(tmp_path, change, message):
    write(tmp_path / "p", "x.yaml", spell(**change))          # a None value drops the key
    ps = problems(private=[tmp_path / "p"])
    assert any(message in p and "x.yaml:" in p for p in ps), ps


def test_builtin_layer_refuses_non_shippable_sources_and_verified(tmp_path):
    write(tmp_path / "d", "x.yaml", spell())
    ps = []
    load_layer(Layer("srd-test", tmp_path / "d", builtin=True), load_sources(), ps)
    assert any("isn't shippable" in p for p in ps) and any("private entries only" in p for p in ps), ps


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_monster_is_reserved_with_common_fields_only(tmp_path):
    m = {"id": "gloom-beast", "kind": "monster", "name": "Gloom Beast", "source": "homebrew-sallow", "ref": "notes",
         "verified": "memory"}
    write(tmp_path / "p", "m.yaml", m)
    assert problems(private=[tmp_path / "p"]) == []
    write(tmp_path / "p", "m.yaml", {**m, "hp": 10})
    assert any("hp" in p for p in problems(private=[tmp_path / "p"]))


def test_unknown_kind(tmp_path):
    write(tmp_path / "p", "x.yaml", {**spell(), "kind": "vehicle"})
    assert any("kind must be one of" in p for p in problems(private=[tmp_path / "p"]))


def test_strict_load_raises_with_every_problem(tmp_path):
    write(tmp_path / "p", "a.yaml", spell(text=["**x"]))
    write(tmp_path / "p", "b.yaml", spell("glow", "Glow", source="nope"))
    with pytest.raises(RulesError) as e:
        load_rules(private=[tmp_path / "p"])
    assert len(e.value.problems) == 2


def test_armour_shapes(tmp_path):
    base = {"id": "test-mail", "kind": "armour", "name": "Test Mail", "source": "homebrew-sallow", "ref": "notes",
            "verified": "memory", "category": "heavy", "base_ac": 15, "dex_cap": 0, "weight_lb": 40,
            "cost_gp": 10, "don_doff": "x"}
    write(tmp_path / "p", "a.yaml", base)
    assert problems(private=[tmp_path / "p"]) == []
    write(tmp_path / "p", "a.yaml", {**base, "dex_cap": 2})
    assert any("dex_cap must be 0" in p for p in problems(private=[tmp_path / "p"]))
    write(tmp_path / "p", "a.yaml", {**base, "category": "shield", "ac_bonus": 2})
    assert any("no base_ac" in p for p in problems(private=[tmp_path / "p"]))
    shield = {k: v for k, v in base.items() if k not in ("base_ac", "dex_cap")}
    write(tmp_path / "p", "a.yaml", {**shield, "category": "shield", "ac_bonus": 2})
    assert problems(private=[tmp_path / "p"]) == []


# ---------------------------------------------------------------- CLI
def test_cli_rules_validate_show_search(tmp_path, capsys):
    write(tmp_path / "p", "glimmer.yaml", spell())
    assert main(["rules", "validate", "--private", str(tmp_path / "p")]) == 0
    out = capsys.readouterr().out
    assert "layer private" in out and "glimmer.yaml" not in out
    assert main(["rules", "show", "spell", "glimmer", "--private", str(tmp_path / "p")]) == 0
    out = capsys.readouterr().out
    assert "# Glimmer (spell): phb-2024, edition 2024, p. 12; layer private" in out and "school: Evocation" in out
    assert main(["rules", "search", "glim", "--private", str(tmp_path / "p")]) == 0
    assert "1 match(es)" in capsys.readouterr().out
    assert main(["rules", "show", "spell", "nope", "--private", str(tmp_path / "p")]) == 1


def test_cli_rules_validate_fails_on_problems(tmp_path, capsys):
    write(tmp_path / "p", "x.yaml", spell(text=["**x"]))
    assert main(["rules", "validate", "--private", str(tmp_path / "p")]) == 1
    out = capsys.readouterr().out
    mine = str(tmp_path / "p" / "x.yaml")
    assert sum(mine in line for line in out.splitlines() if line.startswith("error:")) == 1, out


# ---------------------------------------------------------------- page basis of private sources (Phase 3a step 8)
def _layer(tmp_path, entries, datasets=()):
    for i, e in enumerate(entries):
        write(tmp_path / "p" / e["source"], f"e{i}.yaml", e)
    for d in datasets:
        write(tmp_path / "p" / d["source"], "_dataset.yaml", d)
    return load_rules(private=[tmp_path / "p"], strict=False).problems


PDF_INDEX = {"source": "phb-2024", "page_basis": "pdf_index", "page_offset": 3, "pdf_pages": 389}


@pytest.mark.parametrize("entry, datasets, message", [
    (spell(verified="book"), [], "verified: book needs phb-2024/_dataset.yaml with page_basis: pdf_index"),
    (spell(verified="book", page=400), [PDF_INDEX], "page 400 is past the PDF's 389 pages"),
    (spell(source="phb-2014", verified="book"), [{"source": "phb-2014", "page_basis": "printed"}],
     "phb-2014 is on printed pages (page_basis: printed"),
    (spell(source="phb-2014", verified="book"), [{"source": "phb-2014", "page_basis": "pdf_index", "page_offset": 0}], None),
    # 3c: a person checked the printed book (no PDF copy): verified: book on printed pages
    (spell(source="phb-2014", verified="book"),
     [{"source": "phb-2014", "page_basis": "printed", "checked_by": "sahib", "checked_on": "2026-11-27"}], None),
    (spell(), [{"source": "phb-2014", "page_basis": "printed", "checked_by": "sahib"}], "give checked_by and checked_on together"),
    (spell(), [{"source": "phb-2024", "page_basis": "pdf_index", "page_offset": 3, "checked_by": "sahib",
                "checked_on": "2026-11-27"}], "checked_by / checked_on are for page_basis: printed"),
    (spell(), [{"source": "phb-2024", "page_basis": "pdf_index"}], "page_basis: pdf_index needs page_offset"),
    (spell(), [{"source": "phb-2014", "page_basis": "printed", "page_offset": 2}], "page_basis: printed has no PDF"),
    (spell(), [{"source": "srd-5.2.1", "page_basis": "printed"}], "must be a private (non-shippable) source"),
])
def test_page_basis_of_private_sources(tmp_path, entry, datasets, message):
    problems = _layer(tmp_path, [entry], datasets)
    if message is None:
        assert problems == [], problems
    else:
        assert any(message in p for p in problems), problems


def test_memory_entries_need_no_dataset(tmp_path):
    assert _layer(tmp_path, [spell(), spell(id_="glow", name="Glow", source="phb-2014")],
                  [{"source": "phb-2014", "page_basis": "printed"}]) == []


def test_the_private_layer_declares_its_page_basis(private_rules):
    from dnd_doc_builder.rules.loader import Layer, private_datasets
    found = {k: v[0] for k, v in private_datasets(Layer("private", private_rules), load_sources(), []).items()}
    assert found["phb-2024"].page_basis == "pdf_index" and found["phb-2024"].page_offset == 3
    assert {k: v.page_basis for k, v in found.items() if k != "phb-2024"} == {
        "phb-2014": "printed", "vrgr": "printed", "ftod": "printed", "xge": "printed"}
    assert load_rules(private=[private_rules], strict=False).problems == []
