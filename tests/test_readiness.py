"""Phase 3c step 7: the playbook gate (D21, D19; generation/readiness.py). Pending rulings, `verified:
memory` entries the pack uses, and a proposed story or intent hold the playbook and the sections before
any call; a `blocks: build` ruling holds only the non-draft builds. Offline, on a copy of Wren."""
from __future__ import annotations

import shutil

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump, load
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation import readiness as G
from test_generation_guide import FIX, fake, wren   # noqa: F401  (the fixture)


def edit(folder, fn):
    d = load(folder / "character.yaml").data
    fn(d)
    (folder / "character.yaml").write_bytes(dump(d).encode("utf-8"))


def subject(folder, rules=FIX / "rules"):
    return P.Subject("wren-example", folder, True, [FIX / "library"], [FIX / "campaigns"], [rules])


PENDING = {"about": "fixture:class:warden/kindle", "by": "dm", "text": "Does Kindle need a free hand?",
           "status": "pending", "date": "2026-11-28"}
BUILD_ONLY = {"about": "abilities", "by": "dm", "text": "How were the scores set?", "status": "pending",
              "date": "2026-11-28", "blocks": "build"}
SETTLED = {"about": "fixture:spell:spark", "by": "dm", "text": "Spark works underwater.", "date": "2026-11-28"}


def test_wren_waits_for_nothing(wren, capsys):
    assert G.waits(subject(wren)) == []
    assert main(["claude", "ready", "wren-example"]) == 0
    out = capsys.readouterr().out
    assert "wait for 0 item(s)" in out and "draft builds: allowed" in out


def test_a_pending_ruling_holds_the_playbook_and_the_sections_before_any_call(wren, monkeypatch, capsys):
    edit(wren, lambda d: d.__setitem__("rulings", [PENDING, BUILD_ONLY, SETTLED]))
    ws = G.waits(subject(wren))
    assert [(w.what, w.about, w.blocks) for w in ws] == [("ruling", PENDING["about"], "playbook"),
                                                        ("ruling", "abilities", "build")]
    assert [w.about for w in G.playbook_waits(subject(wren))] == [PENDING["about"]]
    f = fake(monkeypatch, [])
    assert main(["claude", "playbook", "wren-example", "--mode", "live"]) == 1
    err = capsys.readouterr().err
    assert "1 item(s) hold the playbook" in err and "Does Kindle need a free hand?" in err
    assert "How were the scores set?" not in err                      # blocks: build doesn't hold it
    assert main(["claude", "guide", "wren-example", "--mode", "live", "--section", "guide.intro"]) == 1
    assert "1 item(s) hold the sections" in capsys.readouterr().err
    assert f.sent == []
    assert main(["claude", "ready", "wren-example"]) == 1
    out = capsys.readouterr().out
    assert "non-draft builds also wait for 1 ruling(s)" in out and "draft builds: allowed (2 ruling(s) pending)" in out


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_a_ruling_that_only_explains_a_stored_value_holds_only_the_non_draft_build(wren, capsys):
    edit(wren, lambda d: d.__setitem__("rulings", [BUILD_ONLY]))
    lines, ready = G.report(subject(wren))
    assert ready and lines[0].endswith("wait for 0 item(s)") and "[ruling] abilities" in lines[2]
    assert G.refuse_unless_ready(subject(wren), "playbook") is None


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_a_verified_memory_entry_the_pack_uses_holds_the_playbook(wren, tmp_path):
    rules = tmp_path / "rules"
    shutil.copytree(FIX / "rules", rules)
    p = rules / "spells.yaml"
    entries = load(p).data
    for e in entries:
        if e["id"] == "spark":
            e["verified"] = "memory"
    p.write_bytes(dump(entries).encode("utf-8"))
    ws = G.waits(subject(wren, rules))
    assert [(w.what, w.about, w.blocks) for w in ws] == [("memory", "fixture:spell:spark", "playbook")]
    assert "Spark is verified: memory" in ws[0].text


@pytest.mark.slow  # 3c: moved out of the quick suite (its budget); the full suite runs it
def test_a_proposed_story_or_intent_holds_the_playbook(wren):
    def propose(d):
        d["story"]["status"] = "proposed"
        d["play_intent"] = {"text": "Light the way.", "status": "proposed"}
    edit(wren, propose)
    assert [w.what for w in G.waits(subject(wren))] == ["story", "play_intent"]


def test_memory_entries_name_each_entry_once_from_its_features():
    class E:
        def __init__(self, src, kind, id_, verified):
            self.source, self.kind, self.id, self.verified, self.name = src, kind, id_, verified, id_

    class Rules:
        data = {("subclass", "drake"): E("bk", "subclass", "drake", "memory"),
                ("spell", "spark"): E("bk", "spell", "spark", "book"),
                ("boon", "mark"): E("hb", "boon", "mark", None)}

        def get(self, kind, id_):
            return self.data.get((kind, id_))

    ids = ["bk:subclass:drake/companion", "bk:subclass:drake", "bk:subclass:drake/gift", "bk:spell:spark",
           "hb:boon:mark", "other:spell:spark", "not-an-id"]
    assert [k for k, _ in G.memory_entries(Rules(), ids)] == ["bk:subclass:drake"]


def test_a_non_draft_build_waits_for_every_pending_ruling(wren, tmp_path):
    import pytest
    from dnd_doc_builder.content_yaml import ContentError
    from dnd_doc_builder.render import build_documents, refuse_pending_rulings
    refuse_pending_rulings(wren)                                       # none pending: nothing to refuse
    edit(wren, lambda d: d.__setitem__("rulings", [BUILD_ONLY, SETTLED]))
    with pytest.raises(ContentError, match=r"1 ruling\(s\) pending \(D21\)") as e:
        build_documents(wren, tmp_path / "out", library_dirs=[FIX / "library"], campaign_dirs=[FIX / "campaigns"],
                        private_rules=[FIX / "rules"])
    assert "How were the scores set?" in str(e.value) and not (tmp_path / "out").exists()
