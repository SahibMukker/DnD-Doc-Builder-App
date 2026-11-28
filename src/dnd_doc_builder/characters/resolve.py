"""The resolver: from a character's build, level and answered choices to what the rules data says
the character has (deterministic; no effects engine).

    resolve(character, rules, level=None, check_fields=True) -> Resolution

What it works out:
  features     every class / subclass feature, species trait, background feature, feat and boon
               gained up to the level, with its rules_id, source and edition
  grants       proficiencies (armour, weapons, tools, skills, saves), expertise, languages, senses,
               speed, resistances, cantrips; the picks' grants included
  spellcasting the class table's slots (or Pact Magic slots), cantrips and prepared counts at the
               level, always-prepared spells; `columns`: the class table's own columns
  uses         every feature / trait / boon with `uses`, its count at the level
  choices      the choice catalogue: every key the build exposes up to the level (see
               models.CHOICE_KEY_RE), with what may be picked and how many; `open`: the ones not
               answered (by `choices`, `abilities.increases` or the spellcasting lists)
  conflicts    character.yaml says one thing and the rules another (check_fields: also the
               display fields: saves, skills, proficiencies, languages, senses, speed, slots, ...)
  rulings_needed  what only the DM can settle (a 2014 background under 2024 rules: its ability
               scores); a `rulings` entry about it clears it
  edition_notes   each option from another edition than the character's `rules:` (information)

A `rulings` entry `about: <choice key>` accepts that choice as the character has it: its picks
aren't checked against what's allowed, and unanswered it isn't open.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..common import SKILLS
from ..rules.loader import norm_name
from ..rules.models import ITEM_KINDS, AsiChoice, AsiPoints, Choose, ItemChoice
from .models import ABILITIES, CharacterFile

SKILL_IDS = {re.sub(r"[^a-z]+", "-", n.lower()).strip("-"): n for n, _ in SKILLS}
SKILL_BY_NAME = {norm_name(n): i for i, n in SKILL_IDS.items()}
ARMOUR_WORDS = {"light": "light", "medium": "medium", "heavy": "heavy", "shield": "shield", "shields": "shield"}
WEAPON_WORDS = {"simple": "simple", "martial": "martial"}
SENSES = ("darkvision", "blindsight", "tremorsense", "truesight")


# ---------------------------------------------------------------- results
@dataclass
class Feature:
    rid: str
    name: str
    level: int
    origin: str          # class subclass species background feat boon
    source: str
    edition: str | None


@dataclass
class Choice:
    key: str
    owner: str               # the rules_id (with feature) the choice belongs to, or "core"
    label: str               # what it is, for people: "Cleric: Divine Order"
    choose: int
    allowed: list[str]       # option ids, or rules_ids of entries; empty: anything (a ruling's call)
    level: int
    answered_by: str = "choices"     # choices | increases | spellcasting
    creation_only: bool = False      # starting equipment: required by `characters new` only
    asi: object = None               # the AsiChoice / AsiPoints an increases choice checks
    increase_from: str | None = None
    answer: list[str] | None = None
    ruled: bool = False              # a rulings entry is about this choice
    note: str | None = None
    also_valid: frozenset = frozenset()   # feats of the category whose prerequisite isn't met (reported as such)
    left: int = 0                    # 3c: a partial answer's picks still to make (Answer.open)

    @property
    def is_open(self) -> bool:
        return (self.answer is None or self.left > 0) and not self.creation_only and not self.ruled


@dataclass
class Conflict:
    code: str            # save skill expertise proficiency language sense speed slots prepared cantrips
    message: str         # always-prepared spell pick prerequisite increase order feat class

    def __str__(self):
        return f"[{self.code}] {self.message}"


@dataclass
class Resolution:
    level: int
    rules: str
    features: list[Feature] = field(default_factory=list)
    choices: list[Choice] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    rulings_needed: list[str] = field(default_factory=list)
    rulings_pending: list[str] = field(default_factory=list)   # rulings entries with status: pending (D21)
    edition_notes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    armour: set = field(default_factory=set)
    weapons: set = field(default_factory=set)
    tools: set = field(default_factory=set)
    skills: dict = field(default_factory=dict)       # skill id -> where it comes from
    saves: set = field(default_factory=set)
    expertise: set = field(default_factory=set)
    languages: set = field(default_factory=set)      # language ids
    senses: dict = field(default_factory=dict)
    speed: dict = field(default_factory=dict)
    resistances: set = field(default_factory=set)
    cantrips: dict = field(default_factory=dict)      # granted cantrip id -> owner
    feats: list = field(default_factory=list)         # (feat rules_id, level)
    spellcasting: dict | None = None
    columns: dict = field(default_factory=dict)
    uses: list = field(default_factory=list)
    uses_how: dict = field(default_factory=dict)          # rules_id -> how its count is made
    always_prepared: dict = field(default_factory=dict)   # spell id -> owner
    unarmoured_ac: list = field(default_factory=list)     # 3c: (owner, abilities, shield allowed) without armour
    hp_per_level: int = 0                                 # 3c: extra HP per level from the build's grants
    increases_expected: list = field(default_factory=list)

    @property
    def open(self) -> list[Choice]:
        return [c for c in self.choices if c.is_open]

    def choice(self, key):
        return next((c for c in self.choices if c.key == key), None)


class ResolveError(ValueError):
    """The build can't be resolved (an entry it names isn't in the rules data)."""


# ---------------------------------------------------------------- helpers
def rid(e, feature=None):
    return f"{e.source}:{e.kind}:{e.id}" + (f"/{feature}" if feature else "")


def _entry(rules, rules_id, kind=None):
    base = rules_id.split("@")[0]
    parts = base.split("/")[0].split(":")
    if len(parts) != 3:
        return None
    source, k, id_ = parts
    if kind is not None and k != kind:
        return None
    e = rules.get(k, id_)
    return e if e is not None and e.source == source else None


def _clean(text) -> str:
    return re.sub(r"[*{}]", "", str(text or ""))


def _tokens(text) -> list[str]:
    """'light, medium, heavy (Protector), shields' -> ['light', 'medium', 'heavy', 'shields']."""
    t = re.sub(r"\([^)]*\)", "", _clean(text))
    parts = re.split(r",|;|\band\b", t)
    return [norm_name(p).removeprefix("the ") for p in parts if norm_name(p)]


def _singular(w):
    return w[:-1] if w.endswith("s") and not w.endswith("ss") else w


class _Resolver:
    def __init__(self, c: CharacterFile, rules, level, check_fields):
        self.c, self.rules, self.check_fields = c, rules, check_fields
        self.level = level or c.level
        self.r = Resolution(self.level, c.rules)
        self.ruled = {x.about for x in c.rulings}
        for x in c.rulings:
            if x.by == "player":
                self.r.notes.append(f"{x.about}: accepted on the player's word (rulings by: player), not a DM ruling")
            if x.status == "pending":
                self.r.rulings_pending.append(f"{x.about}: asked of {x.by}{' on ' + x.date if x.date else ''}, "
                                              f"not answered yet: {x.text}")
        self.cls = self.sub = self.species = self.bg = None
        self.feat_queue: list = []
        self.deferred: list = []          # language grants with a default (Choose.default)
        self.lang_choices: list = []       # from_languages choices (Deft Explorer): decided once every
                                     # other language is known (language_choices)

    # ---- entries
    def load_build(self):
        b = self.c.build
        if b is None:
            raise ResolveError("character.yaml has no build: add build.class / species / background (rules_ids)")
        missing = []
        for fld, kind in (("class_", "class"), ("subclass", "subclass"), ("species", "species"), ("background", "background")):
            v = getattr(b, fld)
            if v is None:
                continue
            e = _entry(self.rules, v, kind)
            if e is None:
                missing.append(v)
            setattr(self, {"class_": "cls", "subclass": "sub", "species": "species", "background": "bg"}[fld], e)
        self.boons = []
        for v in b.boons:
            e = _entry(self.rules, v, "boon")
            if e is None:
                missing.append(v)
            self.boons.append(e)
        if missing:
            raise ResolveError(f"not in the rules data: {', '.join(missing)} (pass the private / campaign layers)")

    def note_edition(self, e, what):
        ed = self.rules.edition(e)
        if ed and ed != self.c.rules:
            self.r.edition_notes.append(f"{what} {e.name} ({rid(e)}) is a {ed} option; the character uses the "
                                        f"{self.c.rules} rules")

    def feature(self, e, f, level, origin):
        self.r.features.append(Feature(rid(e, f.id if f is not None else None), f.name if f is not None else e.name,
                                       level, origin, e.source, self.rules.edition(e)))

    # ---- the table
    def row(self, level):
        return self.cls.table[min(level, 20) - 1]

    def column(self, key, level):
        v = (self.row(level).model_extra or {}).get(key)
        return v if isinstance(v, int) else 0

    # ---- choices
    def answer_of(self, key):
        a = self.c.choices.get(key)
        return list(a.pick) if a is not None else None

    def add_choice(self, ch: Choice):
        ch.ruled = ch.key in self.ruled
        if ch.answered_by == "choices":
            ch.answer = self.answer_of(ch.key)
            a = self.c.choices.get(ch.key)
            ch.left = (a.open or 0) if a is not None else 0
        self.r.choices.append(ch)
        if ch.answer is not None and ch.answered_by == "choices":
            if len(ch.answer) + ch.left != ch.choose:
                self.conflict("pick", f"{ch.key}: {len(ch.answer)} picked" + (f" + {ch.left} open" if ch.left else "")
                              + f", the rules say {ch.choose}")
            if ch.allowed and not ch.ruled:
                bad = [p for p in ch.answer if p not in ch.allowed and p not in ch.also_valid]
                if bad:
                    self.conflict("pick", f"{ch.key}: {', '.join(bad)} isn't one of the allowed picks")
            if len(set(ch.answer)) != len(ch.answer):
                self.conflict("pick", f"{ch.key}: the same pick twice")
        return ch

    def conflict(self, code, msg):
        self.r.conflicts.append(Conflict(code, msg))

    def offer(self, e, f, fc, level, suffix_levels, label):
        """A feature / trait / feat choice. Returns [(Choice, level)] (several for choose_from_table)."""
        owner = rid(e, f.id if f is not None else None)
        if fc.per_use:
            return []
        allowed = self.allowed(fc, e, level)
        also = self.feats_of(fc) if fc.from_feats is not None else frozenset()
        if fc.from_options:
            # a listed option may also be picked by its rules_id (<owner>/<option id>)
            also = also | frozenset(f"{owner}/{x}" for x in allowed)
        out = []
        if fc.choose_from_table:
            prev = 0
            for lv in range(level, self.level + 1):
                if lv != level and fc.choose_from_table not in (self.row(lv).model_extra or {}):
                    continue
                n = self.column(fc.choose_from_table, lv)
                if n > prev:
                    ch = self.add_choice(Choice(f"{owner}/{fc.id}@{lv}", owner, label, n - prev, allowed, lv,
                                                also_valid=also))
                    out.append(ch)
                    prev = n
            if fc.from_languages:
                self.lang_choices += out
            return out
        key = f"{owner}/{fc.id}" + (f"@{level}" if suffix_levels else "")
        out.append(self.add_choice(Choice(key, owner, label, fc.choose, allowed, level, also_valid=also)))
        if fc.from_languages:
            self.lang_choices += out
        return out

    def feats_of(self, fc):
        return frozenset(rid(x) for x in self.rules.all("feat") if fc.from_feats.category in (None, x.category))

    def allowed(self, fc, e, level) -> list[str]:
        R = self.rules
        out = [o.id for o in fc.options]
        if fc.from_options and self.cls is not None:
            for o in self.cls.options:
                if o.list == fc.from_options and self.option_ok(o):
                    out.append(o.id)
        if fc.from_feats is not None:
            out += [rid(x) for x in R.all("feat") if fc.from_feats.category in (None, x.category)
                    and not self.prereq_problems(x, level)[0]]
        if fc.from_skills == "all":
            out += list(SKILL_IDS)
        elif fc.from_skills == "proficient":
            out += list(SKILL_IDS)          # checked against the proficiencies once they're all known
        if fc.from_tools:
            out += [rid(x) for x in R.all("tool")]
        if fc.from_languages:
            out += [rid(x) for x in R.all("language") if fc.from_languages in ("all", x.rarity)]
        if fc.from_weapons is not None:
            w = fc.from_weapons
            out += [rid(x) for x in R.all("weapon") if (not w.category or x.category in w.category)
                    and (not w.weapon_kind or x.weapon_kind in w.weapon_kind)
                    and (not w.proficient or x.category in self.r.weapons or x.id in self.r.weapons)]
        if fc.from_spells is not None:
            lst = fc.from_spells.list
            if lst == "feat_choice":
                lst = self.feat_list_choice(e)
            out += [rid(x) for x in R.all("spell") if x.level == fc.from_spells.level and lst in x.classes]
        return out

    def feat_list_choice(self, feat):
        if self.bg is not None and self.bg.feat == feat.id and self.bg.feat_choice:
            return self.bg.feat_choice
        for k, a in self.c.choices.items():
            if k.startswith(rid(feat) + "/spell-list"):
                return a.pick[0]
        return None

    def option_ok(self, o):
        m = re.fullmatch(r"Level (\d+)\+(?: \w+)?", o.prerequisite or "")
        return not o.prerequisite or (m is not None and self.level >= int(m.group(1))) or m is None

    # ---- grants
    def grant(self, owner_entry, owner, g, level, suffix, label):
        if g is None:
            return
        p = g.proficiencies
        n = {}

        def pickable(field, values, kind=None):
            for v in values:
                if isinstance(v, Choose):
                    n[field] = n.get(field, 0) + 1
                    cid = f"grant-{field}" + (f"-{n[field]}" if n[field] > 1 else "")
                    if v.default is not None:
                        # the default unless already known: decided once every language is known
                        self.deferred.append((f"{owner}/{cid}{suffix}", owner, f"{label}: {field}", v, level, kind))
                        continue
                    allowed = [self.as_rid(kind, x) for x in v.from_] if kind else list(v.from_)
                    ch = self.add_choice(Choice(f"{owner}/{cid}{suffix}", owner, f"{label}: {field}", v.choose, allowed, level))
                    for x in ch.answer or []:
                        yield x if not kind else x.split(":")[-1]
                else:
                    yield v
        if p is not None:
            for a in pickable("armour", p.armour):
                self.r.armour.add(a)
            for w in pickable("weapons", p.weapons):
                self.r.weapons.add(w)
            for t in pickable("tools", p.tools, "tool"):
                self.r.tools.add(t)
            for s in pickable("skills", p.skills):
                self.r.skills.setdefault(s, label)
            self.r.saves.update(p.saves)
        for x in pickable("languages", g.languages, "language"):
            self.r.languages.add(x)
        for x in pickable("resistances", g.resistances):
            self.r.resistances.add(x)
        for x in pickable("cantrips", g.cantrips, "spell"):
            self.r.cantrips.setdefault(x, owner)
        if g.hp_per_level:                                # 3c: extra HP per level
            self.r.hp_per_level += g.hp_per_level
        if g.unarmoured_ac is not None:                   # 3c: a base AC without armour
            self.r.unarmoured_ac.append((owner, list(g.unarmoured_ac.abilities), g.unarmoured_ac.shield))
        for x in g.always_prepared or []:                 # 3c: a feature's always-prepared spells
            self.r.always_prepared.setdefault(x, owner)
        self.r.senses.update(g.senses)
        for k, v in g.speed.items():
            self.r.speed[k] = max(self.r.speed.get(k, 0), v)
        if isinstance(g.asi, dict):
            self.r.increases_expected.append((rid(owner_entry) + suffix, dict(g.asi)))
        elif isinstance(g.asi, list):
            for i, a in enumerate(g.asi):
                cid = "grant-asi" + (f"-{i + 1}" if i else "")
                self.add_choice(Choice(f"{owner}/{cid}{suffix}", owner, f"{label}: ability increase",
                                       a.points if isinstance(a, AsiPoints) else a.choose, list(a.from_), level,
                                       answered_by="increases", asi=a, increase_from=rid(owner_entry) + suffix))

    def item_choices(self, e, cid, options, ch):
        """The item choices inside the picked equipment option ("a Musical Instrument of your
        choice"): each is its own creation-only key, <owner>/<cid>/<option>-<n> (n counts the
        option's item choices, from 1), picking `choose` item rules_ids from its list. Offered
        only once the option is picked."""
        if not ch.answer or len(ch.answer) != 1:
            return
        opt = next((o for o in options if o.id == ch.answer[0]), None)
        if opt is None:
            return
        n = 0
        for ref in opt.items:
            if isinstance(ref, ItemChoice):
                n += 1
                self.add_choice(Choice(f"{rid(e)}/{cid}/{opt.id.lower()}-{n}", rid(e),
                                       f"{e.name}: {cid.replace('-', ' ')} {opt.id}, item choice {n}", ref.choose,
                                       [self.item_rid(x) for x in ref.from_], 1, creation_only=True))

    def item_rid(self, id_):
        for kind in ITEM_KINDS:
            e = self.rules.get(kind, id_)
            if e is not None:
                return rid(e)
        return id_

    def as_rid(self, kind, id_):
        e = self.rules.get(kind, id_)
        return rid(e) if e is not None else id_

    # ---- the walk
    def run(self):
        self.load_build()
        c, L = self.c, self.level
        k = self.cls
        self.note_edition(k, "class")
        # class proficiencies and saves
        self.r.saves.update(k.saves)
        self.r.armour.update(k.proficiencies.armour)
        self.r.weapons.update(k.proficiencies.weapons)
        for t in k.proficiencies.tools:
            if isinstance(t, str):
                self.r.tools.add(t)
        sk = k.proficiencies.skills
        if isinstance(sk, Choose):
            ch = self.add_choice(Choice(f"{rid(k)}/skills", rid(k), f"{k.name}: skills", sk.choose,
                                        list(sk.from_), 1))
            for s in ch.answer or []:
                self.r.skills.setdefault(s, k.name)
        else:
            for s in sk:
                self.r.skills.setdefault(s, k.name)
        tool_choices = [t for t in k.proficiencies.tools if isinstance(t, Choose)]
        for i, t in enumerate(tool_choices):
            ch = self.add_choice(Choice(f"{rid(k)}/tools" + (f"-{i + 1}" if i else ""), rid(k), f"{k.name}: tools",
                                        t.choose, [self.as_rid("tool", x) for x in t.from_], 1))
            for x in ch.answer or []:
                self.r.tools.add(x.split(":")[-1])
        if k.starting_equipment:
            ch = self.add_choice(Choice(f"{rid(k)}/starting-equipment", rid(k), f"{k.name}: starting equipment", 1,
                                        [o.id for o in k.starting_equipment], 1, creation_only=True))
            self.item_choices(k, "starting-equipment", k.starting_equipment, ch)
        # class features by table row (a feature listed again is gained again). Whether a choice
        # key gets @<level> depends on the whole table, so levelling up adds keys, never renames one
        at_levels = {}
        for row in k.table:
            for fid in row.features:
                at_levels.setdefault(fid, []).append(row.level)
        feats_by_id = {f.id: f for f in k.features}
        for row in k.table[:L]:
            for fid in row.features:
                f = feats_by_id.get(fid)
                if f is None:
                    continue
                self.feature(k, f, row.level, "class")
                self.do_feature(k, f, row.level, len(at_levels[fid]) > 1, f"{k.name}: {f.name}", "class")
        if k.spellcasting is not None:
            self.spellcasting()
        cols = {tc.key: (self.row(L).model_extra or {}).get(tc.key) for tc in k.table_columns}
        self.r.columns = cols
        # subclass
        if self.sub is not None:
            s = self.sub
            if L < k.subclass_level:
                self.conflict("class", f"{s.name} is chosen at {k.name} level {k.subclass_level}; the character is level {L}")
            self.note_edition(s, "subclass")
            for f in s.features:
                if f.level <= L:
                    self.feature(s, f, f.level, "subclass")
                    self.do_feature(s, f, f.level, False, f"{s.name}: {f.name}", "subclass")
            for lv, ids in s.always_prepared.items():
                if lv <= L:
                    for x in ids:
                        self.r.always_prepared.setdefault(x, rid(s))
        elif L >= k.subclass_level:
            self.r.choices.append(Choice(f"{rid(k)}/subclass", rid(k), f"{k.name}: subclass", 1,
                                         [rid(x) for x in self.rules.all("subclass") if x.parent == k.id],
                                         k.subclass_level, answered_by="build"))
        # species
        sp = self.species
        self.note_edition(sp, "species")
        self.r.speed["walk"] = max(self.r.speed.get("walk", 0), sp.speed)
        self.grant(sp, rid(sp), sp.grants, 1, "", sp.name)
        for f in sp.traits:
            if f.level <= L:
                self.feature(sp, f, f.level, "species")
                self.do_feature(sp, f, f.level, False, f"{sp.name}: {f.name}", "species")
        # background
        bg = self.bg
        self.note_edition(bg, "background")
        self.grant(bg, rid(bg), bg.grants, 1, "", bg.name)
        if bg.equipment:
            ch = self.add_choice(Choice(f"{rid(bg)}/equipment", rid(bg), f"{bg.name}: equipment", 1,
                                        [o.id for o in bg.equipment], 1, creation_only=True))
            self.item_choices(bg, "equipment", bg.equipment, ch)
        for f in bg.features:
            self.feature(bg, f, f.level, "background")
            self.do_feature(bg, f, f.level, False, f"{bg.name}: {f.name}", "background")
        if bg.feat:
            ft = self.rules.get("feat", bg.feat)
            if ft is not None:
                self.feat_queue.append((ft, 1, "", f"{bg.name}'s feat"))
        if c.rules == "2024" and self.rules.edition(bg) == "2014" and not bg.abilities:
            if rid(bg) not in self.ruled:
                self.r.rulings_needed.append(f"ability scores: {bg.name} ({rid(bg)}) is a 2014 background with no "
                                             f"ability score increase; under the 2024 rules the DM decides (add a "
                                             f"rulings entry about {rid(bg)})")
        # boons
        for b in self.boons:
            self.note_edition(b, "boon")
            self.feature(b, None, 1, "boon")
            self.grant(b, rid(b), b.grants, 1, "", b.name)
            if b.uses is not None:
                self.add_uses(b, None, b.uses)
        # feats (the background's, and every feat picked by a choice; picks can queue more)
        seen = set()
        while self.feat_queue:
            ft, lv, suffix, why = self.feat_queue.pop(0)
            key = (rid(ft), suffix)
            if key in seen:
                continue
            seen.add(key)
            if any(x == rid(ft) for x, _ in self.r.feats) and not ft.repeatable:
                self.conflict("pick", f"{ft.name} is taken twice, and it isn't repeatable")
            self.r.feats.append((rid(ft), lv))
            self.note_edition(ft, "feat")
            self.r.features.append(Feature(rid(ft), ft.name, lv, "feat", ft.source, self.rules.edition(ft)))
            self.prerequisite(ft, lv, why)
            self.grant(ft, rid(ft), ft.grants, lv, suffix, ft.name)
            for fc in ft.choices:
                if fc.id == "spell-list" and self.bg is not None and self.bg.feat == ft.id and self.bg.feat_choice:
                    continue                   # the background's feat_choice answers it
                self.offer_and_apply(ft, None, fc, lv, suffix, f"{ft.name}: {fc.id}")
        # core rules
        if c.rules == "2024":
            self.r.languages.add("common")
            ch = self.add_choice(Choice("core/languages", "core", "2024 character creation: languages", 2,
                                        [rid(x) for x in self.rules.all("language") if x.rarity == "standard"
                                         and x.id != "common"], 1))
            for x in ch.answer or []:
                self.r.languages.add(x.split(":")[-1])
        self.language_choices()
        self.defaults()
        self.check_increases()
        self.check_proficient_picks()
        if self.check_fields:
            self.check_character()
        return self.r

    def language_choices(self):
        """from_languages choices (Deft Explorer): the languages offered leave out those the
        character already knows from everything else; a pick it already knows is a conflict. Run
        before defaults(), so a default language picked here opens the default's own choice."""
        known = set(self.r.languages)
        for ch in self.lang_choices:
            ch.allowed = [x for x in ch.allowed if x.split(":")[-1] not in known]
            for p in ch.answer or []:
                lid = p.split(":")[-1]
                if lid in known and not ch.ruled:
                    self.conflict("language", f"{ch.key}: {p} is already known from elsewhere")
                self.r.languages.add(lid)

    def defaults(self):
        """Choose.default grants (languages): the default, unless the character already knows it;
        then a choice of the others it doesn't know."""
        for key, owner, label, v, level, kind in self.deferred:
            if v.default not in self.r.languages:
                self.r.languages.add(v.default)
                continue
            allowed = [self.as_rid(kind, x) for x in v.from_ if x not in self.r.languages]
            ch = self.add_choice(Choice(key, owner, label, v.choose, allowed, level,
                                        note=f"{v.default} is already known"))
            for x in ch.answer or []:
                self.r.languages.add(x.split(":")[-1])

    def offer_and_apply(self, e, f, fc, level, suffix, label):
        owner = rid(e, f.id if f is not None else None)
        if fc.per_use:
            return
        if suffix:
            key = f"{owner}/{fc.id}{suffix}"
            chs = [self.add_choice(Choice(key, owner, label, fc.choose or 1, self.allowed(fc, e, level), level,
                                          also_valid=self.feats_of(fc) if fc.from_feats is not None else frozenset()))]
            if fc.from_languages:
                self.lang_choices += chs
        else:
            chs = self.offer(e, f, fc, level, False, label)
        for ch in chs:
            self.apply_picks(e, f, fc, ch)

    def do_feature(self, e, f, level, repeated, label, origin):
        owner = rid(e, f.id)
        suffix = f"@{level}" if repeated else ""
        self.grant(e, owner, f.grants, level, suffix, label)
        if f.uses is not None and not (repeated and any(u["rid"] == owner for u in self.r.uses)):
            self.add_uses(e, f, f.uses)
        for fc in f.choices:
            for ch in self.offer(e, f, fc, level, repeated, f"{label}" + (f" ({fc.id})" if len(f.choices) > 1 else "")):
                self.apply_picks(e, f, fc, ch)

    def apply_picks(self, e, f, fc, ch):
        if not ch.answer:
            return
        opts = {o.id: o for o in fc.options}
        listed = {o.id: o for o in (self.cls.options if self.cls is not None else [])
                  if fc.from_options and o.list == fc.from_options}
        suffix = f"@{ch.level}" if ch.key.endswith(f"@{ch.level}") else ""
        for p in ch.answer:
            if listed and p.startswith(ch.owner + "/"):
                p = p[len(ch.owner) + 1:]
            if p in listed:
                # a picked option-list option (Metamagic, Eldritch Invocations) is a feature of its
                # own, with the rules_id <owner>/<option id>, so it gets a library card
                o = listed[p]
                self.r.features.append(Feature(f"{ch.owner}/{o.id}", o.name, ch.level, "class", self.cls.source,
                                               self.rules.edition(self.cls)))
                self.grant(self.cls, f"{ch.owner}/{o.id}", o.grants, ch.level, suffix, f"{ch.label}: {o.name}")
            elif p in opts:
                o = opts[p]
                self.grant(e, f"{ch.owner}/{o.id}", o.grants, ch.level, suffix, f"{ch.label}: {o.name}")
                for lv, ids in o.always_prepared.items():
                    if lv <= self.level:
                        for x in ids:
                            self.r.always_prepared.setdefault(x, f"{ch.owner}/{o.id}")
            elif fc.from_feats is not None and ":feat:" in p:
                ft = _entry(self.rules, p, "feat")
                if ft is not None:
                    self.feat_queue.append((ft, ch.level, suffix, ch.key))
            elif fc.from_skills == "proficient":
                self.r.expertise.add(p)
            elif fc.from_skills == "all" and p in SKILL_IDS:
                self.r.skills.setdefault(p, ch.label)
            elif fc.from_tools and ":tool:" in p:
                self.r.tools.add(p.split(":")[-1])
            elif fc.from_languages and ":language:" in p:
                pass                       # added by language_choices(), once the rest is known

    def add_uses(self, e, f, u):
        if u.count is not None:
            n = u.count if isinstance(u.count, int) else max(u.count.min, self.mod(u.count.ability_mod))
        else:
            n = self.column(u.from_table, self.level) if self.cls is not None else 0
        name = f.name if f is not None else e.name
        self.r.uses.append({"rid": rid(e, f.id if f is not None else None), "name": name, "count": n,
                            "recharge": u.recharge, "regain": u.regain})
        # how the count is made, for templates (characters/layouts.py): a class column, an ability
        self.r.uses_how[rid(e, f.id if f is not None else None)] = (
            ("column", u.from_table) if u.from_table else ("ability", u.count.ability_mod, u.count.min)
            if not isinstance(u.count, int) else ("number", u.count))

    def mod(self, a):
        return (self.c.abilities.final()[a] - 10) // 2

    # ---- spellcasting
    def spellcasting(self):
        k, L = self.cls, self.level
        sc = k.spellcasting
        row = self.row(L)
        extra = row.model_extra or {}
        self.r.spellcasting = {"class": rid(k), "ability": sc.ability, "list": sc.list, "prepares": sc.prepares,
                               "pact_magic": sc.pact_magic, "slots": dict(row.slots or {}),
                               "cantrips": extra.get("cantrips") if isinstance(extra.get("cantrips"), int) else None,
                               "prepared": extra.get("prepared") if isinstance(extra.get("prepared"), int) else None}
        s = self.r.spellcasting
        owner = f"{rid(k)}/spellcasting"
        if s["cantrips"]:
            self.r.choices.append(Choice(f"{owner}/cantrips", owner, f"{k.name}: cantrips known", s["cantrips"],
                                         [], 1, answered_by="spellcasting"))
        if s["prepared"]:
            self.r.choices.append(Choice(f"{owner}/prepared", owner, f"{k.name}: prepared spells", s["prepared"],
                                         [], 1, answered_by="spellcasting"))

    # ---- checks
    def prereq_problems(self, ft, level):
        """([unmet parts], [parts the resolver can't read]) of a feat's prerequisite at a level.
        Ability scores are the character's final scores."""
        pre = ft.prerequisite
        unmet, unknown = [], []
        if not pre:
            return unmet, unknown
        final = self.c.abilities.final()
        names = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int",
                 "wisdom": "wis", "charisma": "cha"}
        for part in [p.strip() for p in pre.split(",")]:
            m = re.fullmatch(r"Level (\d+)\+", part)
            if m:
                if level < int(m.group(1)):
                    unmet.append(part)
                continue
            m = re.fullmatch(r"(\w+(?: or \w+)*) (\d+)\+", part)
            if m and all(w.lower() in names for w in m.group(1).split(" or ")):
                if not any(final[names[w.lower()]] >= int(m.group(2)) for w in m.group(1).split(" or ")):
                    unmet.append(part)
                continue
            if part in ("Spellcasting or Pact Magic Feature", "Spellcasting Feature"):
                if self.cls is None or self.cls.spellcasting is None:
                    unmet.append(part)
                continue
            if part == "Fighting Style Feature":
                if self.cls is None or not any(f.id == "fighting-style" and f.level <= level for f in self.cls.features):
                    unmet.append(part)
                continue
            unknown.append(part)
        return unmet, unknown

    def prerequisite(self, ft, level, why):
        unmet, unknown = self.prereq_problems(ft, level)
        for part in unmet:
            self.conflict("prerequisite", f"{ft.name} ({why}): needs {part}" + (f" (taken at level {level})"
                                                                                  if part.startswith("Level") else ""))
        for part in unknown:
            self.r.notes.append(f"{ft.name}: can't check the prerequisite {part!r} (not a form the resolver reads)")

    def check_increases(self):
        incs = self.c.abilities.increases
        used = set()
        for ch in self.r.choices:
            if ch.answered_by != "increases":
                continue
            mine = [i for i, x in enumerate(incs) if x.from_ == ch.increase_from]
            if not mine:
                continue
            used.update(mine)
            got = {}
            for i in mine:
                for a, v in incs[i].amounts().items():
                    got[a] = got.get(a, 0) + v
            ch.answer = [f"{a} +{v}" for a, v in got.items()]
            a = ch.asi
            bad = [x for x in got if x not in a.from_]
            if bad:
                self.conflict("increase", f"{ch.key}: {', '.join(bad)} can't be increased by {ch.increase_from}")
            if isinstance(a, AsiPoints):
                if sum(got.values()) != a.points or any(v > a.max_each for v in got.values()):
                    self.conflict("increase", f"{ch.key}: {got} isn't {a.points} points, at most {a.max_each} on one")
            elif isinstance(a, AsiChoice):
                if len(got) != a.choose or any(v != a.amount for v in got.values()):
                    self.conflict("increase", f"{ch.key}: {got} isn't +{a.amount} to {a.choose} abilit{'y' if a.choose == 1 else 'ies'}")
        for src, amounts in self.r.increases_expected:
            mine = [i for i, x in enumerate(incs) if x.from_ == src]
            used.update(mine)
            got = {}
            for i in mine:
                for a, v in incs[i].amounts().items():
                    got[a] = got.get(a, 0) + v
            if self.c.abilities.base is not None and got != amounts:
                self.conflict("increase", f"{src} grants {amounts}; abilities.increases has {got or 'nothing'}")
        for i, x in enumerate(incs):
            if i not in used and x.from_.split("@")[0] not in self.ruled:
                self.conflict("increase", f"abilities.increases[{i}] from {x.from_}: no ability increase in the build "
                                          f"comes from there")

    def check_proficient_picks(self):
        for ch in self.r.choices:
            if ch.key.split("/")[-1].split("@")[0] == "expertise":
                ch.allowed = sorted(self.r.skills)
            if ch.answer and ch.key.split("/")[-1].split("@")[0] in ("expertise",) and not ch.ruled:
                bad = [p for p in ch.answer if p not in self.r.skills]
                if bad:
                    self.conflict("expertise", f"{ch.key}: expertise in {', '.join(bad)} needs proficiency first")

    def check_character(self):
        c, r = self.c, self.r
        # saves
        if set(c.save_proficiencies) != r.saves:
            self.conflict("save", f"save_proficiencies {sorted(c.save_proficiencies)}; the rules give {sorted(r.saves)}")
        # skills
        have = {}
        for name in c.skill_proficiencies:
            sid = SKILL_BY_NAME.get(norm_name(name))
            if sid is None:
                self.conflict("skill", f"skill_proficiencies: {name!r} isn't a skill")
            else:
                have[sid] = name
        for sid in sorted(set(have) - set(r.skills)):
            self.conflict("skill", f"{SKILL_IDS[sid]}: proficient, but no grant or choice explains it")
        for sid in sorted(set(r.skills) - set(have)):
            self.conflict("skill", f"{SKILL_IDS[sid]}: {r.skills[sid]} grants it, but skill_proficiencies doesn't list it")
        exp = {SKILL_BY_NAME.get(norm_name(x), x) for x in c.expertise}
        if exp != r.expertise:
            self.conflict("expertise", f"expertise {sorted(exp)}; the choices give {sorted(r.expertise)}")
        # armour / weapons / tools
        pr = c.proficiencies
        if pr is not None:
            self.compare("armour", pr.armour, {ARMOUR_WORDS.get(t, t) for t in _tokens(pr.armour)} if pr.armour else set(),
                         {ARMOUR_WORDS.get(a, a) for a in r.armour})
            self.compare("weapons", pr.weapons, {self.weapon_word(t) for t in _tokens(pr.weapons)} if pr.weapons else set(),
                         {self.weapon_word(w) for w in r.weapons})
            self.compare("tools", pr.tools, {self.item_word("tool", t) for t in _tokens(pr.tools)} if pr.tools else set(),
                         set(r.tools))
            self.compare("languages", pr.languages,
                         {self.item_word("language", t) for t in _tokens(pr.languages)} if pr.languages else set(),
                         set(r.languages), code="language")
            self.check_senses(pr.senses)
        walk = r.speed.get("walk")
        if walk is not None and c.speed != walk:
            self.conflict("speed", f"speed {c.speed}; the rules give {walk}")
        self.check_spells()
        self.check_order()
        self.check_feat_lines()

    def weapon_word(self, t):
        t = WEAPON_WORDS.get(t, t)
        if t in ("simple", "martial"):
            return t
        return self.item_word("weapon", t)

    def item_word(self, kind, t):
        for cand in (t, _singular(t)):
            for e in self.rules.all(kind):
                if norm_name(e.name) == cand or e.id == cand.replace(" ", "-"):
                    return e.id
        return t

    def compare(self, what, text, have, rules_set, code="proficiency"):
        for x in sorted(have - rules_set):
            self.conflict(code, f"proficiencies.{what}: {x!r} isn't explained by any grant or choice")
        for x in sorted(rules_set - have):
            self.conflict(code, f"proficiencies.{what}: the rules give {x!r}, but it isn't listed")

    def check_senses(self, text):
        have = {}
        for m in re.finditer(r"([A-Za-z][A-Za-z -]*?)\s+(\d+)\s*(?:ft|feet)", _clean(text)):
            have[norm_name(m.group(1)).replace("-", " ")] = int(m.group(2))
        want = {k.replace("_", " ").replace("-", " "): v for k, v in self.r.senses.items()}
        if have != want:
            self.conflict("sense", f"proficiencies.senses {have or 'none'}; the rules give {want or 'none'}")

    def check_spells(self):
        sc, s = self.c.spellcasting, self.r.spellcasting
        if s is None:
            if sc is not None and self.r.cantrips == {} and not self.r.always_prepared:
                self.conflict("class", f"{self.cls.name} has no spellcasting, but character.yaml has a spellcasting block")
            return
        if sc is None:
            self.conflict("class", f"{self.cls.name} casts spells, but character.yaml has no spellcasting block")
            return
        if sc.ability != s["ability"]:
            self.conflict("class", f"spellcasting.ability {sc.ability}; {self.cls.name} casts with {s['ability']}")
        if {int(k): v for k, v in sc.slots.items()} != s["slots"]:
            self.conflict("slots", f"spellcasting.slots {sc.slots}; the {self.cls.name} table at level {self.level} "
                                   f"gives {s['slots']}")
        class_spells = [x for x in sc.spells if not (x.domain or x.always or x.source)]
        if s["prepared"] is not None:
            if sc.prepared_count != s["prepared"]:
                self.conflict("prepared", f"spellcasting.prepared_count {sc.prepared_count}; the table gives {s['prepared']}")
            if len(class_spells) > s["prepared"]:
                self.conflict("prepared", f"{len(class_spells)} prepared spells listed, more than the {s['prepared']} allowed")
        elif sc.prepared_count is not None and len(class_spells) != sc.prepared_count:
            self.conflict("prepared", f"{len(class_spells)} prepared spells listed, prepared_count {sc.prepared_count}")
        # the choice catalogue's spell keys are answered by these lists
        for ch in self.r.choices:
            if ch.answered_by != "spellcasting":
                continue
            cantrips = ch.key.endswith("/cantrips")
            if cantrips:
                # class cantrips: the list's entries with no `source`, less the extra cantrips the
                # class's own options grant (Thaumaturge), which are listed without a source too
                extra = sum(len(c.answer or []) for c in self.r.choices if "grant-cantrips" in c.key
                            and c.owner.startswith((rid(self.cls), rid(self.sub) if self.sub else "-")))
                n = sum(1 for x in sc.cantrips if not x.source) - extra
            else:
                n = len(class_spells)
            if n >= ch.choose:
                ch.answer = [f"{n} in character.yaml"]
            else:
                ch.answer = None
                ch.note = f"{n} of {ch.choose} in character.yaml"
            if n > ch.choose:
                self.conflict("cantrips" if cantrips else "prepared",
                              f"{n} {'cantrips' if cantrips else 'prepared spells'} from the class; the table gives {ch.choose}")
        names = {norm_name(x.name): x for x in sc.cantrips}
        for sid, owner in self.r.cantrips.items():
            sp = self.rules.get("spell", sid)
            if sp is not None and norm_name(sp.name) not in names:
                self.conflict("cantrips", f"{owner} grants the {sp.name} cantrip, but spellcasting.cantrips doesn't list it")
        # a subclass's always-prepared spells are listed with domain: true; a class feature's with always: true (3c)
        listed = {norm_name(x.name): ("domain" if x.domain else "always") for x in sc.spells if x.domain or x.always}
        want = {}
        for sid, owner in self.r.always_prepared.items():
            sp = self.rules.get("spell", sid)
            if sp is not None:
                want[norm_name(sp.name)] = (sp, owner, always_flag(owner, self.sub))
        for n_ in sorted(set(want) - set(listed)):
            sp, owner, flag = want[n_]
            self.conflict("always-prepared", f"{sp.name}: always prepared ({owner}), but not listed with {flag}: true")
        for n_ in sorted(set(listed) - set(want)):
            self.conflict("always-prepared", f"{n_}: listed with {listed[n_]}: true, but nothing makes it always prepared")
        top = max(s["slots"]) if s["slots"] else 0
        for x in list(sc.cantrips) + list(sc.spells):
            if x.source or getattr(x, "domain", False):      # always prepared (a subclass's spells): any list
                continue
            sp = self.rules.by_name("spell", x.name)
            if sp is None:
                continue
            lvl = getattr(x, "level", 0)
            if s["list"] not in sp.classes:
                self.conflict("spell", f"{x.name}: not a {s['list']} spell")
            if lvl > top:
                self.conflict("spell", f"{x.name}: level {lvl}, but the highest slot at level {self.level} is {top}")

    def check_order(self):
        order = self.c.classes[0].order
        k = self.cls
        first = next((fc for row in k.table[:1] for fid in row.features for f in k.features if f.id == fid
                      for fc in f.choices if fc.options), None)
        if first is None:
            if order:
                self.conflict("order", f"classes[0].order {order!r}, but {k.name} has no level 1 order choice")
            return
        f = next(f for f in k.features if first in f.choices)
        ch = self.r.choice(f"{rid(k, f.id)}/{first.id}")
        pick = next((o.name for o in first.options if ch and ch.answer and o.id == ch.answer[0]), None)
        if order and pick and norm_name(order) != norm_name(pick):
            self.conflict("order", f"classes[0].order {order!r}, but the {f.name} pick is {pick}")
        if order and ch and ch.answer is None:
            self.r.notes.append(f"classes[0].order {order!r}: answer {ch.key} to check it")

    def check_feat_lines(self):
        names = set()
        for frid, _ in self.r.feats:
            e = _entry(self.rules, frid, "feat")
            if e is not None:
                names.add(norm_name(e.name))
        for i, fl in enumerate(self.c.feats):
            if norm_name(fl.name) not in names:
                self.conflict("feat", f"feats[{i}] {fl.name!r}: the build doesn't take this feat")


