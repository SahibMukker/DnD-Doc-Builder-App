"""Shared helpers: paths, fonts, data loading, derived character numbers, text templates.

Every renderer imports this. Nothing in here is specific to one character.

`{{ }}` templates are evaluated by safe_eval(): a small whitelist over Python's ast (the builtin eval is never used).
"""
import ast
import contextlib
import glob
import math
import os
from pathlib import Path
import re
from collections.abc import Mapping

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont

from .content_yaml import load_data
from .markdown_lite import Markup, escape
from .paths import FONTS_DIR

ABILS = ["str", "dex", "con", "int", "wis", "cha"]
ABIL_NAMES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
              "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}
ABIL_SHORT = {a: a.capitalize() for a in ABILS}

# 2024 skill list, in sheet order
SKILLS = [
    ("Acrobatics", "dex"), ("Animal Handling", "wis"), ("Arcana", "int"), ("Athletics", "str"),
    ("Deception", "cha"), ("History", "int"), ("Insight", "wis"), ("Intimidation", "cha"),
    ("Investigation", "int"), ("Medicine", "wis"), ("Nature", "int"), ("Perception", "wis"),
    ("Performance", "cha"), ("Persuasion", "cha"), ("Religion", "int"), ("Sleight of Hand", "dex"),
    ("Stealth", "dex"), ("Survival", "wis"),
]


# ---------------------------------------------------------------- fonts
_fonts_done = False


def font_path(name):
    p = FONTS_DIR / name
    if not p.exists():
        raise FileNotFoundError(f"Font {name} not found in {FONTS_DIR}")
    return str(p)


