"""Phase 1b step 8: Elias's AC parts / modes, and templates for the hard-coded derived numbers that
are a CURRENT value of a derived stat (projections and history stay as written).

Each rule is (file, old, new, count): `old` is replaced by `new` in the text values of that
content file, and must occur exactly `count` times (a whole cell when old starts with "="). Every
changed string is proven to render the same as before at Elias's numbers (main._swap), so the
level 4 documents don't change. No character text here beyond the short phrases being matched.
"""
from __future__ import annotations

from pathlib import Path

from dnd_doc_builder.content_yaml import header_of, load, read_text, write

from .text import ConvertError

# From Elias's data and build notes: chain mail (AC 16, heavy armour: Dex doesn't count) + a
# shield (+2) = 18; two-handed (shield off) 16; Shield of Faith +2 = 20.
ELIAS_AC = {"parts": {"armor": 16, "dex_cap": 0, "shield": 2, "other": 0},
            "modes": {"two_handed": 16, "shield_of_faith": 20}}

CD = "{{2 if cleric_level < 6 else 3 if cleric_level < 18 else 4}}"     # Channel Divinity uses
HIT = "{{sgn(pb + mod.str)}}"                                           # longsword / unarmed to-hit
STR = "{{sgn(mod.str)}}"
SK = "{{sgn(skill('%s'))}}"