def _check_intent(c: CharacterFile, rules, r: Resolution):
    """3c: every play_intent.must_use id names a rules entry (a conflict otherwise)."""
    from ..rules.check import resolve_rules_id
    from .models import must_use_parts
    if c.play_intent is None:
        return
    for item in c.play_intent.must_use:
        rid_, _ = must_use_parts(item)
        try:
            resolve_rules_id(rules, rid_)
        except KeyError as e:
            r.conflicts.append(Conflict("intent", f"play_intent.must_use {item!r}: {e.args[0]}"))


def always_flag(owner: str, sub) -> str:
    """How character.yaml lists an always-prepared spell: `domain` for the subclass's (and its options'),
    `always` for any other feature's (3c: the Ranger's Favored Enemy)."""
    return "domain" if sub is not None and str(owner).startswith(rid(sub)) else "always"


def resolve(c: CharacterFile, rules, level: int | None = None, check_fields: bool = True) -> Resolution:
    """Resolve a character (see the module doc). check_fields=False: the build alone (the smoke
    tests, `characters new` before it writes the display fields)."""
    r = _Resolver(c, rules, level, check_fields).run()
    _spell_editions(c, rules, r)
    if check_fields:
        _check_intent(c, rules, r)
    return r


def _spell_editions(c: CharacterFile, rules, r: Resolution):
    """3c: an edition note for each of the character's spells from another edition than its `rules:`
    (a 2014 spell in a 2024 game: information, like a class or background's)."""
    sc = c.spellcasting
    names = [x.name for x in sc.cantrips] + [x.name for x in sc.spells] if sc is not None else []
    seen = set()
    for n in names:
        e = rules.by_name("spell", n)
        if e is None or e.id in seen:
            continue
        seen.add(e.id)
        ed = rules.edition(e)
        if ed and ed != c.rules:
            r.edition_notes.append(f"spell {e.name} ({rid(e)}) is a {ed} option; the character uses the {c.rules} rules")


