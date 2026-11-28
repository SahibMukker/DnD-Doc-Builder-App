"""Phase 3c step 3: the importer (dnd_doc_builder/importer). Invented fixtures only: generated PDF pages, Wren's
rendered official sheet (the fillable form; needs the blank sheet) and her rendered v2 (a non-form PDF), with
her import's recorded replies committed (an invented character). The real characters' imports, replays and
review sheets stay in .cache."""
from __future__ import annotations

import base64
import contextlib
import io
import json
from pathlib import Path

import pytest

from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import client as C
from dnd_doc_builder.generation.consent import ConsentError, Holds
from dnd_doc_builder.importer import gate as G
from dnd_doc_builder.importer import schema as S

ROOT = Path(__file__).resolve().parent
FIX = ROOT / "fixtures"
WREN = FIX / "characters" / "wren-example"
# Wren's import (her rendered v2: areas 1 and 4), recorded live in step 3 (tests/replays), in call order
WREN_REPLIES = ["6568d02ee7fd6e91b4d8b97d13789db3c6e072aa1be481bb66b4698816d8bb24",
                "985e5c30166843c0ba86c0228c1ab9f044ee8c45129b99e78033abeaef181ade",
                "e7cb548b7cd050f8a2a7398e8f2535f1a3f5474e478fb8b125fd957f941dccaa",
                "09d2570ac171f2df9bacd118e07b372b1bffdd7d581ece5e0e90e30073ef2e24",
                "2634bd5b6dfc4c9736aca8a3ad5facd17635e7e482b137ca4bc7ae9071c57eb6"]


# ---------------------------------------------------------------- the schemas (D18)
def test_every_area_part_is_flat_and_strict():
    for area, parts in S.PARTS.items():
        for i in range(len(parts)):
            sch = S.schema(area, i)
            assert S.counts(sch) == (0, 0), (area, i)

            def walk(v):
                if isinstance(v, dict):
                    if v.get("type") == "object":
                        assert v.get("additionalProperties") is False
                    for x in v.values():
                        walk(x)
                elif isinstance(v, list):
                    for x in v:
                        walk(x)
            walk(sch)
    # the parts cover the area, notes in each
    for area, parts in S.PARTS.items():
        if parts == [None]:
            continue
        keys = [k for p in parts for k in p] + ["notes"]
        assert sorted(keys) == sorted(S.AREAS[area].model_fields), area


@pytest.mark.parametrize("where, f, p, fld", [("Sheet.pdf p1 / Features and Traits", "Sheet.pdf", 1, "Features and Traits"),
                                               ("Guide v2.pdf p12", "Guide v2.pdf", 12, ""), ("info.md p0", "info.md", 0, ""),
                                               ("", "", 0, "")])
def test_where_is_parsed_into_file_page_and_field(where, f, p, fld):
    s = S.Sourced(where=where, value="x", quote="x", confidence="high")
    assert (s.file, s.page, s.field) == (f, p, fld)


def test_the_parts_merge_into_the_area_model():
    texts = [json.dumps({"skills": [], "saves": [], "expertise": [], "languages": [], "tools": [], "weapon_masteries": [],
                         "fighting_style": {"where": "", "value": "", "quote": "", "confidence": "low"}, "notes": "a"}),
             json.dumps({"feature_options": [], "feats": [], "increases": [], "spells": [], "notes": "b"})]
    out, why = S.merge(2, texts)
    assert why is None and out.notes == "a b"


