"""Phase 3b: V6, the claim check (D15), with crafted supported / contradicted / unsupported claims;
the invented-damage-type check; run ids in the ledger; the subclass title. Offline: a fake transport."""
from __future__ import annotations

import json

import pytest

from dnd_doc_builder.generation import claims as V6
from dnd_doc_builder.generation import ledger as L
from dnd_doc_builder.generation import mapper as M
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import validators as V
from dnd_doc_builder.generation.run import GenerationFailed, generate
from dnd_doc_builder.rules.loader import load_rules
from test_generation_client import Fake, client
from test_generation_validators import Seq, blk, output

RID = "srd-5.2.1:class:sorcerer"
QUOTE = "you can't create a spell slot whose level is higher than 5"   # not asserted verbatim: checked below


@pytest.fixture(scope="module")
def rules():
    return load_rules()


@pytest.fixture(scope="module")
def pk(rules):
    return P.entry_pack(rules, RID, "library-guide")


def report(*claims, notes=""):
    return json.dumps({"claims": [{"location": l, "claim": c, "verdict": v, "quote": q} for l, c, v, q in claims],
                       "reviewer_notes": notes})


def a_pack_quote(pk, words):
    """A short quote that is really in the pack (found by its words)."""
    text = V6.pack_text(pk)
    i = text.find(words)
    assert i >= 0, words
    return text[i:i + len(words)]


# ---------------------------------------------------------------- the verdicts
def test_the_schema_is_flat_and_strict():
    s = V6.CLAIM_SCHEMA
    item = s["properties"]["claims"]["items"]
    assert s["additionalProperties"] is False and item["additionalProperties"] is False
    assert set(item["required"]) == {"location", "claim", "verdict", "quote"}
    assert item["properties"]["verdict"]["enum"] == ["supported", "contradicted", "unsupported"]


def test_verdicts_become_errors_and_warnings(pk):
    q = a_pack_quote(pk, "Sorcery Points")
    rep, _ = V6.parse(report(("[2]", "points fuel Metamagic", "supported", q),
                             ("[3]", "slots up to level 6", "contradicted", q),
                             ("[4]", "dragons love sorcerers", "unsupported", ""),
                             ("[5]", "a made-up quote", "contradicted", "nowhere in the pack at all xyz"),
                             ("[6]", "supported by nothing", "supported", "also not in the pack qqq")))
    msgs = V6.messages(rep, V6.pack_text(pk))
    assert [(m.location, m.level, m.code) for m in msgs] == [
        ("claim [3]", "error", "contradicted"), ("claim [4]", "warning", "unsupported"),
        ("claim [5]", "warning", "contradicted-unquoted"), ("claim [6]", "warning", "unquoted")]
    assert q in msgs[0].why                                    # the retry gets the contradicting pack text


def test_a_quote_matches_across_curly_quotes_and_spacing(pk):
    q = a_pack_quote(pk, "Sorcery Points")
    rep, _ = V6.parse(report(("[1]", "x", "supported", "  " + q.upper().replace(" ", "   ") + " ")))
    assert V6.messages(rep, V6.pack_text(pk)) == []


def test_section_lines_number_every_line():
    blocks = [{"section": {"title": "The Sorcerer class", "sub": "for {{short}}"}}, {"para": "One."},
              {"bullets": ["a", "b"]}, {"table": {"widths": [0.5, 0.5], "header": ["L", "F"], "rows": [["1", "x"]]}},
              {"callout": {"text": "c", "title": "T"}}]
    assert V6.section_lines(blocks) == ["[1] The Sorcerer class (for {{short}})", "[2] One.", "[3] - a", "[4] - b",
                                        "[5] L | F", "[6] 1 | x", "[7] T: c"]


# ---------------------------------------------------------------- in a generation: a contradiction is retried
GEN = output(blk("para", "Sorcerers carry their magic in the blood. " * 20),
             blk("table", header=["Level", "Feature"], rows=[["1", "Spellcasting"], ["2", "Font of Magic"]]),
             blk("h3", "Levels 1–2"), blk("para", "You learn cantrips and gain Sorcery Points. " * 10),
             blk("h3", "How it plays"), blk("para", "Stay at range and spend points with care. " * 10))