# ---------------------------------------------------------------- output
def choice_data(ch: Choice) -> dict:
    d = {"key": ch.key, "what": ch.label, "level": ch.level, "choose": ch.choose,
         "answered_by": ch.answered_by, "answer": ch.answer, "allowed": ch.allowed}
    if ch.creation_only:
        d["creation_only"] = True
    if ch.ruled:
        d["ruled"] = True
    if ch.note:
        d["note"] = ch.note
    if ch.left:
        d["open"] = ch.left
    return d


def to_data(r: Resolution) -> dict:
    """The resolution as plain data (`characters resolve --format yaml`)."""
    by_level: dict = {}
    for f in r.features:
        by_level.setdefault(f.level, []).append({"rules_id": f.rid, "name": f.name, "origin": f.origin,
                                                 "source": f.source, "edition": f.edition})
    return {
        "level": r.level, "rules": r.rules,
        "features": {lv: by_level[lv] for lv in sorted(by_level)},
        "grants": {"saves": sorted(r.saves), "skills": sorted(r.skills), "expertise": sorted(r.expertise),
                   "armour": sorted(r.armour), "weapons": sorted(r.weapons), "tools": sorted(r.tools),
                   "languages": sorted(r.languages), "senses": dict(r.senses), "speed": dict(r.speed),
                   "resistances": sorted(r.resistances), "cantrips": sorted(r.cantrips),
                   "feats": [f"{x}@{lv}" for x, lv in r.feats]},
        "spellcasting": ({**r.spellcasting, "always_prepared": sorted(r.always_prepared)}
                         if r.spellcasting else None),
        "columns": r.columns,
        "uses": r.uses,
        "open_choices": [choice_data(c) for c in r.open],
        "conflicts": [str(c) for c in r.conflicts],
        "rulings_needed": r.rulings_needed,
        **({"rulings_pending": r.rulings_pending} if r.rulings_pending else {}),   # absent when none: packs unchanged
        "edition_notes": r.edition_notes,
        "notes": r.notes,
    }