# ---------------------------------------------------------------- the gate (D17)
def _pdf(path, text="Page text", widget=None):
    """A one-page PDF: a text line, and optionally a filled form field (name, value)."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    c.drawString(72, 720, text)
    if widget:
        c.acroForm.textfield(name=widget[0], value=widget[1], x=72, y=600, width=300, height=20)
    c.showPage()
    c.save()
    return path


def test_a_clean_page_goes_as_a_pdf_with_a_receipt(tmp_path):
    (pg,) = G.gate_file(_pdf(tmp_path / "a.pdf", "Quiet on the water"), ["Bram"])
    assert pg.result == "pdf" and pg.sha256 in G.RECEIPTS and pg.pdf.startswith(b"%PDF")


def test_a_withheld_name_only_in_a_widget_value_is_never_sent_as_a_pdf(tmp_path):
    """The page's text layer is clean, but a form field on it names the party member without consent: the page
    image would show it, so the page goes as text with that line removed (F2)."""
    p = _pdf(tmp_path / "b.pdf", "Allies and organizations", widget=("Allies", "Bram Oak, the ferryman"))
    (pg,) = G.gate_file(p, ["Bram"])
    assert pg.result == "text-only" and pg.pdf is None and pg.lines_removed == 1 and "Bram" not in pg.text


def test_a_page_with_filled_fields_or_an_image_goes_as_text(tmp_path):
    p = _pdf(tmp_path / "c.pdf", "Stats", widget=("STR", "12"))
    assert G.gate_file(p, [])[0].result == "text-only"


def test_pages_not_sent(tmp_path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "d.pdf"))
    c.drawString(72, 720, "one")
    c.showPage()
    c.showPage()                                   # an empty page: no text layer, no values
    c.drawString(72, 720, "three")
    c.showPage()
    c.save()
    res = [x.result for x in G.gate_file(tmp_path / "d.pdf", [], select=[1, 2], secret=[1])]
    assert res == ["not sent: secret", "not sent: empty text", "not sent: not selected"]
    assert {x.result for x in G.gate_file(tmp_path / "d.pdf", [], form=True)} == {"not sent: form"}


def test_a_private_book_is_refused(tmp_path, monkeypatch):
    p = _pdf(tmp_path / "book.pdf", "A book")
    monkeypatch.setattr(G, "_phb_sha", lambda: {G.sha256(p.read_bytes())})
    with pytest.raises(ConsentError, match="private book"):
        G.gate_file(p, [])


# ---------------------------------------------------------------- the receipt, live and replay (F15)
class _Fake:
    def __init__(self):
        self.sent = []

    def count_tokens(self, request):
        return 100

    def create(self, request):
        self.sent.append(request)
        return ({"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn", "model": "m",
                 "usage": {"input_tokens": 1, "output_tokens": 1}}, "req")


def _doc_request(client, pdf_bytes):
    block = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                            "data": base64.b64encode(pdf_bytes).decode("ascii")}}
    return client.request("import", [{"type": "text", "text": "x"}], [{"role": "user", "content": [block]}], None)


@pytest.mark.parametrize("mode", ["live", "replay"], ids=["when-live", "when-replaying"])    # an id "live" is the live mark
def test_a_document_block_without_a_receipt_is_refused(tmp_path, monkeypatch, mode):
    from dnd_doc_builder.generation.client import Meta
    fake = _Fake()
    monkeypatch.setattr(C.Client, "transport", lambda self: fake)
    client = C.Client("t", mode=mode)
    unreceipted = _pdf(tmp_path / "e.pdf", "never gated").read_bytes()
    with pytest.raises(ConsentError, match="receipt"):
        client.call(_doc_request(client, unreceipted), Meta("import", "x:area4.0", Holds()))
    assert fake.sent == []
    from dnd_doc_builder.generation import ledger as L
    assert L.read()[-1]["outcome"] == "refused_by_consent"


def test_a_gated_page_passes_the_guard(tmp_path, monkeypatch):
    from dnd_doc_builder.generation.client import Meta
    fake = _Fake()
    monkeypatch.setattr(C.Client, "transport", lambda self: fake)
    client = C.Client("t", mode="live")
    (pg,) = G.gate_file(_pdf(tmp_path / "f.pdf", "Quiet on the water"), [])
    client.call(_doc_request(client, pg.pdf), Meta("import", "x:area4.0", Holds()))
    assert len(fake.sent) == 1


# ---------------------------------------------------------------- the form reader: Wren's official sheet, round trip
@pytest.mark.slow
def test_the_official_form_reads_back_what_the_filler_wrote(tmp_path):
    from dnd_doc_builder.common import Character
    from dnd_doc_builder.fill_official import fill_official
    from dnd_doc_builder.importer import forms as F
    from dnd_doc_builder.paths import blank_sheet
    if not Path(blank_sheet()).exists():
        pytest.skip("the blank official sheet (resources) isn't here")
    from dnd_doc_builder.characters.layouts import context_for
    from dnd_doc_builder.rules.loader import load_rules
    ch = Character(WREN, library_dirs=[FIX / "library"], campaign_dirs=[FIX / "campaigns"])
    context_for(ch, load_rules(private=[FIX / "rules"], campaign=FIX / "campaigns" / "hollow"))
    out = tmp_path / "wren-official.pdf"
    with contextlib.redirect_stdout(io.StringIO()):
        fill_official(ch, out, log=lambda *a: None)
    v = F.read_official(out)
    d = load(WREN / "character.yaml").data
    assert v["name"].value == d["name"] and v["player"].value == d["player"]
    assert F.class_level(v["class_level"].value)[:2] == (d["classes"][0]["class"], d["classes"][0]["level"])
    assert {a: int(v[f"score.{a}"].value) for a in ("str", "dex", "con", "int", "wis", "cha")} == \
        {a: d["abilities"][a] for a in ("str", "dex", "con", "int", "wis", "cha")}
    prof = {k.split(".", 1)[1].lower() for k, x in v.items() if k.startswith("skill_prof.") and x.value == "yes"}
    assert prof == {s.lower() for s in d["skill_proficiencies"]}
    names = [F.spell_name(x.value)[0] for lvl in range(10) for x, _ in v.get(f"spells.{lvl}", [])]
    sc = d["spellcasting"]
    assert set(names) == {x["name"] for x in sc["cantrips"]} | {x["name"] for x in sc["spells"]}
    assert all(x.page > 0 and x.field for k, x in v.items() if isinstance(x, F.Value) and x.value)


# ---------------------------------------------------------------- the non-form reader: Wren's rendered v2, recorded
class _Recorded(_Fake):
    """Answers with Wren's recorded import replies, in call order."""
    def __init__(self):
        super().__init__()
        from dnd_doc_builder.generation.replay import COMMITTED, Store
        store = Store(COMMITTED, COMMITTED)
        self.replies = [store.load(k)["response"] for k in WREN_REPLIES]

    def create(self, request):
        self.sent.append(request)
        return self.replies.pop(0), "req"


