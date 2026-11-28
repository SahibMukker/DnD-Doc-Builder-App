"""The five validators. Each returns structured messages (validator, location, what, why, level),
so a retry can send them back. Errors fail the output; warnings are listed for the reviewer.

  V1 grounding  every `grounded_in` id exists in the rules layers and is in the pack. The ids V2
                finds by name are compared with it: a difference is a warning.
  V2 names      a lexicon of every name in the rules layers (entries, features, traits, options),
                matched case-sensitively on whole words, longest first. A name none of whose
                entries is in the pack fails. No allow-list: every rule of play and condition is in
                every pack's static layer. A single capitalised word at the start of a sentence,
                item or cell (Shield, Light, Command as ordinary words) is only a warning when it
                isn't in the pack, unless it's bold or italic. A Title-Case phrase that is no name
                in the pack (rules, the character, companions, places, campaign terms) fails when it
                has two or more words and stands mid-sentence or in bold; a bullet's bold lead-in
                (ending in a full stop) and headings are exempt. Single capitalised words, and
                phrases at the start of a sentence in plain text, are warnings.
  V3 numbers    templates out, then:
                - a dice expression (with its + N) must appear in the pack's rules text;
                - a number in a derived-value context (after a signed + / -, DC, AC, to hit /
                  attack, HP / hit points, modifier, proficiency bonus; a count of slots, uses,
                  charges, attacks or Hit Point Dice) that equals one of the character's derived
                  values fails: it must be a template. In the counts, the words one to twenty do
                  too, and once / twice / thrice per rest;
                - every other number must appear in the pack (rules text or character data);
                - const(N) passes only when N is in the pack's rules text; a template with no
                  name in it ({{15}}) fails.
  V4 form       the schema, the target's kinds and fields (mapper.form_problems), Markdown-lite and
                the markup allowlist, every template evaluating (for this character; a card against
                the template names a card may use), the length budget in words.
  V5 build      a base-layout character: a draft build with the piece in place has no check_math
                mention the build without it doesn't have, apart from numbers written as const(N).
                Cards are built in step 5's smoke builds; other characters (no named slots) get a
                warning that V5 didn't run.
"""
from __future__ import annotations

import ast
import math
import re
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..common import SKILLS, TEMPLATE_RE, TemplateError, _Attr, _half, num, safe_eval, sgn
from ..markdown_lite import MarkdownError, MarkupError, md_to_rl, tokens
from . import mapper as M
from .schema import GenOutput, parse_output


@dataclass(frozen=True)
class Message:
    validator: str           # V1 .. V5
    location: str            # blocks[2].items[1], grounded_in[0], build
    what: str
    why: str
    level: str = "error"     # error | warning
    code: str = ""           # pack-gap: a rules name the pack lacks (no retry); tip-repeat: sent back on a retry

    def __str__(self):
        return f"{self.validator} {self.level} at {self.location}: {self.what} ({self.why})"

    def to_data(self) -> dict:
        return {"validator": self.validator, "location": self.location, "what": self.what, "why": self.why,
                "level": self.level, **({"code": self.code} if self.code else {})}


def errors(msgs) -> list:
    return [m for m in msgs if m.level == "error"]


def pack_gaps(msgs) -> list:
    """Errors that name a rules entry the pack doesn't hold: a retry can't fix them, the pack must."""
    return [m for m in msgs if m.level == "error" and m.code in ("pack-gap", "claims-sparse")]


# ---------------------------------------------------------------- what the validators are given
@dataclass
class Context:
    pack: object                       # pack.Pack
    rules: object                      # rules.loader.Rules (the pack's rules: private / campaign layers too)
    spec: dict                         # the slots.yaml spec
    ch: object = None                  # common.Character (character pieces; base context applied)
    subject: object = None             # pack.Subject (V5's build)
    columns: tuple = ()                # a card's class table columns (col.<x> templates)
    layout: object = None              # characters.layouts.LayoutContext (base-layout characters)
    card_check: object = None          # cards: check-library on the mapped card (cards.card_check)
    claim_check: object = None         # sections: V6, the claim check (claims.checker); a second call
    swap: str | None = None            # a non-base character's dry run: the approved file the piece stands for
    _cache: dict = field(default_factory=dict)

    @property
    def target(self) -> str:
        return M.target_of(self.spec)


def character_context(subject, pack) -> Context:
    from ..characters.layouts import context_for, uses_base
    from . import pack as P
    *_, (d, c, rules, r, ch) = P.character_layer(subject)
    layout = context_for(ch, rules) if uses_base(subject.folder) else None
    return Context(pack, rules, P.slot_specs()[pack.slot], ch, subject, layout=layout,
                   swap=(subject.swaps or {}).get(pack.slot))


def entry_context(rules, pack) -> Context:
    from ..rules.check import resolve_rules_id
    from . import pack as P
    e, _ = resolve_rules_id(rules, pack.target)
    k = e if e.kind == "class" else rules.get("class", e.parent) if e.kind == "subclass" else None
    cols = tuple(c.key for c in k.table_columns) if k is not None else ()
    return Context(pack, rules, P.slot_specs()[pack.slot], columns=cols)


# ---------------------------------------------------------------- the pack's text
RULES_HEADINGS = ("Rules of play and conditions", "Rules entries", "The owner entry", "The feature", "The option",
                  "The card's feature", "The card's option", "Option ",
                  "Feature ", "Spell ", "Class and subclass features", "Choices at the next")


def _chunks(text):
    return re.split(r"(?m)^(?=# )", text)


def rules_text(pack) -> str:
    """The pack's rules text: the static layer's rules of play and conditions, and the subject
    layer's rules entries and class table (not the character's own data, not the campaign text)."""
    out = []
    for layer in [l for l in pack.layers if l.name != "section"]:
        for c in _chunks(layer.text):
            head = c[2:].split("\n", 1)[0]
            if head.startswith(RULES_HEADINGS) or "class table" in head:
                out.append(c)
    return "\n".join(out)


EDITIONS = {"2014", "2024"}      # the rules editions, named in player text ("under the 2014 rules")
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\d])")
DICE_RE = re.compile(r"(?<![\w])(\d*)d(\d+)(?:\s*([+\-−])\s*(\d+)(?![\d]))?(?![\w])")


def _norm_dice(m) -> str:
    s = f"{m.group(1)}d{m.group(2)}"
    if m.group(3):
        s += f"{'-' if m.group(3) in '-−' else '+'}{m.group(4)}"
    return s


def pack_numbers(ctx) -> tuple[set, set, set]:
    """(numbers in the rules text, numbers anywhere in the rules text or character data, dice in the
    rules text)."""
    if "numbers" not in ctx._cache:
        rt = rules_text(ctx.pack)
        subject = "\n".join(l.text for l in ctx.pack.layers if l.name in ("class", "subject"))
        rnums = {_n(x) for x in NUM_RE.findall(rt)}
        allnums = rnums | {_n(x) for x in NUM_RE.findall(subject)} | EDITIONS
        dice = {_norm_dice(m) for m in DICE_RE.finditer(rt)}
        dice |= {f"d{m.group(2)}" for m in DICE_RE.finditer(rt)}
        ctx._cache["numbers"] = (rnums, allnums, dice)
    return ctx._cache["numbers"]


