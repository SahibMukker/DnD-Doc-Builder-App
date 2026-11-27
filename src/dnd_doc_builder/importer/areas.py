"""The area calls (D18): one call per area, with that area's evidence, through the D17 gate.

Evidence is what an area reads: form fields' text (consent-scanned, lines naming a withheld party member
removed), pages (a one-page PDF with a gate receipt, or a downgraded page's text), and the notes
(`info.md`, the owner's). The request: the import task (task-import.md) and the area's instructions as
the cached system prompt; one user message with every piece of evidence, each labelled with its file,
page and field so the reply can cite it; the area's strict schema as the output format. Task `import`
in generation.yaml (effort medium); ledgered per call; replays in .cache/replays (real characters: never
committed). The client's guard refuses a page without its receipt and any text with a withheld name.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..generation.client import Meta
from ..generation.consent import Holds
from . import gate as G
from . import schema as S

HERE = Path(__file__).resolve().parent
TASK = HERE / "task-import.md"

AREA_TEXT = {
    1: "Area 1, identity, build and abilities: the character's name and short name, the player, the class, "
       "subclass and level, species, background, alignment, XP, faction, the rules edition the documents "
       "say they use, the six final ability scores, how the scores were made if stated, every ability score "
       "increase with what grants it, HP maximum, AC, speed, and the details (age, height, weight, eyes, "
       "hair, skin).",
    2: "Area 2, choices, spells and feats: proficient skills and saves, expertise, languages, tools, weapon "
       "masteries, the fighting style, every other feature option picked (feature: pick), every feat with "
       "the level it was taken at and what granted it (a feat named inside a species, background or class "
       "trait, such as \"Feat: Alert\" under a species, is a feat: list it in `feats`, not as a feature "
       "option), every ability score increase with what granted it (`ability` as str, dex, con, int, wis or "
       "cha; `amount` as a number; \"Charisma 18 -> 20\" is +2 Charisma; \"+1 to two scores\" without "
       "saying which is no increase you can list: say so in notes), every cantrip and prepared "
       "spell with what grants or prepares it; `marked`: `always` for an always-prepared spell, `suggested` "
       "when the documents mark it as suggested or new, else `chosen`.",
    3: "Area 3, equipment: every item the character carries, with its count, whether it's worn or held "
       "(`equipped`: yes or no), and a note (what it looks like, who gave it, \"(confirm)\" marks); the "
       "spellcasting focus; coins. An item listed as \"two shortswords\" is one item with count 2.",
    4: "Area 4, story and the play_intent proposal: personality traits, ideals, bonds, flaws, appearance, "
       "allies, treasure and keepsakes, the backstory as stages (stage: a short label; text: what happened), "
       "and how the documents say the character is played: `play_intent_text` (the role, the style, what "
       "comes first in a fight, what not to do, in the documents' words, at most five sentences), `must_use` "
       "(features, spells and feats the documents say to lean on, by name), `avoid` (what they say not to "
       "do). These become a proposal the player confirms.",
    5: "Area 5, the companion's stat block: the companion's name, size and type, AC, HP, speeds, the six "
       "ability scores, attacks, traits and actions, each with `basis` as the documents mark it (`DM` for the "
       "DM's stat block, `RAW` for the published rule, `\"\"` if unmarked), and every open question the "
       "documents list for the DM, word for word.",
}


@dataclass
class Evidence:
    kind: str                       # field | page | notes
    file: str
    page: int
    field: str = ""
    text: str = ""
    gate: G.Page | None = None      # a page's gate result
    lines_removed: int = 0
    secret: bool = False

    @property
    def where(self) -> str:
        """What a reply's `where` copies for a value from this evidence (schema.WHERE parses it)."""
        if self.kind == "field":
            return f"{self.file} p{self.page} / {self.field}"
        return f"{self.file} p{0 if self.kind == 'notes' else self.page}"

    @property
    def label(self) -> str:
        if self.kind == "field":
            return f"[form field] where: {self.where}"
        if self.kind == "notes":
            return f"[notes] where: {self.where}"
        how = "the page itself" if self.gate is not None and self.gate.result == "pdf" else "the page's text"
        return f"[page, {how}] where: {self.where}"


def content(evidence: list[Evidence], area: int, fields=None) -> list[dict]:
    blocks = []
    for e in evidence:
        if e.kind == "page" and e.gate is not None and e.gate.result == "pdf":
            blocks.append({"type": "text", "text": e.label})
            blocks.append(G.document_block(e.gate))
        else:
            blocks.append({"type": "text", "text": f"{e.label}\n{e.text}"})
    only = f" This call returns only these of its fields: {', '.join(fields)} (and notes)." if fields else ""
    blocks.append({"type": "text", "text": f"Read {AREA_TEXT[area]}{only} Return the JSON object."})
    return blocks


def request(client, area: int, evidence: list[Evidence], part: int = 0) -> dict:
    system = [{"type": "text", "text": TASK.read_text(encoding="utf-8"), "cache_control": {"type": "ephemeral"}}]
    fields = S.PARTS[area][part]
    return client.request("import", system, [{"role": "user", "content": content(evidence, area, fields)}],
                          S.schema(area, part))


def meta(slug: str, area: int, campaign: str | None, withheld, part: int = 0, fixture: bool = False) -> Meta:
    """A real character's import holds the character (and its campaign) for the consent check; an invented
    fixture holds nothing real, and its replays may be committed (shareable)."""
    holds = Holds(characters=[(slug, fixture)], campaigns=[(campaign, fixture)] if campaign else [])
    return Meta("import", f"{slug}:area{area}.{part}", holds, [], fixture, list(withheld), ["import"])


def call(client, slug, area, evidence, campaign, withheld, fixture=False, keys=None):
    """(the area's reply or None, why, [the parts' Results]): one call per part (schema.PARTS), merged.
    keys: {part: replay key} of the run being replayed: with --replay, each part's reply is the one that
    run recorded (its key), not one found by today's request, so a prompt change never changes a
    signed-off import. The guard still runs on today's request first."""
    from ..generation.client import Result, text_of
    texts, results = [], []
    for part in range(len(S.PARTS[area])):
        req = request(client, area, evidence, part)
        m = meta(slug, area, campaign, withheld, part, fixture)
        key = (keys or {}).get(part)
        if client.mode == "replay" and key:
            client._guard(req, m)
            resp = client.store.load(key)["response"]
            r = Result(text_of(resp), resp.get("stop_reason"), resp.get("usage") or {}, 0.0, None, "ok",
                       response=resp, key=key)
        else:
            r = client.call(req, m)
        results.append(r)
        texts.append(r.text)
        if r.outcome != "ok":
            return None, f"part {part}: {r.outcome}", results
    out, why = S.merge(area, texts)
    return out, why, results
