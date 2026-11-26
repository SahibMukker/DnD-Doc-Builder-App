"""Phase 3b step 4: the style guide (generation/style.md). It's versioned, it's in every pack's
static layer, and it quotes none of Elias's text and names nothing about him (D12). Elias's tests
read his folder and campaign by path at run time and skip without them; this file holds no name."""
from __future__ import annotations

import re
from pathlib import Path

from conftest import ELIAS_SLUG
from dnd_doc_builder.content_yaml import load
from dnd_doc_builder.generation import pack as P
from dnd_doc_builder.generation.consent import name_pattern
from dnd_doc_builder.rules.loader import load_rules

STYLE = P.STYLE.read_text(encoding="utf-8")
RUN = 6          # words: a run this long shared with Elias's text counts as a quote


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", t.lower().replace("’", "'"))


def test_the_style_guide_has_a_version_and_is_in_every_static_layer():
    assert STYLE.startswith("---\nversion: 6\n---\n") and P.style_version() == 6
    rules = load_rules()
    assert "# Style guide" in P.static_layer(rules)[0]
    for task in P.TASK_FILES:                     # step 10d: one shared static layer; the task's own after it
        assert "# Style guide" not in P.task_layer(task) and P.TASK_FILES[task]


def test_the_style_guide_covers_what_step_4_asks_for():
    for heading in ("## Voice and person", "## Sentences and paragraphs", "## Layouts that work", "## Naming rules",
                    "## Numbers", "## Spelling and characters", "## Never"):
        assert heading in STYLE
    for point in ("turn plan", "Canadian spelling", "Never invent a rule", "ask the DM only about", "No filler",
                  "is a template, never typed"):
        assert point in STYLE


def test_version_2s_rules():
    assert "two uses" not in STYLE.replace('("two uses", "twice per Long Rest")', "")   # only as what not to write
    assert "-ize, not -ise" in STYLE and "organize" in STYLE and "organise" not in STYLE and "personalised" not in STYLE
    assert "a level 3 spell slot" in STYLE and "level 1+ slots" in STYLE
    assert "third-level" not in STYLE.replace('Not "third-level slot"', "")
    assert "four rows: Action, Bonus action, Reaction and Movement" in STYLE and "Any time" not in STYLE
    assert STYLE.count("free action") == 1 and "never write the phrase" in STYLE
    assert "exactly as the pack states it" in STYLE and "only about what the pack leaves open" in STYLE
    assert "Choices at the next 2 choice levels" in STYLE


def test_the_style_guide_quotes_none_of_elias(content_1b):
    folder = content_1b / "characters" / ELIAS_SLUG
    mine = _words(STYLE)
    runs = {tuple(mine[i:i + RUN]) for i in range(len(mine) - RUN + 1)}
    shared = set()
    for f in sorted(folder.glob("v2/*.yaml")) + sorted(folder.glob("guide/*.yaml")):
        w = _words(f.read_text(encoding="utf-8"))
        shared |= {" ".join(w[i:i + RUN]) for i in range(len(w) - RUN + 1) if tuple(w[i:i + RUN]) in runs}
    assert not shared, f"{len(shared)} run(s) of {RUN} words shared with Elias's documents"


def test_the_style_guide_names_nothing_about_elias(content_1b, private_rules):
    d = load(content_1b / "characters" / ELIAS_SLUG / "character.yaml").data
    names = {d.get("name"), d.get("short_name"), *(x.get("name") for x in d.get("companions") or [])}
    names |= set(d["name"].split())
    camp = load(content_1b / "campaigns" / d["campaign"] / "campaign.yaml").data
    names |= {d["campaign"], camp.get("name")}
    names |= {p.get("character") for p in camp.get("party") or []} | {p.get("player") for p in camp.get("party") or []}
    terms = camp.get("terms") or {}
    names |= {str(k) for k in terms} | {str(v) for v in terms.values() if len(str(v).split()) <= 3}
    names |= set(P.character_pack(P.locate(ELIAS_SLUG), "guide.combat").withheld)
    names = {n for n in names if n and len(n) >= 3}
    hit = name_pattern(names).search(STYLE)
    assert hit is None, "the style guide names something from Elias's folder or campaign"


def test_version_3s_rules():
    for point in ('"Off your turn: ...".', "a use or a bonus action before a spell slot", '"Upside:" and "Downside:"',
                  'never "if proficient"', "any creature the DM controls, NPCs included",
                  "Never advise dropping Concentration", "Never reserve a slot level for one spell",
                  '("keep your DC at X or higher")'):
        assert point in STYLE, point


def test_version_4s_rules():
    """D16: sections follow the playbook and never restate its decisions as alternatives."""
    for point in ("every section follows its decisions", "Never restate it as one option among others",
                  "the recommendation at the end is the playbook's pick", "The playbook holds decisions, not rules"):
        assert point in STYLE, point