def _n(x: str) -> str:
    return str(int(x)) if "." not in x else x


# ---------------------------------------------------------------- walking the output's text
def fields(out: GenOutput):
    """(location, text, is a heading) for every filled text field."""
    for i, b in enumerate(out.blocks):
        loc = f"blocks[{i}]"
        if b.text:
            yield f"{loc}.text", b.text, b.kind in ("h3", "subhead")
        if b.title:
            yield f"{loc}.title", b.title, True
        for j, x in enumerate(b.items):
            yield f"{loc}.items[{j}]", x, False
        for j, x in enumerate(b.header):
            yield f"{loc}.header[{j}]", x, True
        for r, row in enumerate(b.rows):
            for c, x in enumerate(row):
                yield f"{loc}.rows[{r}][{c}]", x, False


def plain(text: str, tpl="§") -> tuple[str, list[bool], list[str]]:
    """(the text without Markdown-lite markers, templates as `tpl`; a per-character flag: inside
    bold or italic; the template expressions). Bad Markdown-lite: the raw text (V4 reports it)."""
    try:
        toks = tokens(text)
    except MarkdownError:
        return text, [False] * len(text), [m.group(1) for m in TEMPLATE_RE.finditer(text)]
    out, flags, exprs, emph = [], [], [], set()
    for t in toks:
        if t[0] == "text":
            out.append(t[1])
            flags += [bool(emph)] * len(t[1])
        elif t[0] == "tpl":
            out.append(tpl)
            flags += [bool(emph)] * len(tpl)
            exprs.append(t[1])
        elif t[0] == "br":
            out.append("\n")
            flags.append(False)
        else:
            emph ^= {t[0]}
    return "".join(out), flags, exprs


# ---------------------------------------------------------------- V2's lexicon
def _apos(s: str) -> str:
    """Curly apostrophes as straight ones (same length: positions don't move)."""
    return s.replace("’", "'").replace("‘", "'")


def lexicon(rules) -> dict:
    """{name: {rules_id, ...}} for every entry, feature, trait and option in the rules layers."""
    from .pack import _rid
    lex: dict = {}

    def add(name, rid):
        if name:
            lex.setdefault(_apos(name), set()).add(rid)
    for e in rules.all():
        rid = _rid(e)
        add(e.name, rid)
        if e.kind in ("rule", "condition"):              # Opportunity Attack(s), Bonus Action(s)
            add(e.name[:-1] if e.name.endswith("s") else e.name + "s", rid)
        feats = list(getattr(e, "features", []) or []) + list(getattr(e, "traits", []) or [])
        lists = {}
        for f in feats:
            if not hasattr(f, "name"):
                continue
            add(f.name, f"{rid}/{f.id}")
            for ch in getattr(f, "choices", []) or []:
                for o in ch.options:
                    add(o.name, f"{rid}/{f.id}/{o.id}")
                if ch.from_options:
                    lists.setdefault(ch.from_options, f.id)
        for o in getattr(e, "options", []) or []:
            if o.list in lists:
                add(o.name, f"{rid}/{lists[o.list]}/{o.id}")
    return lex


def _lexicon_re(lex) -> re.Pattern:
    names = sorted(lex, key=lambda n: (-len(n), n))
    return re.compile(r"(?<![\w’'])(?:" + "|".join(re.escape(n) for n in names) + r")(?![\w’])")


def _lex(ctx):
    if "lex" not in ctx._cache:
        lex = lexicon(ctx.rules)
        ctx._cache["lex"] = (lex, _lexicon_re(lex))
    return ctx._cache["lex"]


SENTENCE_END = set(".!?:;•–—")
# rules vocabulary that is no entry name: never a "Title-Case phrase to review" (warnings only)
VOCAB = {"Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma", "Str", "Dex", "Con", "Int",
         "Wis", "Cha", "Armor Class", "Armour Class", "Hit Points", "Hit Point", "Hit Point Dice", "Hit Dice",
         "Proficiency Bonus", "Saving Throw", "Saving Throws", "Spell Save DC", "Advantage", "Disadvantage",
         "Initiative", "Speed", "Heroic Inspiration", "Difficulty Class", "Cantrip", "Cantrips", "DM", "DC", "AC",
         "HP", "PB", "I", "OK", "Level", "Round", "Turn", "Action", "Actions", "Bonus Actions", "Reactions",
         "Tiny", "Small", "Medium", "Large", "Huge", "Gargantuan",                      # sizes
         "Aberration", "Aberrations", "Beast", "Beasts", "Celestial", "Celestials", "Construct", "Constructs", "Dragon",
         "Dragons", "Elemental", "Elementals", "Fey", "Fiend", "Fiends", "Giant", "Giants", "Humanoid", "Humanoids",
         "Monstrosity", "Monstrosities", "Ooze", "Oozes", "Plant", "Plants", "Undead",   # creature types
         *(s for s, _ in SKILLS)}


def damage_types(rules) -> frozenset:
    """The damage types the rules data lists: the first column of the Damage Types glossary entry's tables."""
    e = rules.get("rule", "damage-types")
    out = set()
    for t in (e.text if e is not None else []):
        tb = getattr(t, "table", None)
        if tb is not None:
            out |= {r[0] for r in tb.rows if r}
    return frozenset(out)
CAP_RUN = re.compile(r"(?<![\w’'])[A-Z][\w’'-]*(?:\s+(?:of|the|and|to|in|on)\s+[A-Z][\w’'-]*|\s+[A-Z][\w’'-]*)*")


def _sentence_start(s: str, i: int) -> bool:
    j = i - 1
    while j >= 0 and s[j] in " \t\n\"“(‘'*":
        j -= 1
    return j < 0 or s[j] in SENTENCE_END


def _lead_in(s: str, emph: list) -> int:
    """The length of a bullet's bold lead-in (bold from the start, ending in a full stop), or 0."""
    k = 0
    while k < len(s) and emph[k]:
        k += 1
    return k if k and s[:k].rstrip().endswith(".") else 0


def _damage(ctx) -> frozenset:
    if "damage" not in ctx._cache:
        ctx._cache["damage"] = damage_types(ctx.rules)
    return ctx._cache["damage"]


DAMAGE_WORD = re.compile(r"(?<![\w'’])([A-Z][a-z]+) damage\b")


def inside_phrase(ctx, s: str, m) -> bool:
    """Whether a lexicon match is part of a longer Title-Case phrase the pack's rules text uses that is
    no rules name itself ("Creation" in the chapter title "Character Creation")."""
    for run in CAP_RUN.finditer(s):
        if run.start() <= m.start() and m.end() <= run.end() and run.group(0) != m.group(0):
            p = re.sub(r"'s?$", "", run.group(0))
            return p in rules_terms(ctx) and p not in _lex(ctx)[0]
    return False


