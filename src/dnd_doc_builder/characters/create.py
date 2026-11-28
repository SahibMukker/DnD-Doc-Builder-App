"""`dnd-doc-builder characters new <slug> --answers <file>`: a character folder from rules.

The answers file (YAML) holds what a player decides; everything else is derived:

    name: Wren Example            # and any of: short_name, player, campaign, alignment, xp, faction,
    player: Pat                   #   details, story, money (added to the starting gold), vars
    rules: '2024'
    level: 5
    build: {class: <rules_id>, subclass: <rules_id>, species: <rules_id>, background: <rules_id>, boons: []}
    abilities: {method: standard_array, base: {str: 13, ...}, increases: [{from: <rules_id>[@level], wis: 2}]}
    hp: average                   # or {method: rolled, rolls: {2: 6, 3: 4, ...}} (levels 2 and up)
    choices:                      # every key `characters choices` lists for the build: a list of picks
      srd-5.2.1:class:cleric/skills: [insight, history]
      srd-5.2.1:class:cleric/starting-equipment: [A]
      srd-5.2.1:class:cleric/spellcasting/cantrips: [srd-5.2.1:spell:guidance, ...]
      srd-5.2.1:class:cleric/spellcasting/prepared: [srd-5.2.1:spell:bless, ...]
    rulings: [...]

Anything unanswered (the starting equipment included: it's required here, optional elsewhere) is
listed and nothing is written (exit 1). The new folder holds character.yaml (validated and
resolved with no open choices and no conflicts) and the layout files that extend the base
layouts (characters/layouts.py).
"""
from __future__ import annotations

from pathlib import Path

from ..common import ABIL_NAMES, SKILLS
from ..content_yaml import dump, load
from ..rules.models import ITEM_KINDS, ItemChoice, ItemCount
from .models import ABILITIES, CharacterFile
from .resolve import SKILL_IDS, resolve, rid

ARMOUR_ORDER = ["light", "medium", "heavy", "shield"]
ARMOUR_TEXT = {"light": "light", "medium": "medium", "heavy": "heavy", "shield": "shields"}
PASSTHROUGH = ("short_name", "player", "campaign", "alignment", "xp", "faction")
SPELL_KEYS = ("/spellcasting/cantrips", "/spellcasting/prepared")


class AnswersError(ValueError):
    pass


def _final(abilities: dict) -> dict:
    base = abilities.get("base") or {}
    out = dict(base)
    for inc in abilities.get("increases") or []:
        for a in ABILITIES:
            out[a] = out.get(a, 0) + (inc.get(a) or 0)
    return out


def skeleton(ans: dict, rules) -> dict:
    """character.yaml before the derived display fields: identity, classes, build, abilities,
    choices (the non-spell answers, with the level the catalogue gives them), rulings."""
    b = ans.get("build") or {}
    k = _get(rules, b.get("class"), "class")
    if k is None:
        raise AnswersError(f"build.class {b.get('class')!r} isn't in the rules data")
    sub = _get(rules, b.get("subclass"), "subclass") if b.get("subclass") else None
    sp = _get(rules, b.get("species"), "species")
    bg = _get(rules, b.get("background"), "background")
    for what, e in (("species", sp), ("background", bg)):
        if e is None:
            raise AnswersError(f"build.{what} {b.get(what)!r} isn't in the rules data")
    level = int(ans.get("level", 1))
    cls = {"class": k.name, **({"subclass": sub.name} if sub else {}), "level": level, "hit_die": k.hit_die}
    ab = dict(ans.get("abilities") or {})
    final = _final(ab)
    d = {"name": ans["name"]}
    for f in PASSTHROUGH:
        if ans.get(f) is not None:
            d[f] = ans[f]
    d["rules"] = str(ans.get("rules", "2024"))
    d["classes"] = [cls]
    d["species"] = sp.name
    d["background"] = bg.name
    d["build"] = {k_: v for k_, v in b.items() if v}
    d["abilities"] = {**{a: final.get(a, 10) for a in ABILITIES}, **ab}
    d["choices"] = {}
    d["rulings"] = list(ans.get("rulings") or [])
    return d


def _get(rules, rules_id, kind):
    if not rules_id:
        return None
    parts = str(rules_id).split(":")
    if len(parts) != 3 or parts[1] != kind:
        return None
    e = rules.get(kind, parts[2])
    return e if e is not None and e.source == parts[0] else None