def many(*first, n=12):
    """A report with enough claims to have read the section: the given ones, then supported filler."""
    q = "Sorcery Points"
    return report(*first, *[(f"[{i}]", f"claim {i}", "supported", q) for i in range(len(first) + 1, n + 1)])


def test_a_contradicted_claim_is_retried_with_the_quote_and_then_passes(rules, pk, tmp_path):
    q = a_pack_quote(pk, "Sorcery Points")
    fake = Seq([GEN, many(("[2]", "wrong", "contradicted", q)), GEN, many(("[2]", "right", "supported", q))])
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    ctx = V.entry_context(rules, pk)
    ctx.claim_check = V6.checker(c, pk, lambda out: M.to_library_section(out, rules, RID)["blocks"])
    g = generate(c, pk, ctx, failed_dir=tmp_path / "failed")
    assert [a.outcome for a in g.attempts] == ["validation_failed", "ok"]
    lines = L.read(tmp_path / "ledger.jsonl")
    assert [x["task"] for x in lines] == ["claim-check", "library-guide", "claim-check", "library-guide"]
    assert len({x["run"] for x in lines}) == 1 and all(x["run"] for x in lines)
    retry = fake.sent[2]["messages"][-1]["content"]
    assert "V6 error at claim [2]" in retry and q in retry
    claim_req = fake.sent[1]
    assert claim_req["system"] == fake.sent[0]["system"][:-1]                 # the same pack, without its task
    assert "Your task" in fake.sent[0]["system"][-1]["text"]                   # layer: the same cached prefix
    assert claim_req["output_config"]["format"]["schema"] == V6.CLAIM_SCHEMA
    assert claim_req["output_config"]["effort"] == "medium"
    assert "# The section" in claim_req["messages"][0]["content"]


def test_unsupported_claims_never_fail(rules, pk, tmp_path):
    fake = Seq([GEN, many(("[2]", "dragons", "unsupported", ""))])
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    ctx = V.entry_context(rules, pk)
    ctx.claim_check = V6.checker(c, pk, lambda out: M.to_library_section(out, rules, RID)["blocks"])
    g = generate(c, pk, ctx, failed_dir=tmp_path / "failed")
    assert g.result.outcome == "ok" and [m.code for m in g.warnings if m.validator == "V6"] == ["unsupported"]


def test_a_broken_claim_report_is_a_warning_not_a_failure(rules, pk, tmp_path):
    c = client(tmp_path / "ledger.jsonl", tmp_path, Seq([GEN, "not json"]))
    ctx = V.entry_context(rules, pk)
    ctx.claim_check = V6.checker(c, pk, lambda out: M.to_library_section(out, rules, RID)["blocks"])
    g = generate(c, pk, ctx, failed_dir=tmp_path / "failed")
    assert g.result.outcome == "ok" and any("claim check failed" in m.why for m in g.warnings)


def test_cards_get_no_claim_check(rules, tmp_path, monkeypatch):
    from dnd_doc_builder.cli import main
    from dnd_doc_builder.generation import cards as K
    from dnd_doc_builder.generation import client as C
    from dnd_doc_builder.generation import run as R
    reply = json.dumps({"blocks": [blk("para", "Spend Sorcery Points to make spell slots, or turn a spell slot into "
                                               "Sorcery Points."), blk("tip", "Keep a few points spare for later.")],
                        "grounded_in": [], "reviewer_notes": ""})
    f = Fake(text=reply)
    monkeypatch.setattr(C.Client, "transport", lambda self: f)
    monkeypatch.setattr(K, "CACHE", tmp_path / "cards")
    monkeypatch.setattr(R, "FAILED", tmp_path / "failed")
    assert main(["claude", "card", "srd-5.2.1:class:sorcerer/font-of-magic", "--mode", "live"]) == 0
    assert len(f.sent) == 1


# ---------------------------------------------------------------- damage types, titles
def test_damage_types_come_from_the_rules_data(rules):
    assert V.damage_types(rules) == {"Acid", "Bludgeoning", "Cold", "Fire", "Force", "Lightning", "Necrotic",
                                     "Piercing", "Poison", "Psychic", "Radiant", "Slashing", "Thunder"}


@pytest.mark.parametrize("text, fails", [("The orb deals Gloom damage on a hit.", True),
                                         ("The orb deals Fire damage on a hit.", False),
                                         ("The orb deals Radiant damage, not Murk damage.", True)])
