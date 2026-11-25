"""The template catalogue: every {{ }} name the evaluator offers, with a one-line meaning (the
pack's static layer), and their values for one character (the character layer).

Families (`mod.str`, `ac_modes.<mode>`, `col.<column>`, `slots[n]`) are listed once with their
members' values. Base-layout names exist only for characters whose documents extend the base
layouts. The official sheet's text-box names (attacks_text, ...) are left out: generated text
doesn't use them.
"""
from __future__ import annotations

from ..common import SKILLS, sgn

ABILS = ("str", "dex", "con", "int", "wis", "cha")

# (name or family, meaning, base layouts only)
CATALOGUE = [
    ("pb", "proficiency bonus (a number: write {{sgn(pb)}} for +3)", False),
    ("level", "character level", False),
    ("<class>_level", "level in the class, e.g. ranger_level, cleric_level", False),
    ("mod.<ability>", "ability modifier: mod.str mod.dex mod.con mod.int mod.wis mod.cha (a number; {{sgn(mod.wis)}} prints +5)", False),
    ("score.<ability>", "ability score: score.str ... score.cha", False),
    ("save.<ability>", "saving throw bonus: save.str ... save.cha (a number)", False),
    ("dc", "spell save DC (casters)", False),
    ("atk", "spell attack bonus (a number; {{sgn(atk)}} prints +8); only for spells, never for a weapon", False),
    ("cast_mod", "spellcasting ability modifier", False),
    ("cast_name", "spellcasting ability's name, e.g. Wisdom", False),
    ("prepared", "number of prepared spells", False),
    ("slots[n]", "spell slots of level n, e.g. slots[1], slots[3]", False),
    ("hp", "hit point maximum", False),
    ("ac", "armour class", False),
    ("ac_modes.<mode>", "the character's other ACs, by mode name (e.g. ac_modes.two_handed)", False),
    ("hit_dice", "Hit Point Dice, e.g. 5d8", False),
    ("initiative", "initiative bonus (a number)", False),
    ("speed", "walking speed in feet", False),
    ("name", "the character's full name", False),
    ("short", "the character's short name", False),
    ("player", "the player's name", False),
    ("species", "species name as character.yaml prints it", False),
    ("order", "the level 1 order pick, lower case (e.g. protector)", False),
    ("domain_spells_b", "the always-prepared (domain) spells as a bold list, already markup", False),
    ("divine_spark_dice", "Clerics: Divine Spark's dice at this level, e.g. 1d8", False),
    ("class_name", "class name", True),
    ("subclass_name", "subclass name", True),
    ("class_title", "subclass and class, e.g. Life Domain Cleric", True),
    ("species_name", "species name from the rules", True),
    ("background_name", "background name", True),
    ("rules_edition", "'2024' or '2014'", True),
    ("hit_die", "the class's hit die size (a number: 8 for d8)", True),
    ("col.<column>", "a class table column at the character's level, e.g. col.favored_enemy", True),
    ("story.<field>", "the player's own story text: traits ideals bonds flaws appearance allies treasure", True),
]
HELPERS = [
    ("sgn(n)", "n with its sign: sgn(3) prints +3, sgn(-1) prints -1"),
    ("half(n)", "n halved, rounded down"),
    ("max(a, b) / min(a, b)", "the larger / smaller"),
    ("floor(x) / ceil(x)", "round down / up"),
    ("num(x)", "a number printed without a trailing .0"),
    ("skill('Name')", "a skill's bonus, e.g. {{sgn(skill('Perception'))}}"),
    ("skill_line('Name')", "a sentence saying how a skill bonus is made up"),
    ("const(N)", "a rule constant: prints N; only for a number the rules text in this pack states, e.g. DC {{const(10)}} for the concentration save"),
]
EXPRESSIONS = ("+ - * /, comparisons and `a if test else b`; nothing else. Example: "
               "{{2 if ranger_level < 6 else 3}}. A template can't hold another template.")
WEAPONS = ("A weapon's attack bonus and damage are its own expressions from the attacks table, as the character "
           "layer lists them under \"Weapon attack templates\" (base layouts only), e.g. {{sgn(pb + max(mod.str, "
           "mod.dex))}} for a Finesse weapon; never atk, which is the spell attack.")


def catalogue_text() -> str:
    lines = ["Template names ({{ }}; the character's values are in the character layer):"]
    lines += [f"- {n}: {m}" + (" (base layouts only)" if base else "") for n, m, base in CATALOGUE]
    lines.append("Helpers:")
    lines += [f"- {n}: {m}" for n, m in HELPERS]
    lines.append(f"Operators: {EXPRESSIONS}")
    lines.append(f"Weapon attacks: {WEAPONS}")
    return "\n".join(lines)


def values(ch) -> dict:
    """{name: value} for one character, in catalogue order (deterministic). `ch` is a
    common.Character; base-layout names appear only when it has them (ch.extra_ns)."""
    ns = ch.ns()
    out = {}
    for name, _, base in CATALOGUE:
        if name == "<class>_level":
            for k in sorted(x for x in ns if x.endswith("_level") and x != "level"):
                out[k] = ns[k]
        elif name.endswith(".<ability>"):
            fam = name.split(".")[0]
            out[fam] = {a: ns[fam][a] for a in ABILS}
        elif name == "ac_modes.<mode>":
            out["ac_modes"] = dict(sorted((ch.ac_modes or {}).items()))
        elif name == "slots[n]":
            out["slots"] = {str(k): v for k, v in sorted(ns["slots"].items())}
        elif name == "col.<column>":
            if "col" in ns:
                out["col"] = dict(sorted(ns["col"].items()))
        elif name == "story.<field>":
            continue                                    # the text is in character.yaml already
        elif name in ns:
            out[name] = ns[name]
    out["skill('Name')"] = {s: sgn(ch.skill_bonus(s)) for s, _ in SKILLS}
    return _plain(out)


def _plain(v):
    """Plain str / int / dict values (the evaluator's markup strings are str subclasses)."""
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, str):
        return str(v)
    return v
