"""`dnd-doc-builder characters level-up <slug> --to N [--answers <file>] [--apply] [--yes]`.

Without --apply nothing is written: it prints the new features, the new choices (keys, what may be
picked, how many), a unified diff of character.yaml, and the sections the change makes stale
(generated ones by their hashes; hand-written ones that mention the old level, or hold a literal
equal to a derived number the level-up changes: literal_checks).
--apply needs every new choice answered, asks y/N (unless --yes), backs up character.yaml to
<character>/.backup/<timestamp>/ and writes the new one.

What changes in character.yaml:
  - classes[0].level (and xp when it is "Milestone (level N)"), build.subclass / classes[0].subclass
    when the answers pick one;
  - choices: the new keys (never an existing one: repeated choices get @<level> keys);
  - abilities: the answers' new increases, and the final scores;
  - hp_max for a rolled character (the answers' hp_rolls for each new level);
  - the display fields `characters new` derives (class line, saves, skills, expertise, speed, AC,
    feats, spellcasting, proficiencies): re-derived when they still equal what would be derived
    at the old level; a field edited by hand is kept and listed, and only spellcasting's level
    columns are updated in it (slots, prepared count, new always-prepared spells, the answers'
    new spells).

Answers file:
    build: {subclass: <rules_id>}          # when the class gains its subclass
    choices: {<key>: [picks]}              # the new keys `level-up` lists
    increases: [{from: <rules_id>@<level>, wis: 1, ...}]
    hp_rolls: {5: 6}                       # rolled HP only
For the spellcasting keys (.../spellcasting/cantrips, .../prepared) the picks are the spells to
add.
"""
from __future__ import annotations

import copy
import difflib
import re
import shutil
from datetime import datetime
from pathlib import Path

from ..content_yaml import dump, header_of, load
from .create import derive, ordered
from .models import ABILITIES, CharacterFile
from .resolve import resolve, rid

DERIVED = ("class_line", "save_proficiencies", "skill_proficiencies", "expertise", "speed", "ac", "feats",
           "spellcasting", "proficiencies")
LEVEL_RE = r"(?i)\blevel[ -]{old}\b|\b{old}(?:st|nd|rd|th)[ -]level\b"


class LevelUpError(ValueError):
    pass


def _final(ab):
    out = dict(ab.get("base") or {a: ab[a] for a in ABILITIES})
    if not ab.get("base"):
        return {a: ab[a] for a in ABILITIES}
    for inc in ab.get("increases") or []:
        for a in ABILITIES:
            out[a] += inc.get(a) or 0
    return out


def _picks_from_lists(d, rules):
    """The spell picks a character's spellcasting lists hold (class cantrips, prepared spells)."""
    sc = d.get("spellcasting") or {}
    k = d["build"]["class"]
    out = {f"{k}/spellcasting/cantrips": [], f"{k}/spellcasting/prepared": []}
    for x in sc.get("cantrips") or []:
        sp = rules.by_name("spell", x["name"])
        if not x.get("source") and sp is not None:
            out[f"{k}/spellcasting/cantrips"].append(rid(sp))
    for x in sc.get("spells") or []:
        sp = rules.by_name("spell", x["name"])
        if not (x.get("domain") or x.get("always") or x.get("source")) and sp is not None:
            out[f"{k}/spellcasting/prepared"].append(rid(sp))
    return out


def _insert_after(d, after, key, value):
    """d with key set to value, placed right after `after` (where `characters new` writes it)."""
    out = {}
    for k, v in d.items():
        if k != key:
            out[k] = v
        if k == after:
            out[key] = value
    if key not in out:
        out[key] = value
    return out


def _resolve(d, rules, level=None, check=False):
    return resolve(CharacterFile.model_validate(d), rules, level=level, check_fields=check)