RULES = [
    # ---------------------------------------------------------------- v2
    ("v2/01-attacks.yaml", "=+4", HIT, 3),                                  # longsword x2, unarmed strike
    ("v2/01-attacks.yaml", "1d8+2 slashing", f"1d8{STR} slashing", 1),
    ("v2/01-attacks.yaml", "1d10+2 slashing", f"1d10{STR} slashing", 1),
    ("v2/01-attacks.yaml", "=3 bludgeoning", "{{1 + mod.str}} bludgeoning", 1),
    ("v2/01-attacks.yaml", "saves vs DC 12 (Str or Dex)", "saves vs DC {{8 + pb + mod.str}} (Str or Dex)", 1),
    ("v2/01-attacks.yaml", "(AC drops to 16)", "(AC drops to {{ac_modes.two_handed}})", 1),
    ("v2/01-attacks.yaml", "add **+2 damage** once per turn", "add **{{sgn(pb)}} damage** once per turn", 1),
    ("v2/02-two-combat-modes.yaml", "=18", "{{ac}}", 1),
    ("v2/02-two-combat-modes.yaml", "=16", "{{ac_modes.two_handed}}", 1),
    ("v2/02-two-combat-modes.yaml", "Longsword one-handed, 1d8+2", f"Longsword one-handed, 1d8{STR}", 1),
    ("v2/02-two-combat-modes.yaml", "Longsword two-handed, 1d10+2", f"Longsword two-handed, 1d10{STR}", 1),
    ("v2/02-two-combat-modes.yaml", "takes you to AC 20.", "takes you to AC {{ac_modes.shield_of_faith}}.", 1),
    ("v2/05-limited-use-tracker.yaml", "boxes:ChannelDivinity", CD, 1),
    ("v2/05-limited-use-tracker.yaml", "=2", CD, 1),                        # Channel Divinity max
    ("v2/09-spellcasting.yaml", "takes you from AC 18 to 20.", "takes you from AC {{ac}} to {{ac_modes.shield_of_faith}}.", 1),
    ("v2/13-equipment.yaml", "(18 with your shield)", "({{ac}} with your shield)", 1),
    ("v2/13-equipment.yaml", "Needs Strength 13 (you have 15).", "Needs Strength 13 (you have {{score.str}}).", 1),
    ("v2/13-equipment.yaml", "**+2 AC** (AC 18).", "**+2 AC** (AC {{ac}}).", 1),
    ("v2/20-how-to-play-elias.yaml", "(AC 18)", "(AC {{ac}})", 1),
    ("v2/20-how-to-play-elias.yaml", "**Preserve Life** (20 HP split)", "**Preserve Life** ({{5 * cleric_level}} HP split)", 1),
    ("v2/20-how-to-play-elias.yaml", "=1st level (4)", "1st level ({{slots[1]}})", 1),
    ("v2/20-how-to-play-elias.yaml", "=2nd level (3)", "2nd level ({{slots[2]}})", 1),
    ("v2/20-how-to-play-elias.yaml", "=Channel Divinity (2)", f"Channel Divinity ({CD})", 1),
    ("v2/20-how-to-play-elias.yaml", "the Con save (+3,", "the Con save ({{sgn(save.con)}},", 1),
    # ---------------------------------------------------------------- guide
    ("guide/01-elias-at-a-glance.yaml", "=Str 15, Dex 11, Con 17, Int 9, **Wis 20**, Cha 9",
     "Str {{score.str}}, Dex {{score.dex}}, Con {{score.con}}, Int {{score.int}}, **Wis {{score.wis}}**, Cha {{score.cha}}", 1),
    ("guide/01-elias-at-a-glance.yaml", "=35 (4d8 Hit Dice)", "{{hp}} ({{hit_dice}} Hit Dice)", 1),
    ("guide/01-elias-at-a-glance.yaml", "=+8 per level from now on (5 + Con 3)",
     "+{{5 + mod.con}} per level from now on (5 + Con {{mod.con}})", 1),
    ("guide/01-elias-at-a-glance.yaml", "=18 (longsword and shield) / 16 (two-handed)",
     "{{ac}} (longsword and shield) / {{ac_modes.two_handed}} (two-handed)", 1),
    ("guide/01-elias-at-a-glance.yaml", "=Chain mail + shield; 20 with Shield of Faith",
     "Chain mail + shield; {{ac_modes.shield_of_faith}} with Shield of Faith", 1),
    ("guide/01-elias-at-a-glance.yaml", "=+0 / 30 ft", "{{sgn(initiative)}} / {{speed}} ft", 1),
    ("guide/01-elias-at-a-glance.yaml", "=+2", "{{sgn(pb)}}", 1),           # Proficiency bonus row
    ("guide/01-elias-at-a-glance.yaml", "=15 / +7", "{{dc}} / {{sgn(atk)}}", 1),
    ("guide/01-elias-at-a-glance.yaml", "=4 first-level, 3 second-level", "{{slots[1]}} first-level, {{slots[2]}} second-level", 1),
    ("guide/01-elias-at-a-glance.yaml", "=7, plus 4 domain spells", "{{prepared}}, plus 4 domain spells", 1),
    ("guide/01-elias-at-a-glance.yaml", "=2 uses", f"{CD} uses", 1),        # Channel Divinity
    ("guide/01-elias-at-a-glance.yaml", "Preserve Life (20 HP)", "Preserve Life ({{5 * cleric_level}} HP)", 1),
    ("guide/01-elias-at-a-glance.yaml", "=Wisdom +7, Charisma +1", "Wisdom {{sgn(save.wis)}}, Charisma {{sgn(save.cha)}}", 1),
    ("guide/01-elias-at-a-glance.yaml", "=Medicine +7, Insight +7, Religion +1, History +1",
     f"Medicine {SK % 'Medicine'}, Insight {SK % 'Insight'}, Religion {SK % 'Religion'}, History {SK % 'History'}", 1),
    ("guide/01-elias-at-a-glance.yaml", "Instinct +5", f"Instinct {SK % 'Instinct'}", 1),
    ("guide/01-elias-at-a-glance.yaml", "=Longsword, +4, 1d8 + 2 (1d10 + 2 two-handed)",
     f"Longsword, {HIT}, 1d8 + {{{{mod.str}}}} (1d10 + {{{{mod.str}}}} two-handed)", 1),
    ("guide/01-elias-at-a-glance.yaml", "=+5 (Wisdom modifier; not proficient)",
     f"{SK % 'Instinct'} (Wisdom modifier; not proficient)", 1),
    ("guide/03-the-life-domain-subclass.yaml", "20 HP now, 25 at level 5", "{{5 * cleric_level}} HP now, 25 at level 5", 1),
    ("guide/04-the-aasimar.yaml", "A free extra heal. 2d4 now,", "A free extra heal. {{pb}}d4 now,", 1),
    ("guide/04-the-aasimar.yaml", "+2 damage now,", "{{sgn(pb)}} damage now,", 1),
    ("guide/04-the-aasimar.yaml", "**DC 9** now", "**DC {{8 + pb + mod.cha}}** now", 1),
    ("guide/05-playing-in-combat.yaml", "pass a DC 15 Wisdom save", "pass a DC {{dc}} Wisdom save", 1),
    ("guide/06-playing-outside-combat.yaml", "Medicine +7", f"Medicine {SK % 'Medicine'}", 2),
    ("guide/06-playing-outside-combat.yaml", "Insight +7", f"Insight {SK % 'Insight'}", 3),
    ("guide/06-playing-outside-combat.yaml", "passive Insight 17", "passive Insight {{10 + skill('Insight')}}", 1),
    ("guide/06-playing-outside-combat.yaml", "Instinct +5", f"Instinct {SK % 'Instinct'}", 1),
    ("guide/06-playing-outside-combat.yaml", "=Perception +5, passive 15",
     f"Perception {SK % 'Perception'}, passive {{{{10 + skill('Perception')}}}}", 1),
    ("guide/06-playing-outside-combat.yaml", "(+1 each, proficient)", f"({SK % 'History'} each, proficient)", 1),
    ("guide/06-playing-outside-combat.yaml", "(d8 + 3 for you)", "(d8 + {{mod.con}} for you)", 1),
    ("guide/08-gear.yaml", "you're at AC 18 now (20 with Shield of Faith)",
     "you're at AC {{ac}} now ({{ac_modes.shield_of_faith}} with Shield of Faith)", 1),
    ("guide/08-gear.yaml", "=1d8 + 2 slashing (1d10 + 2 two-handed)", "1d8 + {{mod.str}} slashing (1d10 + {{mod.str}} two-handed)", 1),
    ("guide/08-gear.yaml", "used with your shield (AC 18)", "used with your shield (AC {{ac}})", 1),
    ("guide/09-stats-and-feats.yaml", "=20 (+5)", "{{score.wis}} ({{sgn(mod.wis)}})", 1),
    ("guide/09-stats-and-feats.yaml", "=17 (+3)", "{{score.con}} ({{sgn(mod.con)}})", 1),
    ("guide/10-build-paths.yaml", "your Wisdom modifier (+5) to cantrip damage", "your Wisdom modifier ({{sgn(mod.wis)}}) to cantrip damage", 1),
    ("guide/14-quick-glance-summary.yaml", "Wis 20, Con 17. AC 18 (longsword and shield), 35 HP, spell DC 15, +7 spell attack.",
     "Wis {{score.wis}}, Con {{score.con}}. AC {{ac}} (longsword and shield), {{hp}} HP, spell DC {{dc}}, {{sgn(atk)}} spell attack.", 1),
    ("guide/14-quick-glance-summary.yaml", "Instinct +5", f"Instinct {SK % 'Instinct'}", 1),
    ("guide/14-quick-glance-summary.yaml", "+8 HP per level", "+{{5 + mod.con}} HP per level", 1),
    ("guide/14-quick-glance-summary.yaml", "5 × level (20 now)", "5 × level ({{5 * cleric_level}} now)", 1),
    ("guide/14-quick-glance-summary.yaml", "Medicine and Insight +7.", f"Medicine and Insight {SK % 'Insight'}.", 1),
    ("guide/14-quick-glance-summary.yaml", "Each level: +8 HP,", "Each level: +{{5 + mod.con}} HP,", 1),
]