def in_rules_text(ctx, name: str) -> bool:
    """Whether the pack's rules text itself writes this name (whole word, same capitals)."""
    if "rt" not in ctx._cache:
        ctx._cache["rt"] = _apos(rules_text(ctx.pack))
    return re.search(rf"(?<![\w'])({re.escape(name)})(?![\w])", ctx._cache["rt"]) is not None


def party_text(pack) -> str:
    """The pack's party chunk (3c): the other members' roster lines ("Sorcerer (Draconic Sorcery)")."""
    return "\n".join(c for layer in pack.layers if layer.name != "section" for c in _chunks(layer.text)
                     if c.startswith("# The party"))


def in_party_text(ctx, name: str) -> bool:
    """Whether the party chunk writes this name: a member's class, which the pack states, not a rules claim."""
    if "pt" not in ctx._cache:
        ctx._cache["pt"] = _apos(party_text(ctx.pack))
    return re.search(rf"(?<![\w'])({re.escape(name)})(?![\w])", ctx._cache["pt"]) is not None


def name_hits(ctx, out: GenOutput):
    """(location, name, rules_ids, sentence-initial single word, emphasised) for every lexicon hit,
    and (location, phrase, fails) for the Title-Case phrases in no lexicon."""
    lex, pat = _lex(ctx)
    hits, unknown = [], []
    for loc, text, heading in fields(out):
        s, emph, _ = plain(text)
        s = _apos(s)
        covered = [False] * len(s)
        for m in pat.finditer(s):
            name = m.group(0)
            if name in VOCAB or name in _damage(ctx) or inside_phrase(ctx, s, m):   # "Acid"; "Character Creation"
                for k in range(m.start(), m.end()):     # 3c: known words are covered too, so a phrase around
                    covered[k] = True                   # them is checked without them ("... and Battle Medic")
                continue
            single = " " not in name
            initial = single and (heading or _sentence_start(s, m.start()))
            bold = any(emph[m.start():m.end()])
            k = m.start()
            while k > 0 and emph[k - 1]:
                k -= 1
            j = m.end()
            while j < len(s) and emph[j]:
                j += 1
            # a bold lead-in that starts with the word ("**Heal sparingly.**") uses it as the ordinary word
            if initial and bold and s[k:j].rstrip().endswith(".") and len(s[k:j].split()) > 1:
                bold = False
            hits.append((loc, name, lex[name], initial, bold))
            for k in range(m.start(), m.end()):
                covered[k] = True
        if heading:
            continue
        lead = _lead_in(s, emph) if ".items[" in loc else 0
        masked = "".join("\x00" if covered[i] else c for i, c in enumerate(s))   # 3c: only the uncovered parts (NUL
        #                                                                       breaks a run: neither a word nor a space)
        for m in CAP_RUN.finditer(masked):
            phrase = re.sub(r"['’]s?$", "", m.group(0))
            words = phrase.split()
            initial = _sentence_start(s, m.start())
            if len(words) == 1 and initial:
                continue
            bold = any(emph[m.start():m.end()])
            fails = len(words) > 1 and (not initial or bold) and not m.end() <= lead
            unknown.append((loc, phrase, fails))
    return hits, unknown


# ---------------------------------------------------------------- V1
def v1(ctx, out: GenOutput, hits) -> list:
    from ..rules.check import resolve_rules_id
    msgs = []
    in_pack = set(ctx.pack.rules_ids)
    for i, rid in enumerate(out.grounded_in):
        loc = f"grounded_in[{i}]"
        try:
            resolve_rules_id(ctx.rules, rid)
        except KeyError as e:
            msgs.append(Message("V1", loc, f"{rid!r} isn't a rules entry", str(e.args[0])))
            continue
        if rid not in in_pack:
            msgs.append(Message("V1", loc, f"{rid!r} isn't in this pack", "ground only in entries the pack gives you"))
    named = {sorted(r & in_pack)[0] for _, _, r, initial, _ in hits if r & in_pack and not initial}
    named = {x for x in named if "/" in x or x.split(":")[1] not in ("class", "subclass", "species", "background",
                                                                       "rule", "condition")}
    grounded = set(out.grounded_in)
    for rid in sorted(named - grounded):
        msgs.append(Message("V1", "grounded_in", f"{rid} is named in the text but not in grounded_in",
                            "V2 found it by name", "warning"))
    return msgs


# ---------------------------------------------------------------- V2
def rules_terms(ctx) -> set:
    """Title-Case phrases the pack's rules text itself uses ("Sorcery Points", "Spell Save DC"),
    singular and plural: names from the pack, though no entry has them as its name."""
    if "terms" not in ctx._cache:
        out = set()
        for m in CAP_RUN.finditer(_apos(rules_text(ctx.pack))):
            p = re.sub(r"'s?$", "", m.group(0))
            if " " in p:
                out |= {p, p[:-1] if p.endswith("s") else p + "s"}
        ctx._cache["terms"] = out
    return ctx._cache["terms"]


def invented_damage(ctx, out) -> list:
    """V2: "<Word> damage" where Word is no damage type the rules list and no name in the pack."""
    msgs = []
    lex = _lex(ctx)[0]
    for loc, text, _ in fields(out):
        s = _apos(plain(text)[0])
        for m in DAMAGE_WORD.finditer(s):
            w = m.group(1)
            if w in _damage(ctx) or w in lex or _sentence_start(s, m.start()) or in_rules_text(ctx, w):
                continue
            msgs.append(Message("V2", loc, f"{m.group(0)!r}", f"{w} is no damage type in the rules data "
                                                              f"({', '.join(sorted(_damage(ctx)))})"))
    return msgs


def v2(ctx, hits, unknown) -> list:
    msgs = []
    in_pack = set(ctx.pack.rules_ids)
    seen_hits = set()
    for loc, name, rids, initial, emph in hits:
        if rids & in_pack or (loc, name) in seen_hits or in_rules_text(ctx, name):    # the pack's own words
            continue
        if in_party_text(ctx, name):          # 3c: a party member's class, as the pack's party chunk gives it
            continue
        seen_hits.add((loc, name))
        if initial and not emph:
            msgs.append(Message("V2", loc, f"{name!r} at the start of a sentence",
                                f"{name} is a rules name not in this pack; fine if it's the ordinary word", "warning"))
            continue
        msgs.append(Message("V2", loc, f"{name!r} names {', '.join(sorted(rids))}",
                            "that entry isn't in this pack: name only what the pack gives you", code="pack-gap"))
    known = {_apos(n) for n in ctx.pack.names} | VOCAB | _damage(ctx)
    if "pt" not in ctx._cache:
        ctx._cache["pt"] = _apos(party_text(ctx.pack))
    known |= set(re.findall(r"[A-Z][\w'’]+", ctx._cache["pt"]))   # 3c: the party chunk's names
    known |= {w for n in known for w in n.split()}
    in_pack_names = [n for n, r in _lex(ctx)[0].items() if r & in_pack]          # "the Quickened spell"
    known |= {w for n in in_pack_names for w in n.split() if len(w) > 3}
    terms = rules_terms(ctx)
    seen = set()
    for loc, phrase, fails in unknown:
        words = [re.sub(r"['’]s?$", "", w) for w in phrase.split() if w not in ("of", "the", "and", "to", "in", "on")]
        rest = " ".join(phrase.split()[1:])            # "Spend Sorcery Points": a capital that starts the sentence
        if not fails and rest and (rest in known or _apos(rest) in terms or rest in _lex(ctx)[0]):
            continue
        if phrase in known or _apos(phrase) in terms or (loc, phrase) in seen or all(w in known for w in words):
            continue
        seen.add((loc, phrase))
        if fails:
            msgs.append(Message("V2", loc, f"{phrase!r}", "a Title-Case name that is no rules name, character, "
                                                           "companion, place or campaign term in this pack: don't "
                                                           "invent names (write it in lower case if it isn't a name)"))
        else:
            msgs.append(Message("V2", loc, f"{phrase!r}", "a Title-Case word in no rules lexicon and no name from the "
                                                           "pack: check it isn't invented", "warning"))
    return msgs


