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
    assert STYLE.startswith("---\nversion: 1\n---\n") and P.style_version() == 1
    rules = load_rules()
    for task in P.TASK_FILES:
        assert "# Style guide" in P.static_layer(task, rules)[0]


def test_the_style_guide_covers_what_step_4_asks_for():
    for heading in ("## Voice and person", "## Sentences and paragraphs", "## Layouts that work", "## Naming rules",
                    "## Numbers", "## Spelling and characters", "## Never"):
        assert heading in STYLE
    for point in ("turn plan", "Canadian spelling", "Never invent a rule", "only the DM can make", "No filler",
                  "is a template, never typed"):
        assert point in STYLE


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