def register_fonts():
    """Body = Carlito, Head = Caladea (metric-compatible with Calibri / Cambria)."""
    global _fonts_done
    if _fonts_done:
        return
    pdfmetrics.registerFont(TTFont("Body", font_path("Carlito-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("Body-B", font_path("Carlito-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Body-I", font_path("Carlito-Italic.ttf")))
    pdfmetrics.registerFont(TTFont("Body-BI", font_path("Carlito-BoldItalic.ttf")))
    pdfmetrics.registerFont(TTFont("Head", font_path("Caladea-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Head-R", font_path("Caladea-Regular.ttf")))
    registerFontFamily("Body", normal="Body", bold="Body-B", italic="Body-I", boldItalic="Body-BI")
    _fonts_done = True


# ---------------------------------------------------------------- data
def load_yaml(path):
    """A user YAML file (character, official, library, campaign): safe loader, no anchors or
    aliases, 256 KB cap (content_yaml)."""
    return load_data(path) or {}


def sgn(n):
    """+2 / +0 / -1 formatting."""
    n = int(n)
    return f"+{n}" if n >= 0 else str(n)


def _half(x):
    """Integer half, rounded down (templates: half(level))."""
    if not isinstance(x, int):
        raise TypeError("half() takes a whole number")
    return x // 2


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


class _Attr(dict):
    """dict with attribute access, used inside {{ }} templates: mod.wis, score.str."""
    __getattr__ = dict.get


class _Cards(dict):
    """Character.features(): library cards rendered on lookup (and kept)."""
    def __init__(self, ch, raw):
        super().__init__({k: v[0] for k, v in raw.items()})
        self._ch, self._paths, self._done = ch, {k: v[1] for k, v in raw.items()}, {}

    def __getitem__(self, name):
        if name not in self._done:
            card = dict(self._ch._library_entry(dict.__getitem__(self, name), self._paths[name]))
            card.setdefault("source", dict.__getitem__(self, name).get("source"))
            self._done[name] = card
        return self._done[name]

    def get(self, name, default=None):
        return self[name] if name in self else default


def num(x):
    """A number without a trailing .0: 9.5 -> '9.5', 10.0 -> '10' (format 'g')."""
    return format(x, "g")


# ---------------------------------------------------------------- {{ }} templates: safe evaluator
class TemplateError(ValueError):
    """A {{ }} template that can't be evaluated: unknown name, refused syntax, or over a cap."""


TEMPLATE_HELPERS = frozenset({"sgn", "half", "max", "min", "floor", "ceil", "skill", "skill_line", "num", "const"})
# const(N): a rule constant ("DC {{const(10)}}" for the concentration save). It takes one whole-number
# literal and prints it, so the text reads exactly as before; the marker tells the stale-literal
# check (levelup.literal_checks: templates are left out) and the generation validators that the
# number is a rule of the game, not one of the character's derived values.
MAX_EXPRESSION = 200        # characters in one {{ }} expression
MAX_STRING = 2_000          # characters in a string result (or any intermediate string)
MAX_NUMBER = 10 ** 6        # |value| of any number met while evaluating

_BINOPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
           ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}
_COMPARE = {ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b,
            ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class _SafeEval:
    """Evaluates one parsed expression. Allowed: int / float / str constants; + - * / and unary -;
    comparisons and `a if test else b` (the skill library's Channel Divinity uses line needs
    them); names from the namespace (never starting with _); `name.attr` and `name[constant]` on
    a mapping or list name; calls to TEMPLATE_HELPERS with plain positional arguments.
    Everything else is refused."""

    def __init__(self, names):
        self.names = names

    def check(self, v):
        if _is_number(v):
            if isinstance(v, float) and not math.isfinite(v):
                raise TemplateError("number is not finite")
            if abs(v) > MAX_NUMBER:
                raise TemplateError(f"number {v!r} is over the {MAX_NUMBER:,} limit")
        elif isinstance(v, str) and len(v) > MAX_STRING:
            raise TemplateError(f"text is {len(v):,} characters, over the {MAX_STRING:,} limit")
        return v

    def visit(self, node):
        fn = getattr(self, "v_" + type(node).__name__, None)
        if fn is None:
            raise TemplateError(f"{type(node).__name__} is not allowed in a template")
        return self.check(fn(node))

    def v_Constant(self, n):
        if type(n.value) not in (int, float, str):
            raise TemplateError(f"constant {n.value!r} is not allowed (numbers and text only)")
        return n.value

    def _lookup(self, name):
        if name.startswith("_"):
            raise TemplateError(f"name {name!r} is not allowed (starts with _)")
        if name not in self.names:
            raise TemplateError(f"unknown name {name!r}")
        return self.names[name]

    def v_Name(self, n):
        if n.id in TEMPLATE_HELPERS:
            raise TemplateError(f"{n.id!r} is a helper: call it, e.g. {n.id}(...)")
        return self._lookup(n.id)

    def _container(self, node, what):
        if not isinstance(node, ast.Name):
            raise TemplateError(f"{what} is only allowed directly on a name (mod.wis, slots[1])")
        return self.v_Name(node)

    def v_Attribute(self, n):
        obj = self._container(n.value, "attribute access")
        if n.attr.startswith("_"):
            raise TemplateError(f"attribute {n.attr!r} is not allowed (starts with _)")
        if not isinstance(obj, Mapping):
            raise TemplateError(f"{n.value.id!r} has no attributes")
        if n.attr not in obj:
            raise TemplateError(f"unknown name {n.value.id}.{n.attr}")
        return obj[n.attr]

    def v_Subscript(self, n):
        obj = self._container(n.value, "indexing")
        if not isinstance(n.slice, ast.Constant) or type(n.slice.value) not in (int, str):
            raise TemplateError("an index must be a single number or text constant (slots[1])")
        key = n.slice.value
        if isinstance(key, str) and key.startswith("_"):
            raise TemplateError(f"index {key!r} is not allowed (starts with _)")
        if isinstance(obj, Mapping):
            if key not in obj:
                raise TemplateError(f"unknown entry {n.value.id}[{key!r}]")
            return obj[key]
        if isinstance(obj, (list, tuple)) and isinstance(key, int):
            if not -len(obj) <= key < len(obj):
                raise TemplateError(f"{n.value.id}[{key}] is out of range")
            return obj[key]
        raise TemplateError(f"{n.value.id!r} can't be indexed")

    def v_Call(self, n):
        if not isinstance(n.func, ast.Name) or n.func.id not in TEMPLATE_HELPERS:
            what = n.func.id if isinstance(n.func, ast.Name) else type(n.func).__name__
            raise TemplateError(f"calling {what!r} is not allowed (helpers: {', '.join(sorted(TEMPLATE_HELPERS))})")
        if n.keywords:
            raise TemplateError("keyword arguments are not allowed in a template")
        if any(isinstance(a, ast.Starred) for a in n.args):
            raise TemplateError("*arguments are not allowed in a template")
        if n.func.id == "const":
            a = n.args[0] if len(n.args) == 1 else None
            if not (isinstance(a, ast.Constant) and type(a.value) is int and a.value >= 0):
                raise TemplateError("const() takes one whole-number literal: {{const(10)}}")
            return self.check(a.value)
        fn = self._lookup(n.func.id)
        args = [self.visit(a) for a in n.args]
        if any(not (_is_number(a) or isinstance(a, str)) for a in args):
            raise TemplateError(f"{n.func.id}() takes numbers or text")
        try:
            return fn(*args)
        except TemplateError:
            raise
        except Exception as e:  # a helper rejecting its input (skill('Nope'), half(1.5), max())
            raise TemplateError(f"{n.func.id}(): {type(e).__name__}: {e}") from None

    def v_BinOp(self, n):
        op = _BINOPS.get(type(n.op))
        if op is None:
            raise TemplateError(f"operator {type(n.op).__name__} is not allowed (only + - * /)")
        a, b = self.visit(n.left), self.visit(n.right)
        if isinstance(n.op, ast.Add) and isinstance(a, str) and isinstance(b, str):
            if len(a) + len(b) > MAX_STRING:
                raise TemplateError(f"text would be over the {MAX_STRING:,}-character limit")
            return a + b
        if not (_is_number(a) and _is_number(b)):
            raise TemplateError(f"{type(n.op).__name__} needs two numbers (or + on two texts)")
        try:
            return op(a, b)
        except ZeroDivisionError:
            raise TemplateError("division by zero") from None

    def v_UnaryOp(self, n):
        if not isinstance(n.op, ast.USub):
            raise TemplateError(f"operator {type(n.op).__name__} is not allowed (only unary -)")
        v = self.visit(n.operand)
        if not _is_number(v):
            raise TemplateError("unary - needs a number")
        return -v

    def v_Compare(self, n):
        left = self.visit(n.left)
        for op, right_node in zip(n.ops, n.comparators):
            fn = _COMPARE.get(type(op))
            if fn is None:
                raise TemplateError(f"comparison {type(op).__name__} is not allowed")
            right = self.visit(right_node)
            if not ((_is_number(left) and _is_number(right)) or (isinstance(left, str) and isinstance(right, str))):
                raise TemplateError("comparisons need two numbers or two texts")
            if not fn(left, right):
                return False
            left = right
        return True

    def v_IfExp(self, n):
        return self.visit(n.body) if self.visit(n.test) else self.visit(n.orelse)


def safe_eval(expr, names):
    """Evaluate one {{ }} expression against `names` (see _SafeEval for what is allowed).
    Raises TemplateError, never runs arbitrary code."""
    if len(expr) > MAX_EXPRESSION:
        raise TemplateError(f"expression is {len(expr)} characters, over the {MAX_EXPRESSION} limit")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as e:
        raise TemplateError(f"not a valid expression ({e.msg})") from None
    v = _SafeEval(names).visit(tree.body)
    if not (_is_number(v) or isinstance(v, (str, bool))):
        raise TemplateError(f"result must be text or a number, not {type(v).__name__}")
    return v


TEMPLATE_RE = re.compile(r"\{\{(.+?)\}\}")

# character.yaml text that reaches a v2 Paragraph (the layout kit reads these through
# Character.field_md / field_plain, which refuse any other path). `*` is any key, `[]` any item.
#   Markdown-lite (same strict rules as content): text only ever drawn in a Paragraph.
MARKDOWN_FIELDS = (
    "class_line", "ac.sub", "skill_proficiencies.*", "skill_notes.*", "extra_skills[].note",
    "proficiencies.armour", "proficiencies.weapons", "proficiencies.tools", "proficiencies.languages",
    "proficiencies.languages_note", "proficiencies.senses",
    "spellcasting.cantrips[].source", "spellcasting.spells[].source",
)
#   Plain (templates only, no markup; escaped in a Paragraph): text that is also written to the
#   official sheet (official-sheet fields stay plain) or used as a name.
PLAIN_FIELDS = (
    "name", "short_name", "player", "species", "background", "alignment", "xp", "classes[].class",
    "details.age", "details.height", "details.eyes", "details.hair", "skill_proficiencies (names)",
    "extra_skills[].name", "spellcasting.cantrips[].name", "spellcasting.spells[].name",
)


def field_values(d, pattern):
    """[(path, value)] for every value of character data `d` that a field pattern names."""
    if pattern.endswith(" (names)"):
        key = pattern[:-len(" (names)")]
        m = d.get(key) or {}
        return [(f"{key} key {k!r}", k) for k in m] if isinstance(m, dict) else []
    out = [("", d)]
    for part in pattern.split("."):
        nxt = []
        key, many = (part[:-2], True) if part.endswith("[]") else (part, False)
        for path, v in out:
            if key == "*":
                if isinstance(v, dict):
                    nxt += [(f"{path}.{k}".lstrip("."), x) for k, x in v.items()]
                continue
            if not isinstance(v, dict) or key not in v:
                continue
            v, path = v[key], f"{path}.{key}".lstrip(".")
            if many:
                if isinstance(v, list):
                    nxt += [(f"{path}[{i}]", x) for i, x in enumerate(v)]
            else:
                nxt.append((path, v))
        out = nxt
    return [(p, v) for p, v in out if v is not None]


# The committed SRD card library (Phase 3b): base-layout characters read it first. A module attribute
# so tests can point it at a snapshot.
BUILTIN_LIBRARY = Path(__file__).resolve().parent / "library"


class Character:
    """Loads a character folder and works out every derived number.

    The character folder holds character.yaml (and optionally official.yaml and the v2/ and
    guide/ content folders). If character.yaml names a campaign, <campaign dir>/<name>/campaign.yaml
    is loaded too, from the first of `campaign_dirs` that has it.

    library_dirs: rules library folders (spells*.yaml, features/*.yaml, guide/*.yaml), in order;
    the campaign's library/ and the character's own library/ are added after them (later wins).
    """

    def __init__(self, folder, library_dirs=(), campaign_dirs=()):
        self.folder = os.path.abspath(folder)
        self.library_dirs = [os.path.abspath(p) for p in library_dirs]
        self.const_log = {}      # {(where, text, offset): {value, before}}: every {{const(N)}} filled (check_math)
        self.campaign_dirs = [os.path.abspath(p) for p in campaign_dirs]
        # True while building from YAML content: library text is Markdown-lite (rendered when
        # loaded), and t() / tt() pass already-rendered text through unchanged. See markdown_text().
        self.markdown = False
        # Base layouts (characters/layouts.py) set these: the resolver's context, and the extra
        # template names it derives. Empty for a character with its own layout files.
        self.layout = None
        self.extra_ns = {}
        self.d = load_yaml(os.path.join(self.folder, "character.yaml"))
        d = self.d
        self.name = d["name"]
        self.short = d.get("short_name", self.name.split()[0])
        self.player = d.get("player", "")
        self.classes = d["classes"]
        self.level = sum(c["level"] for c in self.classes)
        self.pb = 2 + (self.level - 1) // 4
        self.score = _Attr({a: int(d["abilities"][a]) for a in ABILS})
        self.mod = _Attr({a: (self.score[a] - 10) // 2 for a in ABILS})
        self.save_prof = set(d.get("save_proficiencies", []))
        self.save = _Attr({a: self.mod[a] + (self.pb if a in self.save_prof else 0) for a in ABILS})
        self.skill_prof = {k.lower(): v for k, v in (d.get("skill_proficiencies") or {}).items()}
        self.expertise = {k.lower() for k in (d.get("expertise") or [])}
        sc = d.get("spellcasting") or None
        self.spellcasting = sc
        if sc:
            a = sc["ability"]
            self.cast_mod = self.mod[a]
            self.dc = 8 + self.pb + self.cast_mod
            self.atk = self.pb + self.cast_mod
        else:
            self.cast_mod = self.dc = self.atk = None
        self.campaign = self._load_campaign()

    # ---- campaign
    def campaign_folder(self):
        """The folder holding this character's campaign.yaml (its rules/ layer lives there), or None."""
        name = self.d.get("campaign")
        for base in self.campaign_dirs if name else ():
            if os.path.exists(os.path.join(base, name, "campaign.yaml")):
                return os.path.join(base, name)
        return None

    def _load_campaign(self):
        name = self.d.get("campaign")
        if not name:
            return {}
        for base in self.campaign_dirs:
            p = os.path.join(base, name, "campaign.yaml")
            if os.path.exists(p):
                return load_yaml(p)
        return {}

    # ---- numbers
    def skill_bonus(self, skill):
        abil = dict(SKILLS).get(skill) or self._extra_skill(skill)["ability"]
        b = self.mod[abil]
        k = skill.lower()
        extra = {e["name"].lower(): e for e in self.d.get("extra_skills") or []}
        if k in self.skill_prof or (k in extra and extra[k].get("proficient")):
            b += self.pb
        if k in self.expertise:
            b += self.pb
        return b

    def _extra_skill(self, skill):
        for s in self.d.get("extra_skills") or []:
            if s["name"] == skill:
                return s
        raise KeyError(skill)

    def passive(self, skill):
        return 10 + self.skill_bonus(skill)

    @property
    def hit_dice(self):
        parts = {}
        for c in self.classes:
            parts[c["hit_die"]] = parts.get(c["hit_die"], 0) + c["level"]
        return " + ".join(f"{n}d{die}" for die, n in parts.items())

    @property
    def hp_max(self):
        """Fixed-average HP (2024): max die + Con at level 1, then die/2 + 1 + Con per level.
        character.yaml can override with hp_max if HP was rolled."""
        if self.d.get("hp_max"):
            return int(self.d["hp_max"])
        hp = 0
        first = True
        for c in self.classes:
            for _ in range(c["level"]):
                if first:
                    hp += c["hit_die"] + self.mod.con
                    first = False
                else:
                    hp += c["hit_die"] // 2 + 1 + self.mod.con
        bonus = self.d.get("hp_bonus_per_level", 0) * self.level
        return hp + bonus

    @property
    def ac_modes(self):
        """character.yaml ac.modes: {snake_case name: AC}, e.g. {two_handed: 16, shield_of_faith: 20}."""
        return {k: int(v) for k, v in ((self.d.get("ac") or {}).get("modes") or {}).items()}

    def hp_range(self):
        """(lowest, highest) hp_max a rolled character can have: the first level's die is its
        maximum, every later level rolls 1..die (at least 1 HP per level after Con)."""
        lo = hi = 0
        first = True
        for c in self.classes:
            for _ in range(c["level"]):
                if first:
                    lo = hi = c["hit_die"] + self.mod.con
                    first = False
                else:
                    lo += max(1, 1 + self.mod.con)
                    hi += max(1, c["hit_die"] + self.mod.con)
        bonus = self.d.get("hp_bonus_per_level", 0) * self.level
        return lo + bonus, hi + bonus

    @property
    def initiative(self):
        # 3c: the Alert feat's Initiative Proficiency adds the Proficiency Bonus (SRD 5.2.1, Alert), unless
        # character.yaml sets its own initiative_bonus (an older character records the total there)
        alert = any(str((f or {}).get("name", "")).strip().lower() == "alert" for f in self.d.get("feats") or []) \
            and "initiative_bonus" not in self.d
        return self.mod.dex + int(self.d.get("initiative_bonus", 0)) + (self.pb if alert else 0)

    def cls_level(self, name):
        for c in self.classes:
            if c["class"].lower() == name.lower():
                return c["level"]
        return 0

    # ---- templates
    def ns(self):
        """Names usable inside {{ }} in library and character text."""
        ns = dict(pb=self.pb, level=self.level, mod=self.mod, score=self.score, save=self.save,
                  dc=self.dc, atk=self.atk, cast_mod=self.cast_mod, name=self.name, short=self.short,
                  sgn=sgn, half=_half, floor=math.floor, ceil=math.ceil, max=max, min=min, num=num,
                  hp=self.hp_max, player=self.player, ac=self.d["ac"]["value"], hit_dice=self.hit_dice,
                  initiative=self.initiative, speed=self.d.get("speed", 30),
                  ac_modes=_Attr(self.ac_modes))
        for c in self.classes:
            ns[slug(c["class"]).replace("-", "_") + "_level"] = c["level"]
        sc = self.spellcasting or {}
        ns["slots"] = {int(k): v for k, v in (sc.get("slots") or {}).items()}
        ns["cast_name"] = ABIL_NAMES.get(sc.get("ability"), "spellcasting ability")
        ns["prepared"] = sc.get("prepared_count")
        dom = [s["name"] for s in sc.get("spells", []) if s.get("domain")]
        ns["domain_spells_b"] = and_list_bold(dom) if dom else ""
        ns["species"] = self.d.get("species", "")
        ns["order"] = (self.classes[0].get("order") or "").lower()      # Divine Order etc., lower case
        cl = self.cls_level("Cleric")
        ns["divine_spark_dice"] = f"{1 if cl < 7 else 2 if cl < 13 else 3 if cl < 18 else 4}d8"
        ns["skill"] = self.skill_bonus
        ns["skill_line"] = self.skill_line
        ns.update(self.extra_ns)
        ns.update(self.d.get("vars") or {})
        return ns

    def skill_line(self, skill):
        """One sentence explaining how a skill bonus is made up."""
        k = skill.lower()
        try:
            abil = dict(SKILLS).get(skill) or self._extra_skill(skill)["ability"]
        except KeyError:
            return ""
        extra = {e["name"].lower(): e for e in self.d.get("extra_skills") or []}
        prof = k in self.skill_prof or (k in extra and extra[k].get("proficient"))
        b = sgn(self.skill_bonus(skill))
        if prof:
            return f"You're proficient, so it's d20 + your {ABIL_NAMES[abil]} modifier + your proficiency bonus ({b})."
        return f"You're not proficient, so it's d20 + your {ABIL_NAMES[abil]} modifier ({b})."

    # ---- library (rules libraries, then campaign library, then the character's own; later wins)
    def library_folders(self):
        """The built-in SRD library first (base-layout characters only: Phase 3b's cards and guide
        sections), then the rules libraries given, the campaign's, the character's own; later wins."""
        from .characters.layouts import uses_base
        builtin = str(BUILTIN_LIBRARY)
        out = ([builtin] if os.path.isdir(builtin) and uses_base(self.folder) else []) + list(self.library_dirs)
        name = self.d.get("campaign")
        if name:
            for base in self.campaign_dirs:
                p = os.path.join(base, name, "library")
                if os.path.isdir(p):
                    out.append(p)
                    break
        out.append(os.path.join(self.folder, "library"))
        return out

    def spells(self):
        sp = {}
        for base in self.library_folders():
            for p in sorted(glob.glob(os.path.join(base, "spells*.yaml"))):
                for s in load_yaml(p).get("spells", []):
                    sp[s["name"]] = self._library_entry(s, p)
        return sp

    def features(self):
        """{name: card}. A card is rendered when it's looked up (lib[name], lib.get(name)), so a card
        the character doesn't use (another class's, in the built-in library) never has to evaluate
        for it; items() gives the cards as written (rules_id, for finding a card)."""
        raw = {}
        for base in self.library_folders():
            for p in sorted(glob.glob(os.path.join(base, "features", "*.yaml"))):
                doc = load_yaml(p)
                for f in doc.get("features", []):
                    f = dict(f)
                    f.setdefault("source", doc.get("source"))
                    raw[f["name"]] = (f, p)
        return _Cards(self, raw)

    def _library_entry(self, entry, path):
        """In Markdown mode, a library entry with every text field rendered (Markdown-lite and
        templates); otherwise the entry as loaded."""
        if not self.markdown:
            return entry
        return self.render_tree(entry, f"{path}: {entry.get('name', '?')}")

    def render_tree(self, obj, where):
        """md() through nested lists / dicts (keys are kept as they are)."""
        if isinstance(obj, str):
            return self.md(obj, where)
        if isinstance(obj, list):
            return [self.render_tree(x, f"{where}[{i}]") for i, x in enumerate(obj)]
        if isinstance(obj, dict):
            # rules_id (library cards) is metadata for check-library, `generated` (Phase 3b) the
            # writer's stamp: never rendered or printed
            return {k: (v if k in ("rules_id", "generated") else self.render_tree(v, f"{where}.{k}"))
                    for k, v in obj.items()}
        return obj

    def log_consts(self, text, where=None):
        """Record each {{const(N)}} in `text` with the text just before it, so check_math can skip exactly
        that occurrence of N in the PDF (render writes the log next to each PDF: consts_sidecar)."""
        if not isinstance(text, str) or "const(" not in text:
            return
        for m in TEMPLATE_RE.finditer(text):
            c = re.fullmatch(r"\s*const\(\s*(\d+)\s*\)\s*", m.group(1))
            if c:
                head = text[:m.start()]
                prev = list(TEMPLATE_RE.finditer(head))
                # only the plain text since the last template: another template prints a value we don't know here
                before = head[prev[-1].end():] if prev else head
                before = before.replace("*", "").replace("\\", "")
                self.const_log[(where, text, m.start())] = {"value": c.group(1), "before": before[-40:],
                                                            "where": where or ""}

    def md(self, text, where=None):
        """Markdown-lite paragraph text -> ReportLab markup, templates filled (results escaped)."""
        from .markdown_lite import MarkdownError, MarkupError, md_to_rl
        self.log_consts(text, where)
        ns = self.ns()
        try:
            return md_to_rl(text, fill=lambda e: self.eval_template(e, where, ns))
        except (MarkdownError, MarkupError) as e:
            raise type(e)(f"{where + ': ' if where else ''}{e}") from None

    def plain(self, text, where=None):
        """A plain-text field (drawn as is): templates filled, no markup allowed."""
        from .markdown_lite import MarkdownError, plain
        self.log_consts(text, where)
        ns = self.ns()
        try:
            return plain(text, fill=lambda e: self.eval_template(e, where, ns))
        except MarkdownError as e:
            raise MarkdownError(f"{where + ': ' if where else ''}{e}") from None

    @contextlib.contextmanager
    def markdown_text(self):
        """While building v2 / guide from YAML content: library text is Markdown-lite, and the
        layout kits' own t() / tt() calls receive text the block renderer already rendered."""
        old = self.markdown
        self.markdown = True
        try:
            yield self
        finally:
            self.markdown = old

    def field_md(self, value, path):
        """A Markdown-lite character.yaml field (MARKDOWN_FIELDS) for a Paragraph. Outside a
        content build (Character.markdown off: a layout kit used directly) the value is used as
        it is."""
        if path not in MARKDOWN_FIELDS:
            raise KeyError(f"{path} is not a Markdown-lite character field (common.MARKDOWN_FIELDS)")
        if not self.markdown or value is None:
            return value
        return self.md(str(value), f"character.yaml {path}")

    def field_plain(self, value, path):
        """A plain character.yaml field (PLAIN_FIELDS) for a Paragraph: templates filled, escaped."""
        if path not in PLAIN_FIELDS:
            raise KeyError(f"{path} is not a plain character field (common.PLAIN_FIELDS)")
        if not self.markdown or value is None:
            return value
        return escape(self.plain(str(value), f"character.yaml {path}"))

    def eval_template(self, expr, where=None, ns=None):
        """One {{ }} expression's value (safe_eval). Errors name `where` (file and block)."""
        try:
            return safe_eval(expr, self.ns() if ns is None else ns)
        except TemplateError as e:
            raise TemplateError(f"{where + ': ' if where else ''}{{{{{expr}}}}}: {e}") from None

    def t(self, text, where=None):
        """Fill {{ expression }} placeholders, e.g. 'DC {{8 + pb + mod.cha}}' -> 'DC 9'."""
        if self.markdown or not isinstance(text, str) or "{{" not in text:
            return text
        self.log_consts(text, where)
        ns = self.ns()
        return TEMPLATE_RE.sub(lambda m: str(self.eval_template(m.group(1), where, ns)), text)

    def tt(self, obj, where=None):
        """Apply t() through nested lists / dicts."""
        if self.markdown:
            return obj
        if isinstance(obj, str):
            return self.t(obj, where)
        if isinstance(obj, list):
            return [self.tt(x, where) for x in obj]
        if isinstance(obj, dict):
            return {k: self.tt(v, where) for k, v in obj.items()}
        return obj


def and_list_bold(items):
    """['A','B','C','D'] -> '<b>A, B, C</b> and <b>D</b>' (Markup: the names are escaped, so the
    result is safe ReportLab markup and Markdown-lite inserts it as is)."""
    items = [escape(str(i)) for i in items]
    if len(items) == 1:
        return Markup(f"<b>{items[0]}</b>")
    return Markup(f"<b>{', '.join(items[:-1])}</b> and <b>{items[-1]}</b>")