# ---------------------------------------------------------------- V3
SIGNED = r"(?:(?<=\s)|(?<=^)|(?<=\())[+\-−](\d+)(?![\d])"
# step 14: each context is compared only with derived values of its own kinds (a slot count in a slot
# context, a modifier in a modifier context), never with every value the character has
BONUS = {"mod", "attack", "pb"}
CONTEXTS = [
    (SIGNED, BONUS),
    (r"\bDC\s+(\d+)\b", {"dc"}),
    (r"\bAC\s+(\d+)\b", {"ac"}), (r"\b(\d+)\s+AC\b", {"ac"}), (r"\bArmou?r Class\s+(?:of\s+)?(\d+)\b", {"ac"}),
    (r"\b(\d+)\s+to hit\b", {"attack"}),
    (r"\battack(?:\s+(?:bonus|roll)s?)?\s+(?:of\s+|is\s+)?(\d+)\b", {"attack"}),
    (r"\b(\d+)\s*(?:HP|hit points?)\b", {"hp"}), (r"\b(?:HP|hit points?)\s*(?::|of|is)?\s*(\d+)\b", {"hp"}),
    (r"\bmodifier\s+(?:of\s+|is\s+)?(\d+)\b", {"mod"}), (r"\b(\d+)\s+modifier\b", {"mod"}),
    (r"\bproficiency bonus\s+(?:of\s+|is\s+)?(\d+)\b", {"pb"}),
    (r"(?<!level )(?<!level-)\b(\d+)\s+" + r"(?:(?:level[- ]\d+\+?|\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|"
     r"sixth|seventh|eighth|ninth)(?:[- ]level)?\s+)?(?:spell\s+)?slots?\b", {"slots"}),
    (r"(?<!level )\b(\d+)\s+(?:uses?|charges?)\b", {"uses"}),
    (r"(?<!level )\b(\d+)\s+(?:Hit Point Dice|Hit Dice)\b", {"hit-dice"}),
    (r"(?<!level )\b(\d+)\s+(?:weapon\s+)?attacks?\b", {"attacks"}),
]
CONTEXT_RES = [(re.compile(p, re.IGNORECASE), kinds) for p, kinds in CONTEXTS]
NUMBER_WORDS = {w: i for i, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split(), 1)}
_W = "|".join(NUMBER_WORDS)
# the count contexts with the count in words ("two uses"), and once / twice / thrice per rest
WORD_CONTEXTS = [(re.compile(p, re.IGNORECASE), kinds) for p, kinds in (
    (rf"\b({_W})\s+(?:(?:level[- ]\d+\+?|\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|seventh|eighth|"
     rf"ninth)(?:[- ]level)?\s+)?(?:spell\s+)?slots?\b", {"slots"}),
    (rf"\b({_W})\s+(?:uses?|charges?)\b", {"uses"}),
    (rf"\b({_W})\s+(?:Hit Point Dice|Hit Dice)\b", {"hit-dice"}),
    (rf"\b({_W})\s+(?:weapon\s+)?attacks?\b", {"attacks"}),
    (r"\b(once|twice|thrice)\b(?=[^.;]{0,40}?\b(?:per|a|each|every|before|after|between|until)\s+(?:your\s+next\s+|a\s+)?"
     r"(?:Short|Long|Short or Long)\s+Rests?\b|\s+(?:per|a)\s+day\b)", {"uses"}),
)]
TIMES = {"once": 1, "twice": 2, "thrice": 3}


def derived_values(ctx) -> dict:
    """{absolute value: [names]} of the character's derived numbers (none for a card)."""
    return {n: [name for name, _, _ in v] for n, v in typed_values(ctx).items()}


COUNT_COLUMNS = {"cantrips", "prepared", "spells_known", "invocations"}   # class table columns that aren't uses


def typed_values(ctx) -> dict:
    """{absolute value: [(name, kind, feature)]}: kind is mod, attack, pb, dc, ac, hp, slots, uses,
    hit-dice or count; feature names whose uses a count is (for a uses context naming a feature)."""
    if "typed" in ctx._cache:
        return ctx._cache["typed"]
    out: dict = {}
    ch = ctx.ch
    if ch is not None:
        from .templates import values
        v = values(ch)

        def put(name, x, kind, feature=None):
            if isinstance(x, bool) or x is None:
                return
            if isinstance(x, str):
                m = re.fullmatch(r"([+\-−]?)(\d+)", x.strip())
                if not m:
                    return
                x = int(m.group(2))
            if isinstance(x, (int, float)) and int(x) != 0:
                out.setdefault(abs(int(x)), []).append((name, kind, feature))
        for k, kind in (("pb", "pb"), ("dc", "dc"), ("atk", "attack"), ("cast_mod", "mod"), ("prepared", "count"),
                        ("hp", "hp"), ("ac", "ac"), ("initiative", "mod")):
            put(k, v.get(k), kind)
        for fam in ("mod", "save"):
            for a, x in (v.get(fam) or {}).items():
                put(f"{fam}.{a}", x, "mod")
        for a, x in (v.get("slots") or {}).items():
            put(f"slots[{a}]", x, "slots")
        for a, x in (v.get("ac_modes") or {}).items():
            put(f"ac_modes.{a}", x, "ac")
        labels = _column_labels(ctx)
        for a, x in (v.get("col") or {}).items():
            put(f"col.{a}", x, "count" if a in COUNT_COLUMNS else "uses", labels.get(a))
        hd = re.match(r"(\d+)d", str(v.get("hit_dice") or ""))
        if hd:
            put("hit_dice", int(hd.group(1)), "hit-dice")
        prof = set(ch.skill_prof)
        for s, x in (v.get("skill('Name')") or {}).items():
            if s.lower() in prof:
                put(f"skill('{s}')", x, "mod")
        for name, x in _weapon_numbers(ch, ctx.layout):
            put(name, x, "attack" if name.endswith(" to hit") else "mod")
        for name, x in _uses_counts(ctx.layout):
            put(name, x, "uses", name.removeprefix("uses of "))
    ctx._cache["typed"] = out
    return out