@pytest.mark.slow
def test_wrens_v2_imports_to_her_own_data(tmp_path, monkeypatch):
    from dnd_doc_builder.importer.run import run_import
    from dnd_doc_builder.render import build_documents
    with contextlib.redirect_stdout(io.StringIO()):
        paths = build_documents(WREN, tmp_path / "docs", docs=["v2"], library_dirs=[FIX / "library"],
                                campaign_dirs=[FIX / "campaigns"], private_rules=[FIX / "rules"], log=lambda *a: None)
    out = tmp_path / "out"
    plan = {"slug": "wren-example", "fixture": True, "campaign": "hollow", "rules": "2024", "out": str(out),
            "files": [{"path": str(Path(paths["v2"]).resolve()), "pages": {1: [1, 7], 4: [7, 8]}}]}
    (tmp_path / "plan.yaml").write_bytes(dump(plan).encode("utf-8"))
    fake = _Recorded()
    monkeypatch.setattr(C.Client, "transport", lambda self: fake)
    before = {p for p in tmp_path.rglob("*")}
    run_import("wren-example", tmp_path / "plan.yaml", C.Client("characters import", mode="live"), log=lambda *a: None)
    assert len(fake.sent) == 5                          # area 1 in four parts, area 4 in one
    docs = [b for r in fake.sent for m in r["messages"] for b in m["content"] if b.get("type") == "document"]
    assert docs and all(G.sha256(base64.b64decode(b["source"]["data"])) in G.RECEIPTS for b in docs)
    written = {p for p in tmp_path.rglob("*")} - before
    assert {p.name for p in written if p.is_file()} == {"candidate.yaml", "answers.yaml", "provenance.yaml",
                                                         "gate.yaml", "review.md"}
    cand = load(out / "candidate.yaml").data
    wren = load(WREN / "character.yaml").data
    assert (cand["name"], cand["player"], cand["build"], cand["classes"][0]["level"]) == \
        (wren["name"], wren["player"], wren["build"], wren["classes"][0]["level"])
    assert {a: cand["abilities"][a] for a in ("str", "dex", "con", "int", "wis", "cha")} == \
        {a: wren["abilities"][a] for a in ("str", "dex", "con", "int", "wis", "cha")}
    assert {k: cand["story"][k] for k in wren["story"]} == wren["story"] and cand["story"]["status"] == "proposed"
    assert cand["details"] == wren["details"]
    gate = load(out / "gate.yaml").data["pages"]
    assert [(p["page"], p["result"]) for p in gate if p["result"] != "not sent: not selected"] == \
        [(1, "text-only"), (7, "pdf"), (8, "pdf")]
    prov = load(out / "provenance.yaml").data["rows"]
    assert not [r for r in prov if "unverified quote" in r["flags"]]
    assert all(r["source"] for r in prov if r["area"] in ("identity", "abilities", "story") and r["path"] != "abilities.base")