def plan(ans: dict, rules):
    """(character data, resolution, [open choice keys]) for an answers file. The choices map is
    filled in catalogue order; choices answered by the catalogue's own sources (increases, the
    spellcasting lists) aren't copied into it."""
    d = skeleton(ans, rules)
    # an answer is a list of picks, or {pick: [...], open: N} for a partial one (the rest stays open)
    raw = ans.get("choices") or {}
    picks = {k: list(v["pick"] if isinstance(v, dict) else v) for k, v in raw.items()}
    opens = {k: v["open"] for k, v in raw.items() if isinstance(v, dict) and v.get("open")}
    # the catalogue grows as picks are made (a picked feat brings its own choices), so resolve
    # until it stops changing
    for _ in range(8):
        c = CharacterFile.model_validate({**d, "ac": {"value": 10}})
        r = resolve(c, rules, check_fields=False)
        changed = False
        for ch in r.choices:
            if ch.answered_by == "choices" and ch.key in picks and ch.key not in d["choices"]:
                d["choices"][ch.key] = {"pick": picks[ch.key], "level": ch.level,
                                        **({"open": opens[ch.key]} if ch.key in opens else {})}
                changed = True
        if not changed:
            break
    known = {ch.key for ch in r.choices}
    unknown = sorted(k for k in picks if k not in known)
    missing = []
    for ch in r.choices:
        if ch.answered_by == "choices" and ch.key not in d["choices"] and not ch.ruled:
            missing.append(ch)
        elif ch.answered_by == "increases" and ch.answer is None and not ch.ruled:
            missing.append(ch)
        elif ch.answered_by == "spellcasting" and len(picks.get(ch.key, [])) < ch.choose:
            missing.append(ch)
    return d, r, missing, unknown, picks


def derive(d: dict, r, rules, picks: dict, hp=None) -> dict:
    """Fill the display fields the documents print from the resolution (the same function makes
    a created character and a levelled-up one, so the two agree)."""
    out = dict(d)
    k = _get(rules, d["build"]["class"], "class")
    sub = _get(rules, d["build"].get("subclass"), "subclass")
    final = {a: d["abilities"][a] for a in ABILITIES}
    order = _order_name(k, d["choices"])
    if order:
        out["classes"] = [{**d["classes"][0], "order": order}]
    sub_txt = ", ".join(x for x in (sub.name if sub else None, f"{order} order" if order else None) if x)
    out["class_line"] = f"{k.name}" + (f" ({sub_txt})" if sub_txt else "")
    out["save_proficiencies"] = [a for a in ABILITIES if a in r.saves]
    out["skill_proficiencies"] = {n: r.skills[i].split(":")[0] for n, _ in SKILLS
                                  for i in [next(x for x, y in SKILL_IDS.items() if y == n)] if i in r.skills}
    out["expertise"] = [SKILL_IDS[x] for x in SKILL_IDS if x in r.expertise]
    out["speed"] = r.speed.get("walk", 30)
    equipment, gp = _equipment(d, rules, r)
    out["ac"] = _ac(equipment, rules, final, r)
    if getattr(r, "hp_per_level", 0):                   # 3c: Dwarven Toughness, Draconic Resilience
        out["hp_bonus_per_level"] = r.hp_per_level
    else:
        out.pop("hp_bonus_per_level", None)
    if hp and hp.get("method") == "rolled":
        out["hp_max"] = _rolled_hp(k.hit_die, final["con"], d["classes"][0]["level"], hp.get("rolls") or {})
    feats = []
    for frid, lv in sorted(r.feats, key=lambda x: x[1]):
        f = _get(rules, frid, "feat")
        if f is not None:
            feats.append({"name": f.name, "type": f.category, "level": lv})
    if feats:
        out["feats"] = feats
    if r.spellcasting:
        out["spellcasting"] = _spellcasting(d, r, rules, k, sub, picks)
    out["proficiencies"] = _proficiencies(r, rules)
    money = {"cp": 0, "sp": 0, "ep": 0, "gp": gp, "pp": 0}
    for key, v in (d.get("money") or {}).items():
        money[key] = money.get(key, 0) + v
    out["money"] = money
    out["equipment"] = equipment
    return out


def _order_name(k, choices):
    for row in k.table[:1]:
        for fid in row.features:
            f = next((x for x in k.features if x.id == fid), None)
            for fc in (f.choices if f else []):
                if fc.options:
                    a = choices.get(f"{rid(k, f.id)}/{fc.id}")
                    if a:
                        return next((o.name for o in fc.options if o.id == a["pick"][0]), None)
    return None


def _item(rules, id_):
    for kind in ITEM_KINDS:
        e = rules.get(kind, id_)
        if e is not None:
            return e
    return None