def _column_labels(ctx) -> dict:
    """{column key: label} of the character's class table ("kindle": "Kindle")."""
    try:
        cls = (ctx.ch.d.get("build") or {}).get("class") if ctx.ch is not None else None
        e = ctx.rules.get("class", cls.split(":")[2]) if cls and ctx.rules is not None else None
    except (AttributeError, IndexError):
        return {}
    return {c.key: c.label for c in (getattr(e, "table_columns", None) or [])}


def _sentence_at(s: str, i: int) -> str:
    a = max(s.rfind(". ", 0, i), s.rfind("; ", 0, i))
    b = min([x for x in (s.find(". ", i), s.find("; ", i)) if x != -1] or [len(s)])
    return s[a + 1:b]


def matching(typed, n, kinds, sentence) -> list[str]:
    """The names of the derived values equal to n of these kinds; for a uses context in a sentence that
    names a feature with uses, only that feature's."""
    hits = [(name, kind, feat) for name, kind, feat in typed.get(n, []) if kind in kinds]
    if "uses" in kinds:
        named = [h for h in hits if h[2] and re.search(rf"\b{re.escape(h[2])}\b", sentence)]
        feats = [f for _, k, f in (x for v in typed.values() for x in v) if k == "uses" and f
                 and re.search(rf"\b{re.escape(f)}\b", sentence)]
        if feats:
            hits = named
    return [h[0] for h in hits]


def _weapon_numbers(ch, layout):
    """(name, value) of each weapon's attack and damage bonus, as the base layouts print them."""
    from ..characters.layouts import weapon_rows
    rows = weapon_rows(layout) if layout is not None else []
    out = []
    for r in rows:
        hit = ch.t(r["to_hit"]) if "{{" in r["to_hit"] else r["to_hit"]
        out.append((f"{r['name']} to hit", hit))
        m = re.search(r"\d+d\d+\s*([+\-−]\s*\d+)", ch.t(r["damage"]))
        if m:
            out.append((f"{r['name']} damage bonus", m.group(1).replace(" ", "")))
    return out


def _uses_counts(layout):
    res = getattr(layout, "res", None)
    return [(f"uses of {u['name']}", u["count"]) for u in (getattr(res, "uses", None) or [])
            if isinstance(u.get("count"), int)]


def _template_names(expr: str) -> set:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


# the contexts check_math scans in a built PDF (check_math.mentions_to_review), and "+N to hit": a number
# there is always a template or {{const(N)}}, whatever its value, so the build never shows a mention
CHECK_MATH = [re.compile(p) for p in (
    r"\bDC (\d+)", r"[Ss]pell attack ([+-]\d+)", r"(?<![+\d])\b(?:AC|Armou?r Class|ARMOU?R CLASS) (\d+)\b",
    r"(?<![+\-\d])\b(\d+) AC\b", r"\b(?:[Hh]it [Pp]oints|HIT POINTS|HP):? (\d+)\b", r"\b(\d+) HP (?:max|maximum)\b",
    r"\b(\d+d\d+(?: \+ \d+d\d+)*) Hit Dice\b", r"\bHit Dice:? (\d+d\d+(?: \+ \d+d\d+)*)",
    r"\bHit Dice \((d\d+)\) (\d+)\b", r"(?<![\w])([+\-−]\d+) to hit\b",
    r"\bDC of (\d+)", r"\b(?:AC|Armou?r Class) of (\d+)")]           # "a DC of 15", "an AC of 13"


def check_math_numbers(s: str) -> list:
    """(match text, span) of every number in a check_math context of `s` (templates already out)."""
    return [(m.group(0), m.span()) for rx in CHECK_MATH for m in rx.finditer(s)]


LABEL_END = re.compile(r"\b(?:AC|DC|HP|Hit Points|Armou?r Class|[Ss]pell attack|Hit Dice)$")


def cell_joins(out: GenOutput) -> list:
    """V3: a table cell ending in a check_math label (AC, DC, HP...) whose next cell, in reading order,
    starts with a number: the PDF's text joins them ("unarmoured AC" + "3" reads "AC 3")."""
    msgs = []
    for i, b in enumerate(out.blocks):
        if b.kind != "table":
            continue
        cells = [(f"blocks[{i}].header[{j}]", c) for j, c in enumerate(b.header)]
        cells += [(f"blocks[{i}].rows[{r}][{j}]", c) for r, row in enumerate(b.rows) for j, c in enumerate(row)]
        for (loc, a), (_, nxt) in zip(cells, cells[1:]):
            pa, pn = plain(a)[0].rstrip(" .;:"), plain(nxt)[0].lstrip()
            if LABEL_END.search(pa) and re.match(r"[+\-−]?\d", pn):
                msgs.append(Message("V3", loc, f"{pa[-20:]!r} then {pn[:10]!r}", "the PDF reads this cell and the next "
                                                                                  "as one number for check_math: don't "
                                                                                  "end a cell with AC, DC or HP"))
    return msgs


# step 11: ability scores. A number in an ability-score context that equals a current score is a template
# (`{{score.wis}}`); "Strength 13+" is a prerequisite, not a score. Other numbers there (the cap of 20) are
# checked like any number: in the pack, or const().
ABILITY_KEYS = {"Strength": "str", "Dexterity": "dex", "Constitution": "con", "Intelligence": "int",
                "Wisdom": "wis", "Charisma": "cha"}
_AB = "|".join(ABILITY_KEYS)
SCORE_NAMED = re.compile(rf"\b({_AB})(?:\s+score)?(?:\s+(?:of|is|at))?\s+(\d+)\b(?!\s*\+)")
SCORE_ANY = [re.compile(r"\bscores?\s+(?:of|is|at)\s+(\d+)\b(?!\s*\+)", re.IGNORECASE),
             re.compile(r"\bfrom\s+(\d+)\s+to\s+(?:(?:the|a)\s+maximum\s+of\s+)?(\d+)\b")]
SENTENCE = re.compile(r"(?<=[.!?;])\s+")


def _sentences(text: str, loc: str) -> list[str]:
    """A table cell is one unit; other text, one unit per sentence."""
    return [text] if (".rows[" in loc or ".header[" in loc) else [x for x in SENTENCE.split(text) if x.strip()]