def add_ac(path: Path):
    """character.yaml: ac.parts and ac.modes after ac.value."""
    data = load(path).data
    ac = data["ac"]
    if ac["value"] != sum(v for k, v in ELIAS_AC["parts"].items() if k != "dex_cap"):
        raise ConvertError(f"{path}: ac.value {ac['value']} doesn't match the parts {ELIAS_AC['parts']}")
    data["ac"] = {"value": ac["value"], **ELIAS_AC, **{k: v for k, v in ac.items() if k != "value"}}
    write(path, data, header_of(read_text(path)))


def _walk(v, fn):
    if isinstance(v, str):
        return fn(v)
    if isinstance(v, list):
        return [_walk(x, fn) for x in v]
    if isinstance(v, dict):
        if "boxes" in v and "key" in v:
            v = {**v, "boxes": fn(("boxes", v["key"], v["boxes"]))}
        return {k: (_walk(x, fn) if k != "boxes" else x) for k, x in v.items()}
    return v


def apply(char_out: Path, checker, swap):
    """Apply RULES to the converted files. checker renders at Elias's numbers (with ac.modes);
    swap(checker, old, new) proves a change renders the same. Returns the change list."""
    done = []
    by_file: dict[str, list] = {}
    for f, old, new, n in RULES:
        by_file.setdefault(f, []).append([old, new, n, 0])
    for f, rules in by_file.items():
        path = char_out / f
        data = load(path).data

        def fn(s):
            if isinstance(s, tuple):                       # ("boxes", key, count)
                _, key, count = s
                for r in rules:
                    if r[0] == f"boxes:{key}":
                        r[3] += 1
                        if str(checker.ch.eval_template(r[1][2:-2], ns=checker.ns)) != str(count):
                            raise ConvertError(f"{f}: boxes {key}: {r[1]} isn't {count} at Elias's numbers")
                        return r[1]
                return count
            out = s
            for r in rules:
                old, new = r[0], r[1]
                if old.startswith("boxes:"):
                    continue
                if old.startswith("="):
                    if out == old[1:]:
                        out = new
                        r[3] += 1
                elif old in out:
                    r[3] += out.count(old)
                    out = out.replace(old, new)
            return out if out == s else swap(checker, s, out)

        data = _walk(data, fn)
        for old, new, n, got in rules:
            if got != n:
                raise ConvertError(f"{f}: {old!r} found {got} times, expected {n}")
            done.append(f"{f}: {old.lstrip('=')!r} -> {new!r}" + (f" (x{n})" if n > 1 else ""))
        write(path, data, header_of(read_text(path)))
    return done
