"""Phase 3b step 3: the fail-closed consent scan. After a pack is built and before any call, the
client searches the whole request for every name left out for consent (whole words, any case,
possessives counted). One hit: a `refused_by_consent` ledger line, an error that names the layer and
the place, exit non-zero, nothing sent. Elias's tests read the resources folder by path (and skip
without it); their copies of the campaign go to tmp_path, never into the repo."""
from __future__ import annotations

import argparse
import re
import shutil

import pytest

from conftest import ELIAS_SLUG
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import cli as G
from dnd_doc_builder.generation import ledger as L
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation.client import Meta
from dnd_doc_builder.generation.consent import (ConsentError, Holds, Register, name_pattern, request_parts, scan,
                                                withheld_names)
from test_generation_client import Fake, client, req


# ---------------------------------------------------------------- the matcher
@pytest.mark.parametrize("text", ["Bram", "bram", "BRAM", "Bram's lantern", "Bram’s lantern", "the Brams' camp",
                                  "(Bram)", "ask Bram.", "**Bram**"])
def test_the_matcher_finds_the_name_in_any_case_and_possessive(text):
    assert name_pattern(["Bram"]).search(text)


@pytest.mark.parametrize("text", ["Braman", "Mbram", "bram_x", "B ram", ""])
def test_the_matcher_takes_whole_words_only(text):
    assert not name_pattern(["Bram"]).search(text)


def test_withheld_names_take_the_given_name_and_the_registers_aliases():
    reg = Register.model_validate({"characters": {"bram-oak": {"by": "x", "date": "2026-11-23", "scope": ["private"],
                                                               "names": ["Bramble"]}}})
    assert withheld_names(["Bram Oak", "Io"], reg) == ["Bram", "Bram Oak", "Bramble", "Io"]
    assert withheld_names(["Al Vo"], None) == ["Al Vo"]                  # a two-letter first word isn't taken alone


def test_the_scan_names_the_layer_line_and_column():
    r = {"system": [{"text": "a\nb"}, {"text": "x\ny Bram's z"}], "messages": [{"role": "user", "content": "BRAM"}]}
    hits = scan(request_parts(r, ["static", "subject", "section"]), ["Bram"])
    assert [(h.layer, h.line, h.column, h.name) for h in hits] == [("subject", 2, 3, "Bram's"), ("section", 1, 1, "BRAM")]


# ---------------------------------------------------------------- the client refuses
def test_the_client_refuses_a_request_with_a_withheld_name(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    fake = Fake()
    c = client(ledger, tmp_path, fake)
    r = c.request("card", [{"type": "text", "text": "static"}, {"type": "text", "text": "lore\nBram's map"}],
                  [{"role": "user", "content": "write"}])
    with pytest.raises(ConsentError, match=r"subject layer, line 2, column 1"):
        c.call(r, Meta("card", "x", withheld=["Bram"], layers=["static", "subject", "section"]))
    (line,) = L.read(ledger)
    assert fake.sent == [] and line["outcome"] == "refused_by_consent" and line["cost_usd"] == 0
    assert "Bram" not in (tmp_path / "ledger.jsonl").read_text(encoding="utf-8")     # the ledger holds counts only
    # with nothing withheld the same request goes through
    assert c.call(r, Meta("card", "x", layers=["static", "subject", "section"])).outcome == "ok"


def test_a_refusal_exits_non_zero(tmp_path, capsys):
    def boom(a):
        c = client(tmp_path / "l.jsonl", tmp_path, Fake())
        return c.call(req(c, "Bram"), Meta("card", "x", withheld=["Bram"]))
    assert G.run(boom, argparse.Namespace()) == 1
    assert "consent scan" in capsys.readouterr().err


# ---------------------------------------------------------------- Elias (resources by path; copies in tmp)
def _withheld():
    """The name(s) Elias's campaign gives a party member without consent: read at run time, so this
    file never holds them."""
    return P.character_pack(P.locate(ELIAS_SLUG), "v2.concentration").withheld


def _elias_with_campaign_copy(content_1b, tmp_path):
    camp = tmp_path / "campaigns"
    s = P.locate(ELIAS_SLUG)
    name = load(s.folder / "character.yaml").data["campaign"]           # read, never written here
    shutil.copytree(content_1b / "campaigns" / name, camp / name)
    return P.Subject(s.slug, s.folder, False, s.library_dirs, [camp], s.private), camp / name


def _call(pk, tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    fake = Fake()
    c = client(ledger, tmp_path, fake)
    r = c.request(pk.task, pk.system(), pk.messages())
    return c, r, fake, ledger


def test_elias_real_pack_passes_the_scan(content_1b, private_rules, tmp_path):
    for slot in ("v2.concentration", "guide.combat"):
        pk = P.character_pack(P.locate(ELIAS_SLUG), slot)
        assert pk.withheld and pk.dropped >= 1
        c, r, fake, ledger = _call(pk, tmp_path)
        assert c.call(r, pk.meta()).outcome == "ok" and len(fake.sent) == 1


def test_a_planted_name_in_campaign_lore_is_refused(content_1b, private_rules, tmp_path, monkeypatch):
    subj, camp = _elias_with_campaign_copy(content_1b, tmp_path)
    data = load(camp / "campaign.yaml").data
    name = _withheld()[0]
    data.setdefault("terms", {})["shrine"] = f"{name}'s lantern hangs in the shrine."
    (camp / "campaign.yaml").write_bytes(dump(data).encode("utf-8"))
    # the pack builder leaves the line out ...
    pk = P.character_pack(subj, "v2.concentration")
    assert name_pattern([name]).search(pk.to_json()) is None
    # ... and if it ever didn't, the scan refuses the call: leave_out switched off for this test
    monkeypatch.setattr(P, "leave_out", lambda v, names: (v, 0))
    pk = P.character_pack(subj, "v2.concentration")
    c, r, fake, ledger = _call(pk, tmp_path)
    with pytest.raises(ConsentError, match=r"subject layer, line \d+, column \d+ \(\"" + re.escape(name) + r"'s\"\)"):
        c.call(r, pk.meta())
    assert fake.sent == [] and [x["outcome"] for x in L.read(ledger)] == ["refused_by_consent"]


def test_a_planted_name_in_a_campaign_rules_entry_is_refused(content_1b, private_rules, tmp_path):
    """The campaign's rules entries are rules data, not filtered by leave_out: the scan is what stops them."""
    subj, camp = _elias_with_campaign_copy(content_1b, tmp_path)
    f = next(iter(sorted((camp / "rules").glob("*.yaml"))))
    e = load(f).data
    e["text"] = list(e.get("text") or []) + [f"Last carried by {_withheld()[0].lower()}’s mentor."]
    f.write_bytes(dump(e).encode("utf-8"))
    pk = P.character_pack(subj, "guide.combat")
    c, r, fake, ledger = _call(pk, tmp_path)
    with pytest.raises(ConsentError, match="subject layer"):
        c.call(r, pk.meta())
    assert fake.sent == [] and L.read(ledger)[-1]["outcome"] == "refused_by_consent"


def test_a_fixture_pack_withholds_nothing():
    from test_generation_pack import FIXTURES, make_wren
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        pk = P.character_pack(make_wren(Path(d)), "guide.combat")
    assert pk.withheld == [] and pk.meta().withheld == [] and pk.meta().holds == Holds(
        characters=[("wren-example", True)], campaigns=[("hollow", True)])
    assert FIXTURES.is_dir()