def ability_scores(ctx, out: GenOutput) -> list:
    if ctx.ch is None:
        return []
    scores = {k: int(v) for k, v in ctx.ch.ns()["score"].items()}
    msgs = []
    for loc, text, _ in fields(out):
        for unit in _sentences(text, loc):
            s, _, _ = plain(unit)
            named = [ABILITY_KEYS[m] for m in re.findall(rf"\b({_AB})\b", s)]
            hits = [(m.group(0), int(m.group(2)), [ABILITY_KEYS[m.group(1)]]) for m in SCORE_NAMED.finditer(s)]
            if named or re.search(r"\bscores?\b", s, re.IGNORECASE):
                for rx in SCORE_ANY:
                    for m in rx.finditer(s):
                        for g in range(1, (m.lastindex or 0) + 1):
                            hits.append((m.group(0), int(m.group(g)), named or list(scores)))
            seen = set()
            full = {v: k for k, v in ABILITY_KEYS.items()}
            for what, n, keys in hits:
                k = next((k for k in keys if scores.get(k) == n), None)
                if k is not None and (n, k) not in seen:            # "Wisdom score of 18" once, not twice
                    seen.add((n, k))
                    msgs.append(Message("V3", loc, repr(what), f"{n} is the character's current {full[k]} "
                                                               f"score: write it as {{{{score.{k}}}}}"))
    return msgs


# step 11: a weapon's attack uses its own template from the attacks table, never atk (the spell attack)
def weapon_names(ctx) -> list[str]:
    from ..characters.layouts import weapon_rows
    names = {e.name for e in ctx.rules.all("weapon")} if ctx.rules is not None else set()
    names |= {r["name"] for r in (weapon_rows(ctx.layout) if ctx.layout is not None else [])}
    return sorted(names, key=lambda n: (-len(n), n))


def weapon_templates(ctx) -> dict:
    from ..characters.layouts import weapon_rows
    return {r["name"].lower(): r["to_hit"] for r in (weapon_rows(ctx.layout) if ctx.layout is not None else [])}


def weapon_spell_attack(ctx, out: GenOutput) -> list:
    if "weapon_re" not in ctx._cache:
        names = weapon_names(ctx)
        ctx._cache["weapon_re"] = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")s?\b|\bweapon attacks?\b",
                                             re.IGNORECASE) if names else None
    rx = ctx._cache["weapon_re"]
    if rx is None:
        return []
    tpl = weapon_templates(ctx)
    msgs = []
    for loc, text, _ in fields(out):
        for unit in _sentences(text, loc):
            exprs = [m.group(1) for m in TEMPLATE_RE.finditer(unit)]
            if not any("atk" in _template_names(e) for e in exprs):
                continue
            m = rx.search(plain(unit, " ")[0])
            if m:
                name = (m.group(1) or "").lower()
                use = f" ({tpl[name]} for the {m.group(1)})" if name in tpl else ""
                msgs.append(Message("V3", loc, repr(m.group(0)), "atk is the spell attack: a weapon's attack bonus is "
                                                                 f"its own template from the attacks table{use}; "
                                                                 "put a spell and a weapon in separate sentences"))
    return msgs


# step 14: a sentence about a later level can't use a template that prints today's value from the class
# table (`{{col.kindle}}` at level 6 printed level 5's count); the class table's value at that level is
# plain text
FUTURE_LEVEL = re.compile(r"\b[Ll]evel (\d+)\b(?!\+)(?!\s*(?:spell|slot|\+))")
TABLE_NAMES = {"col", "slots", "pb", "prepared"}


def _class_entry(ctx):
    try:
        cls = (ctx.ch.d.get("build") or {}).get("class")
        return ctx.rules.get("class", cls.split(":")[2]) if cls else None
    except (AttributeError, IndexError):
        return None


def _table_value(e, level: int, expr: str):
    """The class table's value at `level` for a template like col.kindle, slots[2], pb or prepared."""
    row = next((r for r in getattr(e, "table", []) or [] if r.level == level), None)
    if row is None:
        return None
    m = re.fullmatch(r"\s*(?:sgn\()?\s*(col\.(\w+)|slots\[(\d+)\]|pb|prepared)\s*\)?\s*", expr)
    if not m:
        return None
    if m.group(2):
        return (row.model_extra or {}).get(m.group(2))
    if m.group(3):
        return (row.slots or {}).get(int(m.group(3)))
    return row.pb if m.group(1) == "pb" else (row.model_extra or {}).get("prepared")


def future_level_templates(ctx, out: GenOutput) -> list:
    if ctx.ch is None:
        return []
    now = int(ctx.ch.ns().get("level") or 0)
    e = _class_entry(ctx)
    msgs = []
    for loc, text, _ in fields(out):
        for unit in _sentences(text, loc):
            s, _, _ = plain(unit)
            later = [int(n) for n in FUTURE_LEVEL.findall(s) if int(n) > now]
            if not later:
                continue
            for m in TEMPLATE_RE.finditer(unit):
                if not _template_names(m.group(1)) & TABLE_NAMES:
                    continue
                v = _table_value(e, later[0], m.group(1)) if e is not None else None
                hint = f" (the class table gives {v} at level {later[0]})" if v is not None else ""
                msgs.append(Message("V3", loc, f"{{{{{m.group(1)}}}}} in a sentence about level {later[0]}",
                                    "this template prints today's value; a later level's number is plain text from "
                                    f"the class table at that level{hint}"))
    return msgs


def v3(ctx, out: GenOutput) -> list:
    msgs = cell_joins(out) + ability_scores(ctx, out) + weapon_spell_attack(ctx, out) + future_level_templates(ctx, out)
    rnums, allnums, dice = pack_numbers(ctx)
    typed = typed_values(ctx)
    for loc, text, _ in fields(out):
        s, _, exprs = plain(text)
        for what, _ in check_math_numbers(s):
            msgs.append(Message("V3", loc, repr(what), "check_math scans this in the built PDF: write the number as a "
                                                       "template, or as {{const(N)}} if the rules text states it"))
        for e in exprs:
            m = re.fullmatch(r"\s*const\(\s*(\d+)\s*\)\s*", e)
            if m:
                if m.group(1) not in rnums:
                    msgs.append(Message("V3", loc, f"{{{{{e}}}}}", f"{m.group(1)} isn't a number in this pack's rules "
                                                                   "text; const() is only for a rule's own number"))
                continue
            if not _template_names(e) - {"sgn", "half", "max", "min", "floor", "ceil", "num"} and "skill" not in e:
                msgs.append(Message("V3", loc, f"{{{{{e}}}}}", "a template must use a character value; a rule's "
                                                               "number is const(N)"))
        used = [False] * len(s)
        for m in DICE_RE.finditer(s):
            d = _norm_dice(m)
            if d not in dice:
                msgs.append(Message("V3", loc, f"{m.group(0).strip()!r}", "this dice expression isn't in the pack's "
                                                                          "rules text (a modifier is a template)"))
            for k in range(m.start(), m.end()):
                used[k] = True
        for rx, kinds in CONTEXT_RES:
            for m in rx.finditer(s):
                a, b = m.span(1)
                if any(used[a:b]):
                    continue
                n = int(m.group(1))
                names = matching(typed, n, kinds, _sentence_at(s, a))
                if names:
                    msgs.append(Message("V3", loc, f"{m.group(0).strip()!r}",
                                        f"{n} is the character's {', '.join(names[:3])}: write it as a template "
                                        f"(or {{{{const({n})}}}} if the rules text states it)"))
                    for k in range(a, b):
                        used[k] = True
        for rx, kinds in WORD_CONTEXTS:
            for m in rx.finditer(s):
                w = m.group(1).lower()
                n = TIMES.get(w) or NUMBER_WORDS[w]
                names = matching(typed, n, kinds, _sentence_at(s, m.start()))
                if names:
                    msgs.append(Message("V3", loc, f"{m.group(0).strip()!r}",
                                        f"{n} is the character's {', '.join(names[:3])}: a count of the "
                                        f"character's own is a template, never a number or a number word"))
        for m in NUM_RE.finditer(s):
            a, b = m.span(1)
            if any(used[a:b]):
                continue
            if _n(m.group(1)) not in allnums:
                msgs.append(Message("V3", loc, f"{m.group(1)!r} in {s[max(0, a - 20):b + 20].strip()!r}",
                                    "this number appears nowhere in the pack (rules text or character data)"))
    return msgs