def _equipment(d, rules, r):
    """The items and gold of the picked starting-equipment options (class, then background)."""
    items, gp = [], 0
    for ch in r.choices:
        if not ch.creation_only or ch.key.split("/")[-1] not in ("starting-equipment", "equipment"):
            continue                       # an option's item choices are read with their option
        a = d["choices"].get(ch.key)
        if not a:
            continue
        owner = _get(rules, ch.owner, ch.owner.split(":")[1])
        opts = owner.starting_equipment if owner.kind == "class" else owner.equipment
        opt = next((o for o in opts if o.id == a["pick"][0]), None)
        if opt is None:
            continue
        gp += opt.gp
        n = 0
        for ref in opt.items:
            if isinstance(ref, str):
                e = _item(rules, ref)
                items.append({"id": rid(e) if e else ref})
            elif isinstance(ref, ItemCount):
                e = _item(rules, ref.id)
                items.append({"id": rid(e) if e else ref.id, **({"count": ref.count} if ref.count else {}),
                              **({"note": ref.note} if ref.note else {})})
            elif isinstance(ref, ItemChoice):
                # its own choice key (resolve: item_choices), answered like any other
                n += 1
                picked = (d["choices"].get(f"{ch.key}/{opt.id.lower()}-{n}") or {}).get("pick") or []
                for p in picked:
                    items.append({"id": p, **({"count": ref.count} if ref.count else {}),
                                  **({"note": ref.note} if ref.note else {})})
    for it in items:
        e = _item(rules, it["id"].split(":")[-1])
        if e is not None and e.kind == "armour":
            it["equipped"] = True
    return items, gp


