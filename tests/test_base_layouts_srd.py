"""Base-layout characters built from SRD classes (Phase 3b's smoke builds, SRD only, so committed):
the built-in library's cards render only when used, a subclass's always-prepared spells may come from
another class's list, and a 20-level timeline splits so each diagram fits a page."""
from __future__ import annotations

import pytest

from dnd_doc_builder.characters.create import create, plan
from dnd_doc_builder.characters.layouts import context_for, timeline_blocks, write_base_layout_files
from dnd_doc_builder.common import Character
from dnd_doc_builder.content_yaml import dump
from dnd_doc_builder.rules.loader import load_rules

BUILDS = {
    "ranger": {"class": "srd-5.2.1:class:ranger", "subclass": "srd-5.2.1:subclass:hunter",
               "species": "srd-5.2.1:species:human", "background": "srd-5.2.1:background:soldier"},
    "sorcerer": {"class": "srd-5.2.1:class:sorcerer", "subclass": "srd-5.2.1:subclass:draconic-sorcery",
                 "species": "srd-5.2.1:species:human", "background": "srd-5.2.1:background:sage"},
}


@pytest.fixture(scope="module")
def rules():
    return load_rules()


def fill(ans, rules):
    """Each open choice answered with its first allowed options."""
    for _ in range(12):
        missing = plan(ans, rules)[2]
        if not missing:
            return ans
        for ch in missing:
            if ch.answered_by == "increases":
                n = getattr(ch.asi, "points", 2) or 2                  # a 2024 background: 3 points
                ans["abilities"]["increases"].append({"from": ch.increase_from, **{a: 1 for a in ch.allowed[:n]}})
            elif ch.allowed:
                ans["choices"][ch.key] = list(ch.allowed[:ch.choose])
            elif ch.answered_by == "spellcasting":
                cls = ch.owner.split(":")[2].split("/")[0]
                lv = (0,) if ch.key.endswith("cantrips") else (1,)
                ans["choices"][ch.key] = [f"srd-5.2.1:spell:{s.id}" for s in sorted(rules.all("spell"), key=lambda s: s.id)
                                          if cls in s.classes and s.level in lv][:ch.choose]
    raise AssertionError([c.key for c in plan(ans, rules)[2]])


def make(tmp_path, rules, name, level=5):
    ans = {"name": f"Test {name}", "short_name": name.title(), "player": "T", "rules": "2024", "level": level,
           "build": dict(BUILDS[name]), "hp": "average", "choices": {},
           "abilities": {"method": "standard_array", "base": {"str": 12, "dex": 15, "con": 13, "int": 8, "wis": 14,
                                                              "cha": 10}, "increases": []}}
    data, problems = create(fill(ans, rules), rules)
    assert problems == [], problems
    folder = tmp_path / name
    folder.mkdir()
    (folder / "character.yaml").write_bytes(dump(data).encode("utf-8"))
    write_base_layout_files(folder, data)
    return folder


def test_a_subclass_spell_from_another_list_is_no_conflict(tmp_path, rules):
    folder = make(tmp_path, rules, "sorcerer")                      # Draconic Spells: Command is no sorcerer spell
    text = (folder / "character.yaml").read_text(encoding="utf-8")
    assert "Command" in text and "domain: true" in text


@pytest.mark.slow
def test_library_cards_render_only_when_used(tmp_path, rules):
    ch = Character(make(tmp_path, rules, "ranger"))
    context_for(ch, rules, draft=True)
    lib = ch.features()
    assert "Font of Magic" in lib and "Favored Enemy" in lib       # the built-in library, every class's cards
    assert dict.get(lib, "Font of Magic")["uses"] == "{{col.sorcery_points}} per Long Rest"   # unrendered
    with ch.markdown_text():
        assert "Hunter" in lib["Favored Enemy"]["text"][0]           # a used card renders for the ranger


@pytest.mark.slow
def test_a_twenty_level_timeline_is_split_into_page_sized_diagrams(tmp_path, rules):
    ch = Character(make(tmp_path, rules, "ranger"))
    ctx = context_for(ch, rules, draft=True)
    blocks = timeline_blocks(ctx, "paths")
    rows = [b["level_timeline"]["rows"] for b in blocks]
    assert len(blocks) == 2 and all(len(r) <= 10 for r in rows) and sum(map(len, rows)) == 20


@pytest.mark.slow
def test_both_srd_builds_render_as_drafts(tmp_path, rules):
    from dnd_doc_builder.render import build_documents
    for name in BUILDS:
        folder = make(tmp_path, rules, name)
        build_documents(folder, tmp_path / f"out-{name}", draft=True, log=lambda *a: None)
        assert len(list((tmp_path / f"out-{name}").glob("*.pdf"))) == 3