# ---------------------------------------------------------------- V4
BAD_MARKUP = [(re.compile(r"(?m)^\s*#"), "a # heading"), (re.compile(r"\]\("), "a link"),
              (re.compile(r"<\s*/?\s*[A-Za-z]"), "HTML"), (re.compile(r"&[#\w]+;"), "an HTML entity"),
              (re.compile(r"\*\*\*"), "***"), (re.compile(r"`"), "a backtick (it prints as itself)")]
# the app talking about itself in player text
SELF = re.compile(r"\b(?:this|the) (?:app|tool|generator)\b", re.IGNORECASE)
PARTS = {"intro": "an opening paragraph", "features-table": "a table of features by level (first column: Level)",
         "levels": "a part by level, under a heading with 'Level' in it", "text": "the card text (para or bullets)",
         "how-it-plays": "a 'How it plays' part, under a heading that starts with 'How'", "tip": "a tip",
         "combos-table": "a combos table with the header Combo / How it works / When"}


def part_text(part: str) -> str:
    return PARTS.get(part) or " or ".join(f"a {k} block" for k in part.split("|"))


def has_combos_table(out) -> bool:
    from .checks3c import has_combos_table as h
    return h(out)


def section_checks(ctx, out) -> list:
    from .checks3c import section_checks as s
    return s(ctx, out)


def missing_parts(out: GenOutput, parts) -> list:
    """The required parts (slots.yaml `parts`) the output lacks."""
    bs = out.blocks
    have = {
        "intro": bool(bs) and bs[0].kind == "para",
        "features-table": any(b.kind == "table" and b.header and "level" in b.header[0].lower() for b in bs),
        "levels": any(b.kind == "h3" and "level" in b.text.lower() for b in bs),
        "how-it-plays": any(b.kind == "h3" and b.text.strip().lower().startswith("how ") for b in bs),
        "text": any(b.kind in ("para", "bullets") for b in bs),
        "tip": any(b.kind == "tip" for b in bs),
        "combos-table": has_combos_table(out),
    }
    out_ = []
    for p in parts or []:
        ok = have[p] if p in have else any(b.kind in p.split("|") for b in bs)
        if not ok:
            out_.append(p)
    return out_


# the prompt's own words, meaningless to a reader: "the pack recommends", "this pack's entry"
INTERNAL = re.compile(r"\b(?:the|this|our) pack\b|\bpack(?:'s|’s)? entr", re.IGNORECASE)


def card_namespace(columns=()) -> dict:
    """Every template name a card may use, with stand-in values (cards are printed for many
    characters: their templates are checked by name, not value)."""
    from .templates import CATALOGUE
    ns: dict = {}
    for name, _, _ in CATALOGUE:
        root = name.split(".")[0].split("[")[0]
        if root in ("<class>_level", "story", "ac_modes"):
            continue
        if name.endswith(".<ability>"):
            ns[root] = _Attr({a: 1 for a in ("str", "dex", "con", "int", "wis", "cha")})
        elif root == "slots":
            ns["slots"] = {i: 1 for i in range(1, 10)}
        elif root == "col":
            ns["col"] = _Attr({c: 1 for c in columns})
        else:
            ns[root] = 1
    skills = {s for s, _ in SKILLS}

    def skill(n):
        if n not in skills:
            raise ValueError(f"no skill {n!r}")
        return 1
    ns.update(sgn=sgn, half=_half, max=max, min=min, floor=math.floor, ceil=math.ceil, num=num, skill=skill,
              skill_line=lambda n: (skill(n), "")[1])
    return ns


class _Levels(dict):
    """<class>_level names for cards: any `<word>_level`."""
    def __contains__(self, k):
        return dict.__contains__(self, k) or bool(re.fullmatch(r"[a-z]+_level", str(k)))

    def __getitem__(self, k):
        return dict.__getitem__(self, k) if dict.__contains__(self, k) else 1


ITALIC = re.compile(r"(?<![*\\])\*(?!\*)([^*\n]+?)(?<!\\)\*(?!\*)")
WORD = re.compile(r"[a-z0-9']+")
TIP_OVERLAP = 0.6         # share of the tip's words a sentence holds to count as repeating it


def _tip_repeats(out: GenOutput) -> list:
    """A card sentence that mostly repeats the tip: a warning, sent back on a retry."""
    tip = next((b.text for b in out.blocks if b.kind == "tip"), "")
    tw = set(WORD.findall(plain(tip, "")[0].lower()))
    if len(tw) < 4:
        return []
    msgs = []
    for loc, text, _ in fields(out):
        if loc.startswith(f"blocks[{next(i for i, b in enumerate(out.blocks) if b.kind == 'tip')}]"):
            continue
        for sent in re.split(r"(?<=[.!?])\s+", plain(text, "")[0]):
            sw = set(WORD.findall(sent.lower()))
            if sw and len(tw & sw) / len(tw) >= TIP_OVERLAP:
                msgs.append(Message("V4", loc, f"{sent.strip()[:60]!r}", "this sentence repeats the tip: remove it "
                                                                         "from the text", "warning", "tip-repeat"))
    return msgs