def _short(ids, n=8):
    ids = list(ids)
    return ", ".join(ids[:n]) + (f", … ({len(ids)} in all)" if len(ids) > n else "")


def text_lines(r: Resolution, name: str) -> list[str]:
    out = [f"{name}: level {r.level}, {r.rules} rules"]
    out.append("Features by level:")
    for f in sorted(r.features, key=lambda f: f.level):
        out.append(f"  {f.level:>2}  {f.rid}  ({f.name}; {f.source}{', ' + f.edition if f.edition else ''})")
    out.append("Grants:")
    for k, v in (("saves", sorted(r.saves)), ("skills", sorted(r.skills)), ("expertise", sorted(r.expertise)),
                 ("armour", sorted(r.armour)), ("weapons", sorted(r.weapons)), ("tools", sorted(r.tools)),
                 ("languages", sorted(r.languages)), ("resistances", sorted(r.resistances)),
                 ("cantrips", sorted(r.cantrips)), ("feats", [f"{x}@{lv}" for x, lv in r.feats])):
        out.append(f"  {k}: {', '.join(v) or '-'}")
    out.append(f"  senses: {r.senses or '-'}   speed: {r.speed or '-'}")
    if r.spellcasting:
        s = r.spellcasting
        out.append(f"Spellcasting ({s['ability']}, {'Pact Magic' if s['pact_magic'] else 'slots'}): slots {s['slots']}, "
                   f"cantrips {s['cantrips']}, prepared {s['prepared']}; always prepared: "
                   f"{', '.join(sorted(r.always_prepared)) or '-'}")
    if r.columns:
        out.append(f"Class columns: {r.columns}")
    if r.uses:
        out.append("Uses: " + "; ".join(f"{u['name']} {u['count']}/{u['recharge']}" for u in r.uses))
    out.append(f"Open choices ({len(r.open)}):")
    for c in r.open:
        out.append(f"  {c.key}: pick {c.choose} ({c.label}{'; ' + c.note if c.note else ''})"
                   + (f" from {_short(c.allowed)}" if c.allowed else ""))
    out.append(f"Conflicts ({len(r.conflicts)}):")
    out += [f"  {c}" for c in r.conflicts]
    if r.rulings_needed:
        out.append(f"Rulings needed ({len(r.rulings_needed)}):")
        out += [f"  {x}" for x in r.rulings_needed]
    if r.rulings_pending:
        out.append(f"Rulings pending ({len(r.rulings_pending)}; draft builds only):")
        out += [f"  {x}" for x in r.rulings_pending]
    if r.edition_notes:
        out.append("Edition notes:")
        out += [f"  {x}" for x in r.edition_notes]
    out += [f"Note: {x}" for x in r.notes]
    return out


def choices_lines(r: Resolution) -> list[str]:
    """The full choice catalogue (`characters choices`): answered and open."""
    out = []
    for c in sorted(r.choices, key=lambda c: (c.level, c.key)):
        state = ("creation only" if c.creation_only and c.answer is None else "ruled" if c.ruled and c.answer is None
                 else "OPEN" if c.is_open else "answered")
        ans = f" = {', '.join(c.answer)}" if c.answer else ""
        how = "" if c.answered_by == "choices" else f" [{c.answered_by}]"
        part = f" ({c.left} still to pick)" if c.left else ""
        out.append(f"{c.level:>2}  {state:<13} {c.key}: pick {c.choose}{how}{ans}{part}"
                   + (f"  (from {_short(c.allowed, 6)})" if c.allowed else ""))
    out.append(f"{len(r.choices)} choice(s), {len(r.open)} open")
    return out