def _fixed_hp(d):
    c = d["classes"][0]
    con = (d["abilities"]["con"] - 10) // 2
    return c["hit_die"] + con + (c["level"] - 1) * (c["hit_die"] // 2 + 1 + con) + \
        (d.get("hp_bonus_per_level") or 0) * c["level"]


def plan(d0: dict, rules, to: int, ans: dict | None = None):
    """(new data, report dict). Raises LevelUpError for a level that isn't higher."""
    ans = ans or {}
    old = d0["classes"][0]["level"]
    if to <= old:
        raise LevelUpError(f"--to {to}: the character is already level {old}")
    if to > 20:
        raise LevelUpError("--to: 20 at most")
    if not d0.get("build"):
        raise LevelUpError("character.yaml has no build: migrate it first (add build: rules_ids)")
    r0 = _resolve(d0, rules)
    d1 = copy.deepcopy(d0)
    d1["classes"][0]["level"] = to
    if isinstance(d1.get("xp"), str):
        d1["xp"] = re.sub(rf"\(level {old}\)", f"(level {to})", d1["xp"])
    sub = (ans.get("build") or {}).get("subclass")
    if sub:
        e = rules.get("subclass", sub.split(":")[-1])
        if e is None or rid(e) != sub:
            raise LevelUpError(f"answers: build.subclass {sub!r} isn't in the rules data")
        d1["build"] = _insert_after(d1["build"], "class", "subclass", sub)
        d1["classes"][0] = _insert_after(d1["classes"][0], "class", "subclass", e.name)
    if ans.get("increases"):
        d1["abilities"].setdefault("increases", [])
        d1["abilities"]["increases"] += list(ans["increases"])
        for a, v in _final(d1["abilities"]).items():
            d1["abilities"][a] = v
    picks = {k: list(v) for k, v in (ans.get("choices") or {}).items()}
    d1.setdefault("choices", {})
    for _ in range(8):                       # a picked feat brings its own choices
        r1 = _resolve(d1, rules)
        changed = False
        for ch in r1.choices:
            if ch.answered_by == "choices" and ch.key in picks and ch.key not in d1["choices"]:
                d1["choices"][ch.key] = {"pick": picks[ch.key], "level": ch.level}
                changed = True
        if not changed:
            break
    # spells: the answers' picks are added to the lists
    old_picks = _picks_from_lists(d0, rules)
    spell_keys = [k for k in picks if k.endswith(("/spellcasting/cantrips", "/spellcasting/prepared"))]
    new_picks = {k: old_picks.get(k, []) + [p for p in picks.get(k, []) if p not in old_picks.get(k, [])]
                 for k in old_picks}
    # display fields
    hand = []
    derived_old = derive(d0, r0, rules, old_picks) if d0.get("build") else {}
    derived_new = derive(d1, r1, rules, new_picks)

    def same(a, b):                          # order matters (skills are listed in print order)
        return dump(a) == dump(b)
    for f in DERIVED:
        if f not in derived_new and f not in d0:
            continue
        if same(d0.get(f), derived_old.get(f)):
            if derived_new.get(f) is not None:
                d1[f] = derived_new[f]
            else:
                d1.pop(f, None)
        elif not same(derived_old.get(f), derived_new.get(f)):
            hand.append(f)
    if d0.get("classes", [{}])[0].get("order") is None and derived_new["classes"][0].get("order") \
            and d0.get("class_line") == derived_old.get("class_line"):
        d1["classes"][0]["order"] = derived_new["classes"][0]["order"]
    if "spellcasting" in hand and d1.get("spellcasting") and r1.spellcasting:
        _update_spellcasting(d1, r0, r1, rules, picks)
    # HP
    hp = {"old": d0.get("hp_max") or _fixed_hp(d0), "new": None, "method": "rolled" if d0.get("hp_max") else "fixed average"}
    if d0.get("hp_max"):
        rolls = ans.get("hp_rolls") or {}
        con = (d1["abilities"]["con"] - 10) // 2
        missing = [lv for lv in range(old + 1, to + 1) if lv not in rolls]
        if not missing:
            d1["hp_max"] = d0["hp_max"] + sum(max(1, int(rolls[lv]) + con) for lv in range(old + 1, to + 1))
            hp["new"] = d1["hp_max"]
        hp["missing_rolls"] = missing
    else:
        hp["new"] = _fixed_hp(d1)
    # the canonical key order only for a file that already has it (3c: dict == ignores order, so this
    # compared contents and re-sorted every file, moving an imported file's keys)
    in_order = [k for k, v in d0.items() if v not in (None, [], {})] == list(ordered(d0))
    d1 = ordered(d1) if in_order else d1
    r1 = _resolve(d1, rules)
    # what's new
    old_feats = {(f.rid, f.level) for f in r0.features}
    new_features = [f for f in r1.features if (f.rid, f.level) not in old_feats]
    old_keys = {c.key for c in r0.choices}
    new_choices = []
    for ch in r1.choices:
        if ch.creation_only or ch.ruled:
            continue
        if ch.answered_by == "spellcasting":
            had = next((c.choose for c in r0.choices if c.key == ch.key), 0)
            given = len([p for p in picks.get(ch.key, [])])
            if ch.choose > had:
                new_choices.append((ch, ch.choose - had, given))
        elif ch.key not in old_keys or (ch.answered_by == "increases" and ch.answer is None):
            new_choices.append((ch, ch.choose, len(d1["choices"].get(ch.key, {}).get("pick", []))
                                if ch.answered_by == "choices" else (ch.choose if ch.answer else 0)))
    if r1.choice(f"{d1['build']['class']}/subclass") is not None and not d1["build"].get("subclass"):
        pass                                     # listed through the catalogue entry (answered_by build)
    unanswered = [(ch, n) for ch, n, given in new_choices if given < n]
    report = {"name": d0["name"], "old": old, "to": to, "r0": r0, "r1": r1, "new_features": new_features,
              "new_choices": new_choices, "unanswered": unanswered, "hand_fields": hand, "hp": hp,
              "spell_keys": spell_keys}
    return d1, report


def _update_spellcasting(d1, r0, r1, rules, picks):
    """spellcasting edited by hand: only the level columns change (slots, prepared count, the new
    always-prepared spells, the answers' new spells)."""
    sc = d1["spellcasting"]
    sc["slots"] = dict(r1.spellcasting["slots"])
    if r1.spellcasting["prepared"] is not None and sc.get("prepared_count") is not None:
        sc["prepared_count"] = r1.spellcasting["prepared"]
    k = d1["build"]["class"]
    have = {x["name"] for x in sc.get("spells") or []}
    adds = []
    for sid in r1.always_prepared:
        if sid not in r0.always_prepared:
            sp = rules.get("spell", sid)
            if sp is not None and sp.name not in have:
                adds.append({"name": sp.name, "level": sp.level, "domain": True})
    for p in picks.get(f"{k}/spellcasting/prepared", []):
        sp = rules.get("spell", p.split(":")[-1])
        if sp is not None and sp.name not in have:
            adds.append({"name": sp.name, "level": sp.level, **({"ritual": True} if sp.ritual else {})})
    spells = list(sc.get("spells") or [])
    for x in adds:                                  # after the last spell of its level or lower
        i = max([j + 1 for j, s in enumerate(spells) if s["level"] <= x["level"]] or [0])
        spells.insert(i, x)
    sc["spells"] = spells
    names = {x["name"] for x in sc.get("cantrips") or []}
    for p in picks.get(f"{k}/spellcasting/cantrips", []):
        sp = rules.get("spell", p.split(":")[-1])
        if sp is not None and sp.name not in names:
            sc.setdefault("cantrips", []).append({"name": sp.name, "new": True})


# ---------------------------------------------------------------- stale sections
def derived_values(d) -> dict:
    """{label: value} of the derived numbers hand-written text tends to copy: the proficiency
    bonus, the spell save DC and attack, 8 + PB + each ability's modifier (save DCs: grapple,
    a species trait), PB + each modifier (attack bonuses), HP and Hit Dice."""
    c = d["classes"][0]
    level = c["level"]
    pb = 2 + (level - 1) // 4
    mod = {a: (d["abilities"][a] - 10) // 2 for a in ABILITIES}
    out = {"proficiency bonus": ("pb", pb), "hp": ("hp", d.get("hp_max") or _fixed_hp(d)),
           "hit dice": ("hd", f"{level}d{c['hit_die']}")}
    sc = d.get("spellcasting") or {}
    if sc.get("ability"):
        out["spell save DC"] = ("dc", 8 + pb + mod[sc["ability"]])
        out["spell attack"] = ("atk", pb + mod[sc["ability"]])
    for a in ABILITIES:
        out[f"8 + PB + {a.capitalize()}"] = ("dc", 8 + pb + mod[a])
        out[f"PB + {a.capitalize()}"] = ("atk", pb + mod[a])
    return out


def literal_checks(d0, d1):
    """[(label, regex)]: each derived value the level-up changes, as hand-written text would hold
    it literally (templates are removed before the search: they follow by themselves)."""
    v0, v1 = derived_values(d0), derived_values(d1)
    out, seen = [], set()
    for label, (kind, old) in v0.items():
        new = v1[label][1]
        if old == new or (kind, old) in seen:
            continue
        labels = [lb for lb, (k, v) in v0.items() if k == kind and v == old and v1[lb][1] != v]
        seen.add((kind, old))
        text = "; ".join(f"{lb} {_show(kind, old)} -> {_show(kind, v1[lb][1])}" for lb in labels)
        if kind == "dc":
            rx = rf"\bDC {old}\b"
        elif kind == "atk":
            s = re.escape(sgn_str(old))
            rx = rf"(?i)(?:attack|to hit)[^.\n0-9+-]{{0,15}}{s}(?!\d)|{s}(?!\d)[^.\n]{{0,6}}(?:to hit|attack)"
        elif kind == "pb":
            continue                                   # the proficiency bonus check above
        elif kind == "hp":
            rx = rf"(?i)\b(?:HP|hit points):? {old}\b|\b{old} HP (?:max|maximum)\b"
        else:
            rx = rf"(?i)\b{old}\b[^.\n]{{0,12}}hit dice|hit dice[^.\n]{{0,12}}\b{old}\b"
        out.append((text, re.compile(rx)))
    return out


def sgn_str(n):
    return f"+{n}" if n >= 0 else str(n)


def _show(kind, v):
    return sgn_str(v) if kind in ("atk", "pb") else str(v)


def stale_sections(folder, d0, d1, report, rules):
    """[(file, why)] for the sections the change makes stale: generated ones from their hashes,
    hand-written ones that mention the old level or something whose number changes."""
    from .sections import section_paths, split, state_of
    folder = Path(folder)
    r0, r1 = report["r0"], report["r1"]
    old = report["old"]
    changed_names = set()
    for u in r1.uses:
        before = next((x["count"] for x in r0.uses if x["rid"] == u["rid"]), None)
        if before != u["count"]:
            changed_names.add(u["name"])
    checks = [(re.compile(rf"(?i)\b{re.escape(n)}\b"), f"mentions {n}") for n in sorted(changed_names)]
    if (r0.spellcasting or {}).get("slots") != (r1.spellcasting or {}).get("slots"):
        checks.append((re.compile(r"(?i)\bspell slots?\b"), "mentions spell slots"))
    n0 = (r0.spellcasting or {}).get("prepared")
    if n0 is not None and n0 != (r1.spellcasting or {}).get("prepared"):
        checks.append((re.compile(rf"(?i)\b{n0}\b[^.\n]{{0,25}}prepared|prepared[^.\n]{{0,25}}\b{n0}\b"),
                       f"mentions {n0} prepared spells"))
    pattern = re.compile(LEVEL_RE.format(old=old))
    pb0, pb1 = 2 + (old - 1) // 4, 2 + (report["to"] - 1) // 4
    out = []
    from .playbook import path_of as playbook_path, state_of as playbook_state
    pbp = playbook_path(folder)
    if pbp.exists():                                      # D16: the playbook goes stale like a section
        s0, s1 = playbook_state(pbp, d0, r0, rules).state, playbook_state(pbp, d1, r1, rules).state
        if s1 == "stale" and s0 != "stale":
            out.append((pbp.name, "generated (playbook): its inputs change; 3b rewrites it, then the sections"))
        elif s1 == "locked":
            out.append((pbp.name, "generated, then edited by hand (locked): update it by hand"))
    files = section_paths(folder) + ([folder / "official.yaml"] if (folder / "official.yaml").exists() else [])
    for p in files:
        rel = str(p.relative_to(folder)).replace("\\", "/")
        if p.name != "official.yaml":
            _, meta = split(load(p).data, rel)
            if meta is not None:
                s0, s1 = state_of(p, d0, r0, rules).state, state_of(p, d1, r1, rules).state
                if s1 == "stale" and s0 != "stale":
                    out.append((rel, f"generated ({meta.task}): its inputs change; 3b rewrites it"))
                elif s1 == "locked":
                    out.append((rel, f"generated, then edited by hand (locked): update it by hand"))
                continue
        text = re.sub(r"\{\{.*?\}\}", "", p.read_text(encoding="utf-8"))      # templates follow by themselves
        why = []
        if pattern.search(text):
            why.append(f"mentions level {old}")
        for rx, label in checks:
            if rx.search(text):
                why.append(label)
        if pb0 != pb1 and re.search(rf"proficiency bonus[^.\n]{{0,20}}\+{pb0}\b|\+{pb0} proficiency", text, re.I):
            why.append(f"mentions the old proficiency bonus +{pb0}")
        for label, rx in literal_checks(d0, d1):
            m = rx.search(text)
            if m:
                why.append(f"holds {m.group(0).strip()!r} ({label})")
        if why:
            out.append((rel, "hand-written: " + "; ".join(why) + " (a person, or 3b, updates it)"))
    return out


# ---------------------------------------------------------------- output
def report_lines(folder, d0, d1, report, rules) -> list[str]:
    r0, r1 = report["r0"], report["r1"]
    out = [f"Level-up: {report['name']}, level {report['old']} -> {report['to']}"]
    out.append("New features:")
    out += [f"  {f.level:>2}  {f.rid}  ({f.name})" for f in report["new_features"]] or ["  (none)"]
    ap = sorted(set(r1.always_prepared) - set(r0.always_prepared))
    if ap:
        owners = sorted({r1.always_prepared[x] for x in ap})
        out.append(f"New always-prepared spells: {', '.join(ap)} (from {', '.join(owners)})")
    if r1.spellcasting:
        s0, s1 = r0.spellcasting or {}, r1.spellcasting
        out.append(f"Spellcasting: slots {s0.get('slots')} -> {s1['slots']}; cantrips {s0.get('cantrips')} -> "
                   f"{s1['cantrips']}; prepared {s0.get('prepared')} -> {s1['prepared']}")
    cols = {k: (r0.columns.get(k), v) for k, v in r1.columns.items() if r0.columns.get(k) != v}
    if cols:
        out.append("Class columns: " + ", ".join(f"{k} {a} -> {b}" for k, (a, b) in cols.items()))
    pb0, pb1 = 2 + (report["old"] - 1) // 4, 2 + (report["to"] - 1) // 4
    hp = report["hp"]
    out.append(f"Proficiency bonus +{pb0} -> +{pb1}; HP {hp['old']} -> {hp['new'] if hp['new'] is not None else '?'} "
               f"({hp['method']}{'; rolls needed for levels ' + ', '.join(map(str, hp.get('missing_rolls'))) if hp.get('missing_rolls') else ''})")
    out.append(f"New choices ({len(report['new_choices'])}):")
    for ch, n, given in report["new_choices"]:
        more = " more" if ch.answered_by == "spellcasting" else ""
        state = "answered" if given >= n else "OPEN"
        allowed = f" from {', '.join(ch.allowed[:8])}{' …' if len(ch.allowed) > 8 else ''}" if ch.allowed else ""
        out.append(f"  {state:<8} {ch.key}: pick {n}{more} ({ch.label}){allowed}")
    if report["hand_fields"]:
        out.append("Edited by hand, so not re-derived (check them): " + ", ".join(report["hand_fields"]))
    out.append("character.yaml:")
    text = (Path(folder) / "character.yaml").read_text(encoding="utf-8")
    new_text = dump(d1, header_of(text))
    diff = list(difflib.unified_diff(dump(d0, header_of(text)).splitlines(), new_text.splitlines(),
                                     "character.yaml (now)", f"character.yaml (level {report['to']})", lineterm="", n=2))
    out += ["  " + x for x in diff] or ["  (no change)"]
    stale = stale_sections(folder, d0, d1, report, rules)
    out.append(f"Sections this makes stale ({len(stale)}):")
    out += [f"  {f}: {why}" for f, why in stale] or ["  (none)"]
    return out


# ---------------------------------------------------------------- the command
def cmd_level_up(a):
    from .cli import find_character, load_for
    folder = find_character(a.character, a.characters)
    _, rules = load_for(a, folder)
    path = folder / "character.yaml"
    text = path.read_text(encoding="utf-8")
    d0 = load(path).data
    ans = load(Path(a.answers)).data if a.answers else {}
    try:
        d1, report = plan(d0, rules, a.to_level, ans)
    except LevelUpError as e:
        print(f"error: {e}")
        return 1
    print("\n".join(report_lines(folder, d0, d1, report, rules)))
    if not a.apply:
        print("Dry run: nothing written. Answer the open choices in an answers file, then add --apply.")
        return 0
    if report["unanswered"] or report["hp"].get("missing_rolls"):
        print(f"error: {len(report['unanswered'])} new choice(s) unanswered"
              + (", HP rolls missing" if report["hp"].get("missing_rolls") else "") + "; nothing written")
        return 1
    after = _resolve(d1, rules, check=True)
    before = {str(c) for c in _resolve(d0, rules, check=True).conflicts}
    added = [str(c) for c in after.conflicts if str(c) not in before]
    if added:
        print("error: the level-up would add conflicts; nothing written:\n  " + "\n  ".join(added))
        return 1
    if not a.yes:
        reply = input(f"Write level {a.to_level} to {path}? [y/N] ")
        if reply.strip().lower() not in ("y", "yes"):
            print("Nothing written.")
            return 1
    backup = folder / ".backup" / datetime.now().strftime("%Y%m%d-%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup / "character.yaml")
    path.write_bytes(dump(d1, header_of(text)).encode("utf-8"))
    print(f"wrote {path} (the old one: {backup / 'character.yaml'})")
    return 0