def v4(ctx, out: GenOutput) -> list:
    msgs = [Message("V4", loc, what, why) for loc, what, why in M.form_problems(out, ctx.target)]
    if ctx.ch is not None:
        ns = ctx.ch.ns()
    else:
        ns = _Levels(card_namespace(ctx.columns))
    words = 0
    for loc, text, _ in fields(out):
        try:
            md_to_rl(text)
        except (MarkdownError, MarkupError) as e:
            msgs.append(Message("V4", loc, "bad Markdown-lite", str(e)))
        for rx, what in BAD_MARKUP:
            if rx.search(text):
                msgs.append(Message("V4", loc, what, "Markdown-lite is **bold** and *italic* only"))
        for m in TEMPLATE_RE.finditer(text):
            try:
                safe_eval(m.group(1), ns)
            except TemplateError as e:
                msgs.append(Message("V4", loc, f"{{{{{m.group(1)}}}}}", f"the template doesn't evaluate: {e}"))
        if SELF.search(text):
            msgs.append(Message("V4", loc, repr(SELF.search(text).group(0)), "player text doesn't talk about the app: "
                                                                            "say what the rules say, or ask the DM"))
        if INTERNAL.search(text):
            msgs.append(Message("V4", loc, repr(INTERNAL.search(text).group(0)), "the reader has no pack: say what the "
                                                                                  "rules say, or leave it out"))
        for m in ITALIC.finditer(text):
            if _apos(m.group(1).strip()) in _lex(ctx)[0]:
                msgs.append(Message("V4", loc, f"*{m.group(1)}*", "no italics around a rules name: write it plain"))
        s, _, _ = plain(text, "X")
        words += len(s.split())
    if ctx.target == "card":
        msgs += _tip_repeats(out)
    for p in missing_parts(out, ctx.spec.get("parts")):
        msgs.append(Message("V4", "blocks", f"no {p}", f"this piece needs {part_text(p)}"))
    msgs += section_checks(ctx, out)                    # 3c round 2 (checks3c.py)
    lo, hi = ctx.spec["words"]
    if not lo <= words <= hi:
        msgs.append(Message("V4", "blocks", f"{words} words", f"the budget is {lo} to {hi} words"))
    return msgs


# ---------------------------------------------------------------- V5
def slot_name(slot: str) -> str:
    return slot.split(".", 1)[1]


def place(folder: Path, spec: dict, slot: str, blocks: list):
    """Put a piece into a character folder: a named slot file, or an own v2 section (with its
    _doc.yaml `add:` entry)."""
    from ..content_yaml import dump, load
    doc = spec["doc"]
    if spec.get("title"):
        name = spec["section"]
        (folder / doc / f"{name}.yaml").write_bytes(dump(blocks).encode("utf-8"))
        dp = folder / doc / "_doc.yaml"
        d = load(dp).data
        adds = list(d.get("add") or [])
        mine = {"file": f"{name}.yaml", "after": spec["after"]}
        at = next((i for i, a in enumerate(adds) if a.get("file") == mine["file"]), None)
        if at is None:
            adds.append(mine)                         # new: at the end
        else:
            adds[at] = mine                           # rewritten: keeps its place (others may come after it)
        d["add"] = adds
        dp.write_bytes(dump(d).encode("utf-8"))
    else:
        p = folder / doc / "slots" / f"{slot_name(slot)}.yaml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(dump(blocks).encode("utf-8"))


def swap_into(folder: Path, rel: str, blocks: list):
    """A non-base character's approved file with a generated piece in its place: the file's opening
    blocks up to and including its section bar stay (its own title and number), the generated blocks
    (without a bar of their own) follow."""
    from ..content_yaml import dump, load
    p = folder / rel
    data = load(p).data
    old = data.get("blocks") if isinstance(data, dict) else data
    head = []
    for b in old or []:
        head.append(b)
        if isinstance(b, dict) and ("section" in b or "bar" in b):
            break
    else:
        head = []
    body = [b for b in blocks if not (isinstance(b, dict) and "bar" in b)]
    p.write_bytes(dump(head + body).encode("utf-8"))


def _mentions(subject, folder: Path, doc: str) -> Counter:
    from ..check_math import find_pdfs, mentions_to_review, pdf_text
    from ..characters.layouts import context_for, uses_base
    from ..common import Character
    from ..render import build_documents
    from ..rules.loader import load_rules
    base = uses_base(folder)
    out = folder.parent / f"out-{len(list(folder.parent.glob('out-*')))}"
    build_documents(folder, out, docs=[doc], library_dirs=subject.library_dirs, campaign_dirs=subject.campaign_dirs,
                    private_rules=subject.private, draft=base, log=lambda *a: None)
    ch = Character(folder, library_dirs=subject.library_dirs, campaign_dirs=subject.campaign_dirs)
    if base:
        context_for(ch, load_rules(private=subject.private), draft=True)
    c = Counter()
    from ..check_math import skip_consts
    for p in find_pdfs(ch, out):
        c.update((h.label, h.value) for h in skip_consts(mentions_to_review(ch, pdf_text(p)), p))
    return c


def v5(ctx, out: GenOutput) -> list:
    from ..characters.layouts import uses_base
    from ..content_yaml import ContentError
    if ctx.target in ("card", "library-guide", "playbook"):     # never placed in a document
        return []
    if ctx.subject is None or (not uses_base(ctx.subject.folder) and not ctx.swap):
        return [Message("V5", "build", "not run", "the character has no base layouts (no named slots to place the "
                                                  "piece in) and no --swap file", "warning")]
    blocks = M.to_section(out, ctx.spec)
    from ..paths import cache_tempdir
    with cache_tempdir("v5-") as d:
        folder = Path(d) / ctx.subject.slug
        shutil.copytree(ctx.subject.folder, folder)
        try:
            if "v5_base" not in ctx._cache:
                ctx._cache["v5_base"] = _mentions(ctx.subject, folder, ctx.spec["doc"])
            if ctx.swap:
                swap_into(folder, ctx.swap, blocks)              # the scratch copy only: never the real folder
            else:
                place(folder, ctx.spec, ctx.pack.slot, blocks)
            now = _mentions(ctx.subject, folder, ctx.spec["doc"])
        except (ContentError, TemplateError, ValueError) as e:
            return [Message("V5", "build", "the draft build failed", str(e))]
    new = now - ctx._cache["v5_base"]
    msgs = []
    for (label, value), n in sorted(new.items()):
        for _ in range(n):
            msgs.append(Message("V5", "build", f"{label} {value}", "the draft build shows a number that isn't the "
                                                                   "character's current one (check_math)"))
    return msgs


# ---------------------------------------------------------------- all of them
def validate(ctx, text: str | None) -> list:
    """Every message for one reply. V5 runs only when V1-V4 found no error."""
    out, why = parse_output(text)
    if out is None:
        return [Message("V4", "reply", "not the schema", why)]
    hits, unknown = name_hits(ctx, out)
    msgs = v1(ctx, out, hits) + v2(ctx, hits, unknown) + invented_damage(ctx, out) + v3(ctx, out) + v4(ctx, out)
    if not errors(msgs) and ctx.card_check is not None:
        msgs += ctx.card_check(out)
    if not errors(msgs) and ctx.claim_check is not None:
        msgs += ctx.claim_check(out)
    if not errors(msgs):
        msgs += v5(ctx, out)
    return msgs


def feedback(msgs) -> str:
    """The retry's user message: the errors, and the warnings a retry should fix too (tip-repeat)."""
    lines = ["Your output failed the checks below. Fix only the flagged problems. Keep the rest of the content as it "
             "is, with the same level of detail: don't shorten, summarize or drop anything that wasn't flagged. "
             "Return the whole corrected JSON object."]
    lines += [f"- {m}" for m in errors(msgs) + [m for m in msgs if m.code == "tip-repeat"]]
    return "\n".join(lines)