def _ac(equipment, rules, final, r=None):
    """The AC the gear (and, without armour, a feature's base AC: r.unarmoured_ac) gives."""
    dex = (final["dex"] - 10) // 2
    armour = shield = None
    for it in equipment:
        e = _item(rules, it["id"].split(":")[-1])
        if e is not None and e.kind == "armour":
            if e.category == "shield":
                shield = shield or e
            else:
                armour = armour or e
    best = None
    if armour is None and r is not None:
        for owner, abilities, shield_ok in getattr(r, "unarmoured_ac", []):
            extra = sum((final[a] - 10) // 2 for a in abilities if a != "dex")
            sh = shield.ac_bonus if shield and shield_ok else 0
            cand = (10 + dex + extra + sh, extra, sh, owner)
            if best is None or cand[0] > best[0]:
                best = cand
    if armour is None and best is not None and best[0] > 10 + dex + (shield.ac_bonus if shield else 0):
        parts = {"armor": 10, "shield": best[2], "other": best[1]}
        value = 10 + dex + best[1]                      # the shield is added below
    elif armour is None:
        parts = {"armor": 10, "shield": shield.ac_bonus if shield else 0, "other": 0}
        value = 10 + dex
    else:
        parts = {"armor": armour.base_ac, **({"dex_cap": armour.dex_cap} if armour.dex_cap is not None else {}),
                 "shield": shield.ac_bonus if shield else 0, "other": 0}
        value = armour.base_ac + (dex if armour.dex_cap is None else min(dex, armour.dex_cap) if armour.dex_cap else 0)
    value += parts["shield"]
    ac = {"value": value, "parts": parts}
    eq = {}
    if armour is not None:
        eq["armour"] = armour.id
    if shield is not None:
        eq["shield"] = shield.id
    if eq:
        ac["equipped"] = eq
    if shield is not None:
        ac["modes"] = {"no_shield": value - parts["shield"]}
    return ac


def _rolled_hp(die, con, level, rolls):
    mod = (con - 10) // 2
    hp = die + mod
    for lv in range(2, level + 1):
        if lv not in rolls:
            raise AnswersError(f"hp: rolled, but no roll for level {lv}")
        hp += max(1, int(rolls[lv]) + mod)
    return hp


def _spellcasting(d, r, rules, k, sub, picks):
    s = r.spellcasting
    out = {"class": k.name, "subclass_label": f"{k.name}" + (f" ({sub.name})" if sub else ""),
           "ability": s["ability"]}
    if k.spellcasting.focus:
        out["focus"] = k.spellcasting.focus
    if s["prepared"] is not None:
        out["prepared_count"] = s["prepared"]
    out["slots"] = dict(s["slots"])
    owner_names = {}
    for f in r.features:
        owner_names.setdefault(f.rid.split("/")[0], f.rid)
    cantrips = []
    for x in picks.get(f"{rid(k)}/spellcasting/cantrips", []):
        e = _get(rules, x, "spell")
        cantrips.append({"name": e.name if e else x})
    for sid, owner in r.cantrips.items():
        e = rules.get("spell", sid)
        src = _get(rules, owner.split("/")[0], owner.split(":")[1]) if owner.count(":") >= 2 else None
        if e is not None and all(c["name"] != e.name for c in cantrips):
            cantrips.append({"name": e.name, "source": src.name if src else owner})
    out["cantrips"] = cantrips
    spells = []
    from .resolve import always_flag
    for sid, owner in r.always_prepared.items():
        e = rules.get("spell", sid)
        if e is not None:
            spells.append({"name": e.name, "level": e.level, always_flag(owner, sub): True})
    for x in picks.get(f"{rid(k)}/spellcasting/prepared", []):
        e = _get(rules, x, "spell")
        if e is not None:
            spells.append({"name": e.name, "level": e.level, **({"ritual": True} if e.ritual else {})})
    spells.sort(key=lambda x: x["level"])
    out["spells"] = spells
    return out


def _proficiencies(r, rules):
    def names(kind, ids, lower=False):
        out = []
        for i in sorted(ids):
            e = rules.get(kind, i)
            n = e.name if e is not None else i
            out.append(n.lower() if lower else n)
        return out
    weapons = [w for w in ("simple", "martial") if w in r.weapons] + names("weapon", r.weapons - {"simple", "martial"}, True)
    langs = (["Common"] if "common" in r.languages else []) + names("language", r.languages - {"common"})
    out = {"armour": ", ".join(ARMOUR_TEXT[a] for a in ARMOUR_ORDER if a in r.armour) or None,
           "weapons": ", ".join(weapons) or None,
           "tools": ", ".join(names("tool", r.tools, True)) or None,
           "languages": ", ".join(langs) or None,
           "senses": "; ".join(f"{k.replace('_', ' ').capitalize()} {v} ft" for k, v in r.senses.items()) or None}
    return {k: v for k, v in out.items() if v is not None}


KEY_ORDER = ("name", "short_name", "player", "campaign", "rules", "classes", "species", "background", "alignment",
             "xp", "faction", "class_line", "build", "abilities", "choices", "rulings", "save_proficiencies",
             "skill_proficiencies", "expertise", "speed", "ac", "hp_max", "feats", "spellcasting", "proficiencies",
             "money", "details", "equipment", "companions", "story", "vars")


def ordered(d: dict) -> dict:
    out = {k: d[k] for k in KEY_ORDER if k in d and d[k] not in (None, [], {})}
    out.update({k: v for k, v in d.items() if k not in out and v not in (None, [], {})})
    if "choices" in d:
        out["choices"] = d["choices"]
    return {k: out[k] for k in [x for x in KEY_ORDER if x in out] + [x for x in out if x not in KEY_ORDER]}


def create(ans: dict, rules):
    """(character data or None, [problems]). Problems: the open choices, unknown keys."""
    d, r, missing, unknown, picks = plan(ans, rules)
    problems = [f"open choice {ch.key}: pick {ch.choose} ({ch.label})"
                + (f" from {', '.join(ch.allowed[:8])}{' …' if len(ch.allowed) > 8 else ''}" if ch.allowed else "")
                for ch in missing]
    problems += [f"answers: {k} isn't a choice this build has" for k in unknown]
    if problems:
        return None, problems
    for a in ("details", "story", "vars", "companions", "money"):
        if ans.get(a):
            d[a] = ans[a]
    out = ordered(derive(d, r, rules, picks, hp=ans.get("hp") if isinstance(ans.get("hp"), dict) else None))
    c = CharacterFile.model_validate(out)
    final = resolve(c, rules)
    problems = [f"conflict {x}" for x in final.conflicts] + [f"open choice {x.key}" for x in final.open]
    return (out if not problems else None), problems


def cmd_new(a):
    from ..rules.loader import load_rules
    from .cli import campaign_folder
    ans = load(Path(a.answers)).data or {}
    camp = campaign_folder(a.campaign or ans.get("campaign"), a.campaigns) if (a.campaign or a.campaigns) else None
    rules = load_rules(private=a.private, campaign=camp)
    try:
        data, problems = create(ans, rules)
    except AnswersError as e:
        print(f"error: {e}")
        return 1
    if data is None:
        print("\n".join(problems))
        print(f"{len(problems)} problem(s); nothing written")
        return 1
    folder = Path(a.out) / a.slug
    if folder.exists() and any(folder.iterdir()):
        print(f"error: {folder} exists and isn't empty; nothing written")
        return 1
    from .layouts import write_base_layout_files
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "character.yaml").write_bytes(dump(data, HEADER).encode("utf-8"))
    write_base_layout_files(folder, data)
    print(f"wrote {folder}")
    return 0


HEADER = ("# Created by `dnd-doc-builder characters new` from an answers file. character.yaml records the\n"
          "# choices and inputs; every number is derived. Edit it by hand, or level up with\n"
          "# `dnd-doc-builder characters level-up`.")
