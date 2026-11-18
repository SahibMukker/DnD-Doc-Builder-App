"""Shared helpers: paths, fonts, data loading, derived character numbers, text templates.

Every renderer imports this. Nothing in here is specific to one character.
"""
import glob
import math
import os
import re

import yaml
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(SKILL_DIR, "assets")
LIBRARY = os.path.join(SKILL_DIR, "library")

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
    p = os.path.join(ASSETS, "fonts", name)
    if os.path.exists(p):
        return p
    hits = glob.glob(f"/usr/share/fonts/**/{name}", recursive=True)
    if not hits:
        raise FileNotFoundError(f"Font {name} not found in assets/fonts or /usr/share/fonts")
    return hits[0]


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
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def sgn(n):
    """+2 / +0 / -1 formatting."""
    n = int(n)
    return f"+{n}" if n >= 0 else str(n)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


class _Attr(dict):
    """dict with attribute access, used inside {{ }} templates: mod.wis, score.str."""
    __getattr__ = dict.get


class Character:
    """Loads a character folder and works out every derived number.

    The character folder holds character.yaml (and optionally official.yaml,
    v2.py, guide.py). If character.yaml names a campaign, campaigns/<name>/campaign.yaml
    is loaded too (from the character folder's ../../campaigns or the skill's campaigns/).
    """

    def __init__(self, folder):
        self.folder = os.path.abspath(folder)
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
    def _load_campaign(self):
        name = self.d.get("campaign")
        if not name:
            return {}
        for base in (os.path.join(self.folder, "..", "..", "campaigns"), os.path.join(SKILL_DIR, "campaigns")):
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
    def initiative(self):
        return self.mod.dex + int(self.d.get("initiative_bonus", 0))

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
                  sgn=sgn, half=lambda x: x // 2, floor=math.floor, ceil=math.ceil, max=max, min=min,
                  cls_level=self.cls_level, hp=self.hp_max)
        for c in self.classes:
            ns[slug(c["class"]).replace("-", "_") + "_level"] = c["level"]
        sc = self.spellcasting or {}
        ns["cast_name"] = ABIL_NAMES.get(sc.get("ability"), "spellcasting ability")
        ns["prepared"] = sc.get("prepared_count")
        dom = [s["name"] for s in sc.get("spells", []) if s.get("domain")]
        ns["domain_spells_b"] = and_list_bold(dom) if dom else ""
        ns["species"] = self.d.get("species", "")
        cl = self.cls_level("Cleric")
        ns["divine_spark_dice"] = f"{1 if cl < 7 else 2 if cl < 13 else 3 if cl < 18 else 4}d8"
        ns["skill"] = self.skill_bonus
        ns["skill_line"] = self.skill_line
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

    # ---- library (skill library, then campaign library, then the character's own; later wins)
    def library_folders(self):
        out = [LIBRARY]
        name = self.d.get("campaign")
        if name:
            for base in (os.path.join(self.folder, "..", "..", "campaigns"), os.path.join(SKILL_DIR, "campaigns")):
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
                    sp[s["name"]] = s
        return sp

    def features(self):
        ft, heads = {}, {}
        for base in self.library_folders():
            for p in sorted(glob.glob(os.path.join(base, "features", "*.yaml"))):
                doc = load_yaml(p)
                for f in doc.get("features", []):
                    f = dict(f)
                    f.setdefault("source", doc.get("source"))
                    ft[f["name"]] = f
        return ft

    def t(self, text):
        """Fill {{ expression }} placeholders, e.g. 'DC {{8 + pb + mod.cha}}' -> 'DC 9'."""
        if not isinstance(text, str) or "{{" not in text:
            return text
        ns = self.ns()

        def rep(m):
            v = eval(m.group(1), {"__builtins__": {}}, ns)
            return str(v)
        return re.sub(r"\{\{(.+?)\}\}", rep, text)

    def tt(self, obj):
        """Apply t() through nested lists / dicts."""
        if isinstance(obj, str):
            return self.t(obj)
        if isinstance(obj, list):
            return [self.tt(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.tt(v) for k, v in obj.items()}
        return obj


def and_list_bold(items):
    """['A','B','C','D'] -> '<b>A, B, C</b> and <b>D</b>'"""
    if len(items) == 1:
        return f"<b>{items[0]}</b>"
    return f"<b>{', '.join(items[:-1])}</b> and <b>{items[-1]}</b>"


# ---------------------------------------------------------------- library lookups
_spells = None
_features = None


def spells_lib():
    """All spell cards: library/spells.yaml merged with any extra spell files in library/spells_*.yaml."""
    global _spells
    if _spells is None:
        _spells = {}
        for p in sorted(glob.glob(os.path.join(LIBRARY, "spells*.yaml"))):
            for s in load_yaml(p).get("spells", []):
                _spells[s["name"]] = s
    return _spells


def features_lib():
    """Feature cards from library/features/*.yaml, keyed by 'Source: Name' and by name."""
    global _features
    if _features is None:
        _features = {}
        for p in sorted(glob.glob(os.path.join(LIBRARY, "features", "*.yaml"))):
            doc = load_yaml(p)
            for f in doc.get("features", []):
                f = dict(f)
                f.setdefault("group", doc.get("source"))
                _features[f["name"]] = f
    return _features


def extra_library(folder):
    """A character or campaign folder may carry its own spells/features (new, not yet in the skill)."""
    out_sp, out_ft = {}, {}
    for p in glob.glob(os.path.join(folder, "library", "spells*.yaml")):
        for s in load_yaml(p).get("spells", []):
            out_sp[s["name"]] = s
    for p in glob.glob(os.path.join(folder, "library", "features", "*.yaml")):
        doc = load_yaml(p)
        for f in doc.get("features", []):
            f = dict(f)
            f.setdefault("group", doc.get("source"))
            out_ft[f["name"]] = f
    return out_sp, out_ft