def test_an_invented_damage_type_fails(rules, pk, text, fails):
    ctx = V.entry_context(rules, pk)
    out = output(blk("para", text + " " + "Sorcerers carry their magic in the blood. " * 30))
    msgs = [m for m in V.validate(ctx, out) if m.validator == "V2" and m.level == "error" and "damage type" in m.why]
    assert bool(msgs) == fails


def test_a_subclass_section_is_titled_without_the(rules):
    from dnd_doc_builder.generation.schema import GenOutput
    out = GenOutput.model_validate(json.loads(output(blk("para", "x"))))
    assert M.to_library_section(out, rules, "srd-5.2.1:subclass:draconic-sorcery")["blocks"][0]["section"]["title"] \
        == "Draconic Sorcery"
    assert M.to_library_section(out, rules, RID)["blocks"][0]["section"]["title"] == "The Sorcerer class"


def test_the_largest_single_run(tmp_path):
    lines = [L.line(phase="3b", run="a", command="claude card", outcome="ok", cost_usd=0.01),
             L.line(phase="3b", run="b", command="claude library-guide", outcome="ok", cost_usd=0.05),
             L.line(phase="3b", run="b", command="claude library-guide", outcome="ok", cost_usd=0.02),
             L.line(phase="3b", run="c", command="claude card", outcome="ok", cost_usd=0.03)]
    assert L.largest_run(lines) == ("b", "claude library-guide", 2, 0.07)



# ---------------------------------------------------------------- density: a check that didn't read the section
def test_a_sparse_claim_check_is_run_again_line_by_line(rules, pk, tmp_path):
    q = a_pack_quote(pk, "Sorcery Points")
    fake = Seq([GEN, report(("[2]", "one claim", "supported", q)), many()])
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    ctx = V.entry_context(rules, pk)
    ctx.claim_check = V6.checker(c, pk, lambda out: M.to_library_section(out, rules, RID)["blocks"])
    g = generate(c, pk, ctx, failed_dir=tmp_path / "failed")
    assert g.result.outcome == "ok" and len(fake.sent) == 3
    nudge = fake.sent[2]["messages"][-1]["content"]
    assert "too few" in nudge and "line by line" in nudge


def test_a_check_sparse_twice_counts_as_not_run_and_fails_without_a_retry(rules, pk, tmp_path):
    q = a_pack_quote(pk, "Sorcery Points")
    one = report(("[2]", "one claim", "supported", q))
    fake = Seq([GEN, one, one, GEN, many()])
    c = client(tmp_path / "ledger.jsonl", tmp_path, fake)
    ctx = V.entry_context(rules, pk)
    ctx.claim_check = V6.checker(c, pk, lambda out: M.to_library_section(out, rules, RID)["blocks"])
    with pytest.raises(GenerationFailed, match="didn't run"):
        generate(c, pk, ctx, failed_dir=tmp_path / "failed")
    assert len(fake.sent) == 3                                # no regeneration for a checker's failure


def test_content_words_leave_out_headings():
    blocks = [{"section": {"title": "T", "sub": "s"}}, {"h3": "Levels one two"}, {"para": "a b c d"},
              {"bullets": ["e f", "g"]}]
    assert V6.content_words(blocks) == 7


# ---------------------------------------------------------------- 3c step 0: the counts in every writer's output
def test_the_v6_line_gives_the_claim_counts_and_the_words():
    """`claude guide` and `claude playbook` print this line after each section (cli._report)."""
    from types import SimpleNamespace
    rep = V6.ClaimReport(claims=[V6.Claim(location="blocks[0]", claim=c, verdict=v, quote="")
                                 for c, v in (("a", "supported"), ("b", "supported"), ("c", "unsupported"))],
                         reviewer_notes="")
    check = SimpleNamespace(reports=[(rep, [{"para": "one two three four five"}])])
    assert V6.summary(check) == "V6: 3 claims for 5 words (supported 2, contradicted 0, unsupported 1)"
    assert V6.summary(SimpleNamespace(reports=[])) == "V6: not run (an earlier check failed)"


def test_the_guide_writer_passes_its_claim_check_to_the_report():
    import inspect
    from dnd_doc_builder.generation import cli
    src = inspect.getsource(cli._write_slot)
    assert "_report(client, pk, g, dest, a.write, ctx.claim_check)" in src