# ---------------------------------------------------------------- the quote check, secrets, picks, Alert
def test_the_quote_check():
    from dnd_doc_builder.importer.run import quote_check
    texts = {("a.pdf", 3, ""): "Quiet on the  water,\nloud on land.", ("s.pdf", 1, "Bonds"): "The ferry she grew up on."}
    ok = S.Sourced(where="a.pdf p3", value="x", quote="quiet on the water, LOUD", confidence="high")
    bad = S.Sourced(where="a.pdf p3", value="x", quote="loud on the water", confidence="high")
    field = S.Sourced(where="s.pdf p1 / Bonds", value="x", quote="grew up on", confidence="high")
    assert [quote_check(x, texts) for x in (ok, bad, field)] == ["verified", "unverified", "verified"]


def test_secret_fields_are_held_back_from_every_pack_unless_opted_in():
    from dnd_doc_builder.generation.pack import hold_back_secrets
    d = {"faction": "x", "story": {"allies": "a", "bonds": "b"}, "equipment": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
         "play_intent": {"text": "t", "avoid": ["p", "q", "r"]},
         "secret": [{"path": "faction"}, {"path": "story.allies"}, {"path": "equipment[1]"},
                    {"path": "equipment[2]", "api": True}, {"path": "play_intent.avoid[1]"}]}
    out, n = hold_back_secrets(d)
    assert n == 4 and "faction" not in out and out["story"] == {"bonds": "b"} and "secret" not in out
    assert out["equipment"] == [{"id": "a"}, {"id": "c"}] and out["play_intent"]["avoid"] == ["p", "r"]


def test_a_stated_pick_goes_to_its_own_feature():
    from types import SimpleNamespace
    from dnd_doc_builder.importer.build import _stated_first
    ch = SimpleNamespace(label="Ranger: skills")
    assert _stated_first(ch, ["investigation", "nature", "perception", "stealth"],
                         {"ranger skills": ["nature", "perception", "stealth"], "skillful": ["investigation"]}) == \
        ["nature", "perception", "stealth"]                 # Investigation is Skillful's: never the Ranger's


def test_alert_adds_the_proficiency_bonus_to_initiative(tmp_path):
    import shutil
    from dnd_doc_builder.common import Character
    folder = tmp_path / "wren-example"
    shutil.copytree(WREN, folder)
    d = load(folder / "character.yaml").data
    base = Character(folder).initiative
    d.setdefault("feats", []).append({"name": "Alert", "type": "origin"})
    (folder / "character.yaml").write_bytes(dump(d).encode("utf-8"))
    ch = Character(folder)
    assert ch.initiative == base + ch.pb



