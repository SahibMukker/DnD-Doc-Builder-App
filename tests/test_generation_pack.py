"""Phase 3b step 2: the grounding pack (generation/pack.py). Wren (invented) needs no resources;
Elias's pack reads them by path and skips without them. No API calls."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation.consent import Holds, name_pattern
from dnd_doc_builder.paths import resources_dir
from dnd_doc_builder.rules.loader import load_rules

from conftest import ELIAS_SLUG

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"

# every file opened while a pack is built (an audit hook: it sees opens from any library)
OPENED: list = []
_watch = [False]


def _audit(event, args):
    if _watch[0] and event == "open" and args and isinstance(args[0], (str, bytes, Path)):
        OPENED.append(str(args[0]))


sys.addaudithook(_audit)


def watched(fn, *a, **kw):
    OPENED.clear()
    _watch[0] = True
    try:
        return fn(*a, **kw)
    finally:
        _watch[0] = False


def make_wren(dst: Path) -> P.Subject:
    assert main(["characters", "new", "wren-example", "--answers", str(FIXTURES / "answers" / "wren-level5.yaml"),
                 "--out", str(dst), "--private", str(FIXTURES / "rules"), "--campaigns", str(FIXTURES / "campaigns")]) == 0
    return P.Subject("wren-example", dst / "wren-example", True, [FIXTURES / "library"], [FIXTURES / "campaigns"],
                     [FIXTURES / "rules"])


@pytest.fixture(scope="module")
def wren(tmp_path_factory):
    return make_wren(tmp_path_factory.mktemp("wren-a"))


@pytest.fixture(scope="module")
def wren_pack(wren):
    return watched(P.character_pack, wren, "guide.combat")


# ---------------------------------------------------------------- determinism
def test_the_pack_is_deterministic_and_holds_no_path(wren, wren_pack, tmp_path):
    again = P.character_pack(wren, "guide.combat")
    assert again.to_json() == wren_pack.to_json()
    other = make_wren(tmp_path / "elsewhere")                 # the same character in another folder
    assert P.character_pack(other, "guide.combat").to_json() == wren_pack.to_json()
    assert str(wren.folder) not in wren_pack.to_json() and "tmp" not in wren_pack.to_json().lower()


def test_the_layers_and_their_breakpoints(wren_pack):
    """Step 10d: the shared layers first (static, then the subject), the task's own after them, so
    every task (and V6 / V7, which leave the task layer out) shares one cached prefix."""
    assert [l.name for l in wren_pack.layers] == ["static", "subject", "task", "section"]
    system = wren_pack.system()
    assert [b.get("cache_control") for b in system] == [{"type": "ephemeral"}] * 3
    assert [b["text"] for b in system] == [wren_pack.layer(x) for x in ("static", "subject", "task")]
    assert wren_pack.messages() == [{"role": "user", "content": wren_pack.layer("section")}]
    assert wren_pack.system("1h")[0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert wren_pack.system(task=False) == system[:2]
    # the shared layers are long enough to cache (Sonnet 5.5: 512 tokens)
    assert wren_pack.layers[0].tokens > 512 and wren_pack.layers[1].tokens > 512


def test_every_task_shares_the_static_layer(wren):
    packs = [P.character_pack(wren, s) for s in ("guide.combat", "v2.your-turn", "playbook")]
    packs.append(P.entry_pack(load_rules(), "srd-5.2.1:class:sorcerer/font-of-magic"))
    assert len({pk.layer("static") for pk in packs}) == 1
    assert len({pk.layer("task") for pk in packs}) == 4          # guide-section, v2-section, playbook, card
    a, b = packs[0], packs[1]                                    # two tasks of one character: one subject cache
    assert a.layer("subject") == b.layer("subject") and a.layer("task") != b.layer("task")


def test_what_the_layers_hold(wren_pack):
    static, subject, task, section = (l.text for l in wren_pack.layers)
    for part in ("# How your output is checked", "Template names", "srd-5.2.1:rule:concentration",
                 "srd-5.2.1:condition:prone", "srd-5.2.1:rule:somatic-s", "# Style guide"):
        assert part in static
    for part in ("# Your task: a section of one character's guide", "# What you return"):
        assert part in task and part not in static
    assert "Wren" not in static                                 # the static layer is the same for every character
    for part in ("# The character (character.yaml", "Raised on a river ferry.", "# Resolver output",
                 "# Template values for this character", "fixture:class:warden/ward-techniques/bright-ward",
                 "# Warden class table", "# The campaign (hollow", "# Exemplars (approved sections, for style only)\n(none)"):
        assert part in subject
    assert section.startswith("Write: guide.combat.") and "Length: 300 to 650 words." in section
    assert "Playing in combat" not in section                   # the slot's own section isn't an "other section"
    assert "srd-5.2.1:rule:concentration" in wren_pack.rules_ids and "fixture:spell:spark" in wren_pack.rules_ids


def test_wren_holds_nothing_from_the_resources_folder(wren_pack):
    res = str(resources_dir())
    assert OPENED and not [p for p in OPENED if p.startswith(res)]
    assert wren_pack.holds == Holds(characters=[("wren-example", True)], campaigns=[("hollow", True)])
    assert not wren_pack.holds.real and wren_pack.shareable


def test_no_pack_reads_a_pdf(wren_pack):
    assert OPENED and not [p for p in OPENED if p.lower().endswith(".pdf")]
    rules = load_rules()
    watched(P.entry_pack, rules, "srd-5.2.1:class:sorcerer/metamagic/quickened-spell")
    assert OPENED and not [p for p in OPENED if p.lower().endswith(".pdf")]


# ---------------------------------------------------------------- cards and library guide sections
def test_a_card_pack_has_the_entry_and_no_character():
    rules = load_rules()
    pk = P.entry_pack(rules, "srd-5.2.1:class:sorcerer/metamagic/quickened-spell")
    assert [l.name for l in pk.layers] == ["static", "class", "subject", "task", "section"]
    assert [b.get("cache_control") for b in pk.system()] == [{"type": "ephemeral"}] * 4      # the API's limit
    owner, subject = pk.layers[1].text, pk.layers[2].text
    assert owner.startswith("# The Sorcerer class: its features up to level 5")
    assert "# Feature srd-5.2.1:class:sorcerer/font-of-magic" in owner and "# Sorcerer class table" in owner
    assert "# Option srd-5.2.1:class:sorcerer/metamagic/twinned-spell" in owner
    assert "srd-5.2.1:class:sorcerer/sorcery-incarnate" not in pk.rules_ids          # level 7: not yet
    assert "# The card's option (srd-5.2.1:class:sorcerer/metamagic/quickened-spell)" in subject
    assert "# The card's feature (srd-5.2.1:class:sorcerer/metamagic)" in subject
    assert "character.yaml" not in subject and pk.holds == Holds() and pk.shareable and pk.task == "card"
    # every card of one owner shares the static and class layers (one cache)
    other = P.entry_pack(rules, "srd-5.2.1:class:sorcerer/font-of-magic")
    assert other.layers[1].text == owner and other.layers[0].text == pk.layers[0].text
    g = P.entry_pack(rules, "srd-5.2.1:subclass:draconic-sorcery", "library-guide")
    assert "# Feature srd-5.2.1:subclass:draconic-sorcery/draconic-resilience" in g.layers[1].text
    assert "# Spell srd-5.2.1:spell:chromatic-orb" in g.layers[1].text            # its always-prepared spells
    assert g.task == "library-guide"


def test_a_private_card_pack_isnt_shareable(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "feat.yaml").write_text(dump({
        "id": "lantern-oath", "kind": "feat", "name": "Lantern Oath", "source": "phb-2024", "page": 10,
        "verified": "memory", "category": "origin", "text": ["You keep a lantern lit."]}), encoding="utf-8")
    rules = load_rules(private=[tmp_path / "x"])
    pk = P.entry_pack(rules, "phb-2024:feat:lantern-oath")
    assert "phb-2024:feat:lantern-oath" in pk.rules_ids and not pk.shareable      # its replay stays in .cache
    assert P.entry_pack(rules, "srd-5.2.1:species:human", "library-guide").shareable


# ---------------------------------------------------------------- consent: leaving names out
def test_leave_out_drops_every_item_that_names_an_unconsented_character():
    camp = {"name": "Camp", "party": [{"character": "Ann", "player": "A"}, {"character": "Bo"}],
            "house_rules": ["Ann may reroll once.", "Bo keeps the map.", "Short rests take an hour."],
            "terms": {"town": "Mill", "secret": "Bo's sister lives in Mill."}, "tone": "Grim."}
    out, n = P.leave_out(camp, ["Bo"])
    assert n == 3
    assert out == {"name": "Camp", "party": [{"character": "Ann", "player": "A"}],
                   "house_rules": ["Ann may reroll once.", "Short rests take an hour."], "terms": {"town": "Mill"},
                   "tone": "Grim."}
    assert P.leave_out(camp, ["Bob"])[1] == 0                   # whole words only


def test_elias_pack_names_only_consented_characters(content_1b, private_rules):
    pk = watched(P.character_pack, P.locate(ELIAS_SLUG), "v2.concentration")
    # names come from the resources folder at run time: this file holds none of them
    from dnd_doc_builder.generation.consent import load_register
    reg = load_register()
    campaign = load(P.locate(ELIAS_SLUG).folder / "character.yaml").data["campaign"]
    assert pk.holds.campaigns == [(campaign, False)]
    assert pk.holds.characters[0] == (ELIAS_SLUG, False)
    others = {s for s, _ in pk.holds.characters[1:]}
    assert others and all("api" in reg.characters[s].scope for s in others) and ELIAS_SLUG not in others
    assert pk.dropped >= 1 and pk.withheld and name_pattern(pk.withheld).search(pk.to_json()) is None
    assert not pk.shareable and not [p for p in OPENED if p.lower().endswith(".pdf")]
    assert "# Exemplars (approved sections, for style only)\n(none)" in pk.layers[1].text      # D12
    assert "srd-5.2.1:rule:concentration" in pk.focus


# ---------------------------------------------------------------- exemplars (D12)
def test_an_exemplar_appears_only_when_allowed(tmp_path, wren):
    ex = tmp_path / "approved.yaml"
    ex.write_text("- para: An approved section.\n", encoding="utf-8")
    assert P.exemplars(P.Subject("other-character", tmp_path, False, [], [], [], [ex])) == ["- para: An approved section.\n"]
    assert P.exemplars(P.Subject(ELIAS_SLUG, tmp_path, False, [], [], [], [ex])) == []      # never for Elias
    assert P.exemplars(P.Subject("wren-example", tmp_path, True, [], [], [], [ex])) == []    # nor a fixture


# ---------------------------------------------------------------- the command
def test_claude_pack_writes_json_and_makes_no_call(tmp_path, capsys):
    assert main(["claude", "pack", "srd-5.2.1:class:ranger/favored-enemy", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "static ~" in out and "subject ~" in out and "section ~" in out and "shareable" in out
    assert (tmp_path / "srd-5.2.1_class_ranger_favored-enemy.json").is_file()


# ---------------------------------------------------------------- the template catalogue
def test_the_catalogue_covers_the_evaluator(wren):
    from dnd_doc_builder.characters.layouts import context_for
    from dnd_doc_builder.common import TEMPLATE_HELPERS, Character
    from dnd_doc_builder.generation.templates import CATALOGUE, HELPERS
    ch = Character(wren.folder, library_dirs=wren.library_dirs, campaign_dirs=wren.campaign_dirs)
    context_for(ch, load_rules(private=wren.private))
    ns = set(ch.ns())
    listed = {n.split(".")[0].split("[")[0] for n, _, _ in CATALOGUE}
    official = {"attacks_text", "proficiencies_text", "equipment_text", "features_text", "backstory_text"}
    assert ns - listed - official - TEMPLATE_HELPERS - {"warden_level"} == set()
    assert listed - {"<class>_level"} <= ns                       # nothing listed that doesn't exist
    assert {h.split("(")[0] for h, _ in HELPERS} | {"max", "min", "floor", "ceil"} >= TEMPLATE_HELPERS - {"max", "min", "floor", "ceil"}


def test_the_character_load_is_cached_until_a_file_changes(tmp_path):
    """Step 14: _load is memoized on the files' path, size and mtime; an edit is seen at once."""
    subj = make_wren(tmp_path / "w")
    a = P.character_layer(subj)[0]
    assert P.character_layer(subj)[0] == a                                    # the same files: the same layer
    p = subj.folder / "character.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("Raised on a river ferry.", "Raised on a canal barge."),
                 encoding="utf-8")
    b = P.character_layer(subj)[0]
    assert "Raised on a canal barge." in b and "Raised on a river ferry." not in b
    d1 = P._load(subj)[0]
    d1["name"] = "changed by a caller"
    assert P._load(subj)[0]["name"] != "changed by a caller"                  # each caller gets a copy