# ---------------------------------------------------------------- step 4: the D&D Beyond layout, AC and HP grants, picks
def _orphan_widgets(path, fields):
    """An invented D&D Beyond-layout page: filled widgets on the page, and no /AcroForm in the catalogue."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    c.drawString(72, 760, "CHARACTER NAME   CLASS & LEVEL")
    y = 720
    for name, value in fields.items():
        c.acroForm.textfield(name=name, value=value, x=72, y=y, width=300, height=16)
        y -= 22
    c.showPage()
    c.save()
    r = PdfReader(str(path))
    w = PdfWriter(clone_from=r)
    if "/AcroForm" in w._root_object:
        del w._root_object[NameObject("/AcroForm")]
    w.write(str(path))
    return path


def test_the_dndb_reader_reads_widgets_without_an_acroform(tmp_path):
    from pypdf import PdfReader
    from dnd_doc_builder.importer import forms as F
    p = _orphan_widgets(tmp_path / "rook.pdf", {
        "CharacterName": "Rook Example", "CLASS  LEVEL": "Ranger 1", "RACE": "Human", "STR": "12", "DEX": "17",
        "ArcanaProf": "P", "Arcana": "+1", "spellName0": "Cure Wounds", "spellPrepared0": "O",
        "spellNotes0": "heals (suggested)", "SpellName1": "Hunter's Mark", "Prepared1": "A",
        "Eq Name0": "Longbow", "Eq Qty0": "1", "Eq Name1": "Arrows", "Eq Qty1": "20", "CP": "1,000"})
    assert not (PdfReader(str(p)).get_fields() or {})          # what makes such a sheet look like a non-form
    v = F.read_dndb(p)
    assert (v["name"].value, v["class_level"].value, v["score.dex"].value) == ("Rook Example", "Ranger 1", "17")
    assert v["name"].page == 1 and v["name"].field == "CharacterName"
    assert v["skill_prof.Arcana"].value == "yes" and v["skill_prof.Stealth"].value == "no"
    assert [x.value for x, _ in v["spells.all"]] == ["Cure Wounds (suggested)", "Hunter's Mark (always)"]
    assert [(n.value, q.value) for n, q in v["equipment.rows"]] == [("Longbow", "1"), ("Arrows", "20")]


def test_the_gate_never_sends_a_widget_page_as_a_pdf(tmp_path):
    p = _orphan_widgets(tmp_path / "w.pdf", {"AlliesOrganizations": "Bram Oak, a ferryman"})
    (pg,) = G.gate_file(p, ["Bram"])
    assert pg.result == "text-only" and pg.lines_removed == 1


def test_draconic_resilience_and_dwarven_toughness_in_the_rules_data():
    from dnd_doc_builder.rules.loader import load_rules
    rules = load_rules()
    dr = next(f for f in rules.get("subclass", "draconic-sorcery").features if f.id == "draconic-resilience")
    assert dr.grants.unarmoured_ac.abilities == ["dex", "cha"] and dr.grants.unarmoured_ac.shield
    assert dr.grants.hp_per_level == 1
    dt = next(t for t in rules.get("species", "dwarf").traits if t.id == "dwarven-toughness")
    assert dt.grants.hp_per_level == 1
    for cls, abil, shield in (("barbarian", "con", True), ("monk", "wis", False)):
        ud = next(f for f in rules.get("class", cls).features if f.id == "unarmored-defense")
        assert ud.grants.unarmoured_ac.abilities == ["dex", abil] and ud.grants.unarmoured_ac.shield is shield


def test_unarmoured_ac_without_armour_and_armour_when_better():
    from types import SimpleNamespace
    from dnd_doc_builder.characters.create import _ac
    from dnd_doc_builder.rules.loader import load_rules
    rules = load_rules()
    final = {"str": 11, "dex": 15, "con": 17, "int": 12, "wis": 15, "cha": 20}
    r = SimpleNamespace(unarmoured_ac=[("x/draconic-resilience", ["dex", "cha"], True)])
    assert _ac([], rules, final, r) == {"value": 17, "parts": {"armor": 10, "shield": 0, "other": 5}}
    assert _ac([{"id": "srd-5.2.1:armour:shield"}], rules, final, r)["value"] == 19
    assert _ac([{"id": "srd-5.2.1:armour:plate-armor"}], rules, final, r)["value"] == 18
    monk = SimpleNamespace(unarmoured_ac=[("x/unarmored-defense", ["dex", "wis"], False)])
    assert _ac([{"id": "srd-5.2.1:armour:shield"}], rules, final, monk)["value"] == 14   # 10 + 2 + 2: a Shield ends it


def test_a_value_tied_to_another_feature_never_fills_this_choice():
    from types import SimpleNamespace
    from dnd_doc_builder.importer.build import _stated_first
    stated = {"variant human languages": ["elvish"], "dragon blood language": ["draconic"]}
    core = SimpleNamespace(label="2024 character creation: languages")
    vh = SimpleNamespace(label="Variant Human: languages")
    assert _stated_first(core, ["srd-5.2.1:language:draconic", "srd-5.2.1:language:elvish"], stated) == []
    assert _stated_first(vh, ["srd-5.2.1:language:draconic", "srd-5.2.1:language:elvish"], stated) == \
        ["srd-5.2.1:language:elvish"]


def test_a_spell_from_another_edition_is_an_edition_note():
    from dnd_doc_builder.characters.models import CharacterFile
    from dnd_doc_builder.characters.resolve import resolve
    from dnd_doc_builder.rules.loader import load_rules
    rules = load_rules(private=[FIX / "rules"])
    d = load(WREN / "character.yaml").data
    r0 = resolve(CharacterFile.model_validate(d), rules)
    assert not [x for x in r0.edition_notes if x.startswith("spell ")]      # fixture spells: no edition


# ---------------------------------------------------------------- 3c step 5: --accept
def test_accept_needs_the_sign_off_and_every_blocking_row_answered(tmp_path):
    from dnd_doc_builder.importer.accept import AcceptRefused, accept
    from dnd_doc_builder.importer.review import apply_corrections
    imp, dest = tmp_path / "import", tmp_path / "characters" / "wren-example"
    imp.mkdir()
    cand = load(FIX / "characters" / "wren-example" / "character.yaml").data
    ans = {}
    applied = apply_corrections(ans, {"corrections": [{"at": "notes", "index": 99, "by": "sahib", "date": "2026-11-27",
                                                       "value": {"about": "fixture:class:warden", "text": "a plan",
                                                                 "by": "player"}}]})
    assert ans["notes"] == [{"about": "fixture:class:warden", "text": "a plan", "by": "player"}] and applied
    cand["notes"] = ans["notes"]
    (imp / "candidate.yaml").write_bytes(dump(cand).encode("utf-8"))
    rows = [{"path": "equipment[3]", "flags": ["unresolved id"], "correction": ""}, {"path": "name", "flags": []}]
    (imp / "provenance.yaml").write_bytes(dump({"rows": rows}).encode("utf-8"))
    with pytest.raises(AcceptRefused, match="not signed off"):
        accept("wren-example", imp, dest, log=lambda *a: None)
    (imp / "corrections.yaml").write_bytes(dump({"signed_off": {"by": "sahib", "date": "2026-11-27"}}).encode("utf-8"))
    with pytest.raises(AcceptRefused, match=r"equipment\[3\] \(unresolved id\)"):
        accept("wren-example", imp, dest, log=lambda *a: None)
    rows[0]["correction"] = "accepted as it is (sahib, 2026-11-27)"
    (imp / "provenance.yaml").write_bytes(dump({"rows": rows}).encode("utf-8"))
    accept("wren-example", imp, dest, log=lambda *a: None)
    assert load(dest / "character.yaml").data["notes"][0]["text"] == "a plan"
    assert (dest / "v2" / "_doc.yaml").exists() and (dest / "official.yaml").exists()
    assert load(imp / "accepted.yaml").data["signed_off"]["by"] == "sahib"
    with pytest.raises(AcceptRefused, match="never overwritten"):
        accept("wren-example", imp, dest, log=lambda *a: None)
