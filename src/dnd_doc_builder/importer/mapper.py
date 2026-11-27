"""map_import: the form values and area replies of one character -> (answers, review rows, candidate,
resolution). See build.py for the rules it follows (no guesses; open choices stay open)."""
from __future__ import annotations

import datetime as dt
import re

from ..characters.models import ABILITIES
from ..rules.loader import norm_name
from . import build as B
from . import forms as F

FOCUS_HAND = ("Can the hand holding a spellcasting focus make the Somatic components of a spell that has no "
              "Material component? The SRD doesn't say; the DM rules for the campaign.")


def _int(s, default=None):
    m = re.search(r"-?\d+", str(getattr(s, "value", s) or "").replace(",", ""))   # "1,000"
    return int(m.group(0)) if m else default


def _v(s) -> str:
    return unwrap(str(getattr(s, "value", s) or "").strip())


def unwrap(text: str) -> str:
    """A sheet's box text, its hard line wraps undone: a single line break is a space, a blank line stays
    a paragraph break (the canonical writer keeps multi-line text out of table rows)."""
    paras = re.split(r"\n\s*\n", str(text).replace("\r", ""))
    return "\n\n".join(" ".join(x.strip() for x in p.splitlines() if x.strip()) for p in paras if p.strip())


def _rid(e) -> str:
    return f"{e.source}:{e.kind}:{e.id}"


def form_from_area1(a1) -> dict:
    """A sheet without form fields: area 1's values in the form reader's keys (each keeps its own source and
    quote, so the quote check runs on it)."""
    from .schema import Sourced
    out = {}
    for k, f in (("name", "name"), ("player", "player"), ("species", "species"), ("background", "background"),
                 ("alignment", "alignment"), ("xp", "xp"), ("faction", "faction"), ("hp_max", "hp_max"), ("ac", "ac"),
                 ("speed", "speed")):
        out[k] = getattr(a1, f)
    for a in ABILITIES:
        out[f"score.{a}"] = getattr(a1, f"{a}_score")
    for d in ("age", "height", "weight", "eyes", "hair", "skin"):
        if _v(getattr(a1, d)):
            out[f"details.{d}"] = getattr(a1, d)
    c = a1.class_name
    text = f"{_v(c)} {_v(a1.level)}" + (f" ({_v(a1.subclass)})" if _v(a1.subclass) else "")
    out["class_level"] = Sourced(where=c.where, value=text, quote=c.quote, confidence=c.confidence)
    return out


def map_import(slug, plan, form, replies, rules, corrections=None):
    from ..characters.create import plan as cat
    rows: list[B.Row] = []
    today = dt.date.today().isoformat()
    secret_terms = [t.lower() for t in plan.get("secret_terms") or []]
    secrets: list[dict] = []

    def row(area, path, value, s=None, flags=(), resolver="", note=""):
        r = B.Row(area, path, str(value), B.src_of(s) if s is not None else "",
                  "form field" if isinstance(s, F.Value) else "", resolver, list(flags), note)
        if s is not None and not isinstance(s, F.Value):
            r._sourced = s
        rows.append(r)
        return r

    def is_secret(*texts) -> str | None:
        t = " ".join(str(x) for x in texts).lower()
        if re.search(r"\bsecret\b", t):
            return "marked secret in the documents"
        hit = next((x for x in secret_terms if x in t), None)
        return f"a secret term of the plan ({hit})" if hit else None

    a2, a3, a4, a5 = (replies.get(i) for i in (2, 3, 4, 5))
    if not form and replies.get(1) is not None:         # a sheet without form fields: area 1 stands in
        form = form_from_area1(replies[1])
        if replies[1].increases and a2 is None:
            from .schema import Area2
            a2 = Area2.model_construct(skills=[], saves=[], expertise=[], languages=[], tools=[], weapon_masteries=[],
                                       fighting_style=None, feature_options=[], feats=[], spells=[], notes="",
                                       increases=list(replies[1].increases))
    fv = form.get
    # ---- identity
    name = _v(fv("name"))
    cls, level, sub = F.class_level(_v(fv("class_level")))
    ans = {"name": name, "short_name": name.split()[0] if name else "", "player": _v(fv("player")),
           "campaign": plan.get("campaign"), "rules": str(plan.get("rules", "2024")), "level": level or 1}
    for k in ("name", "player", "class_level", "species", "background", "alignment", "xp", "faction"):
        if fv(k) is not None and _v(fv(k)):
            r = row("identity", k, _v(fv(k)), fv(k))
            if k == "faction" and is_secret(_v(fv(k))):
                secrets.append({"path": "faction", "note": is_secret(_v(fv(k)))})
                r.flags.append("secret")
    for k in ("alignment", "xp", "faction"):
        if fv(k) is not None and _v(fv(k)):
            ans[k] = _v(fv(k))
    # ---- build
    build = {}
    for key, kind, text in (("class", "class", cls), ("subclass", "subclass", sub), ("species", "species", _v(fv("species"))),
                            ("background", "background", _v(fv("background")))):
        if not text:
            continue
        rid_ = B.resolve_name(rules, (kind,), text)
        src = fv("class_level") if key in ("class", "subclass") else fv(key)
        r = row("build", f"build.{key}", rid_ or text, src, [] if rid_ else ["unresolved id"],
                resolver=(rules.edition(rules.get(kind, rid_.split(":")[2])) or "") if rid_ else "")
        if rid_:
            build[key] = rid_
    # campaign boons the documents name
    every_text = " ".join(str(getattr(v, "value", "")) for v in form.values() if isinstance(v, F.Value)).lower()
    boons = []
    for x in rules.entries.values():
        e = x.entry
        if x.layer.name == "campaign" and e.kind == "boon" and norm_name(e.name) in norm_name(every_text):
            boons.append(_rid(e))
            row("build", "build.boons", _rid(e), None, resolver="campaign layer", note=f"the sheet names {e.name}")
    build["boons"] = boons
    ans["build"] = build
    # ---- abilities: the sheet's final scores; the base from the stated increases
    final = {a: _int(fv(f"score.{a}")) for a in ABILITIES}
    for a in ABILITIES:
        row("abilities", f"abilities.{a}", final[a], fv(f"score.{a}"))
    increases = []
    for inc in (a2.increases if a2 else []):
        ab = _v(inc.ability).lower()[:3]
        amt = _int(inc.amount)
        by = _v(inc.granted_by)
        if ab not in ABILITIES or not amt:
            row("abilities", "abilities.increases", f"{by}: {_v(inc.ability)} {_v(inc.amount)}", inc,
                ["unresolved id"], note="not an ability and a number")
            continue
        lv = _int(re.search(r"level\s*(\d+)", by, re.I).group(1)) if re.search(r"level\s*(\d+)", by, re.I) else None
        if re.search(r"ability score improvement|\bASI\b", by, re.I):
            src = "srd-5.2.1:feat:ability-score-improvement" + (f"@{lv or ans['level']}")
        else:
            src = B.resolve_name(rules, ("feat", "species", "background"), by)
        if src is None:
            row("abilities", "abilities.increases", f"{by}: {ab} +{amt}", inc, ["unresolved id"])
            continue
        merged = next((x for x in increases if x["from"] == src), None)
        if merged:
            merged[ab] = merged.get(ab, 0) + amt
        else:
            increases.append({"from": src, ab: amt})
        row("abilities", "abilities.increases", f"{src}: {ab} +{amt}", inc)
    base = {a: final[a] - sum(x.get(a, 0) for x in increases) for a in ABILITIES} if None not in final.values() else None
    ans["abilities"] = {"method": "manual", "base": base, "increases": increases}
    row("abilities", "abilities.base", ", ".join(f"{a} {base[a]}" for a in ABILITIES) if base else "-", None,
        note="the sheet's scores less the stated increases; how they were made is a ruling (below)")
    ans["hp"] = "average"
    # ---- details, money
    det = {k.split(".")[1]: _v(fv(k)) for k in F.OFFICIAL_SCALARS if k.startswith("details.") and fv(k) and _v(fv(k))}
    if det:
        ans["details"] = det
        for k in det:
            row("identity", f"details.{k}", det[k], fv(f"details.{k}"))
    # ---- the catalogue: fixed grants first, then the stated picks
    d0, r0, *_ = cat({**ans, "choices": {}}, rules)
    fixed_skills = set(r0.skills)
    pools, origin = {k: [] for k in ("skills", "expertise", "languages", "tools", "weapons", "feats", "cantrips",
                                     "prepared")}, {}

    def put(kind, rid_, s):
        if rid_ and rid_ not in pools[kind]:
            pools[kind].append(rid_)
            origin[(kind, rid_)] = s
    for k, v in form.items():
        if k.startswith("skill_prof.") and v.value == "yes":
            sid = B.skill_id(k.split(".", 1)[1])
            if sid and sid not in fixed_skills:
                put("skills", sid, v)
    if a2 and not any(k.startswith("skill_prof.") for k in form):     # no form: the skills a reply read
        for s in a2.skills:
            sid = B.skill_id(_v(s))
            if sid and sid not in fixed_skills:
                put("skills", sid, s)
    if a2:
        for s in a2.expertise:
            put("expertise", B.skill_id(_v(s)), s)
        for s in a2.languages:
            lid = B.language_id(rules, _v(s))
            if lid and lid.split(":")[-1] not in r0.languages:
                put("languages", lid, s)
            elif not lid:
                row("choices", "languages", _v(s), s, ["unresolved id"])
        for s in a2.tools:
            tid = B.resolve_name(rules, ("tool",), _v(s))
            put("tools", tid, s) if tid else row("choices", "tools", _v(s), s, ["unresolved id"])
        for s in a2.weapon_masteries:
            wid = B.resolve_name(rules, ("weapon",), re.sub(r"\s*\(.*\)$", "", _v(s)))
            put("weapons", wid, s) if wid else row("choices", "weapon mastery", _v(s), s, ["unresolved id"])
        for ft in a2.feats:
            fid = B.resolve_name(rules, ("feat",), _v(ft.name))
            put("feats", fid, ft) if fid else row("choices", "feats", _v(ft.name), ft, ["unresolved id"])
        if a2.fighting_style is not None and B.present(a2.fighting_style):
            fid = B.resolve_name(rules, ("feat",), _v(a2.fighting_style))
            put("feats", fid, a2.fighting_style) if fid else row("choices", "fighting style", _v(a2.fighting_style),
                                                                 a2.fighting_style, ["unresolved id"])
    for inc in increases:                       # a stated ASI increase: the ASI feat was the level's pick
        if inc["from"].startswith("srd-5.2.1:feat:ability-score-improvement"):
            put("feats", "srd-5.2.1:feat:ability-score-improvement", None)
    # the spells: the sheet's lines (no model), less what the build grants or keeps always prepared
    marks = {}
    if a2:
        for sp in a2.spells:
            marks[norm_name(F.spell_name(_v(sp.name))[0])] = _v(sp.marked).lower()
    if "spells.all" in form:                            # the D&D Beyond layout: one list, the level from the rules
        for v, prepared in form["spells.all"]:
            e = rules.by_name("spell", F.spell_name(v.value)[0])
            if e is None:
                continue                                # a row that isn't a spell (Innate Sorcery, a Metamagic option)
            form.setdefault(f"spells.{e.level}", []).append((v, prepared))
    for lvl in range(0, 10):
        for v, prepared in form.get(f"spells.{lvl}", []):
            nm, note = F.spell_name(v.value)
            e = rules.by_name("spell", nm)
            if e is None:
                row("spells", f"spells (level {lvl})", v.value, v, ["unresolved id"])
                continue
            if lvl == 0 and e.id in r0.cantrips:
                row("spells", "cantrips", nm, v, resolver=f"granted by {r0.cantrips[e.id]}")
                continue
            if lvl > 0 and (e.id in r0.always_prepared or "always" in note.lower() or marks.get(norm_name(nm)) == "always"):
                if e.id not in r0.always_prepared:
                    row("spells", "spells (always prepared)", nm, v, ["conflict"],
                        note="the sheet marks it always prepared, but nothing in the build does")
                    continue
                row("spells", "spells (always prepared)", nm, v,
                    resolver=f"always prepared ({r0.always_prepared.get(e.id, 'the documents say always')})")
                continue
            r = row("spells", "cantrips" if lvl == 0 else "prepared", nm, v)
            if marks.get(norm_name(nm)) == "suggested" or "suggested" in note.lower():
                r.flags.append("proposed pick")
                r.note = "the old set suggested it for this level; the player confirms (F12)"
            put("cantrips" if lvl == 0 else "prepared", _rid(e), v)
    option_picks, stated = set(), {}
    if a2:
        for fo in a2.feature_options:
            option_picks.add(norm_name(_v(fo.pick)))
            for one in re.split(r"\s*,\s*|\s+and\s+", _v(fo.pick)):     # "Nature, Perception, Stealth"
                stated.setdefault(norm_name(re.sub(r"\s*\(.*\)$", "", _v(fo.feature))), []).append(
                    norm_name(re.sub(r"\s*\(.*\)$", "", one)))
                option_picks.add(norm_name(re.sub(r"\s*\(.*\)$", "", one)))
            row("choices", f"option: {_v(fo.feature)}", _v(fo.pick), fo)
    if a5:
        for t in a5.traits:
            m = re.search(r"essence[^:]*:?\s*(\w+)|\((\w+)\)", _v(t.text), re.I) if "essence" in _v(t.name).lower() else None
            if m:
                option_picks.add(norm_name(m.group(1) or m.group(2)))
    log = []
    left = B.answer_choices(ans, rules, pools, option_picks, log, stated)
    for ch, picks in log:
        srcs = [origin.get((k, p)) for k in pools for p in picks if (k, p) in origin] or [None]
        row("choices", ch.key, ", ".join(picks), srcs[0], resolver=ch.label)
    for ch in left:
        row("choices", ch.key, "-", None, ["open choice"], resolver=f"pick {ch.choose} ({ch.label})"
            + (f" from {', '.join(ch.allowed[:10])}{' …' if len(ch.allowed) > 10 else ''}" if ch.allowed else ""))
    for kind, rest in pools.items():
        for p in rest:
            row("choices", f"unplaced {kind}", p, origin.get((kind, p)), ["conflict"],
                note="stated by the documents, but no choice of this build takes it")
    # ---- equipment (area 3)
    equipment = []
    if a3 is None and form.get("equipment.rows"):        # the D&D Beyond layout's rows: read without a model
        from .schema import Area3, Item, Sourced
        empty = Sourced(where="", value="", quote="", confidence="low")
        a3 = Area3.model_construct(
            items=[Item(where=f"{n.file} p{n.page} / {n.field}", quote=n.value, confidence="high", name=n.value,
                        count=q.value, equipped="no", note="") for n, q in form["equipment.rows"]],
            focus=empty, cp=form.get("money.cp") or empty, sp=form.get("money.sp") or empty,
            ep=form.get("money.ep") or empty, gp=form.get("money.gp") or empty, pp=form.get("money.pp") or empty, notes="")
    if a3:
        for it in a3.items:
            nm = _v(it.name)
            if not nm:
                continue
            rid_ = B.resolve_name(rules, B.ITEM_KINDS, nm)
            item = {"id": rid_ or re.sub(r"[^a-z0-9]+", "-", nm.lower()).strip("-")}
            n = _int(it.count)
            if n and n > 1:
                item["count"] = n
            if rid_ and norm_name(rules.get(rid_.split(":")[1], rid_.split(":")[2]).name) != norm_name(nm):
                item["name"] = nm
            elif not rid_:
                item["name"] = nm
            if _v(it.note):
                item["note"] = _v(it.note)
            if _v(it.equipped).lower() in ("yes", "true", "worn", "held"):
                item["equipped"] = True
            flags = [] if rid_ else ["unresolved id"]
            if re.search(r"\bconfirm\b|\?", nm + " " + _v(it.note), re.I):
                flags.append("open choice")
            why = is_secret(nm, _v(it.note))
            if why:
                secrets.append({"path": f"equipment[{len(equipment)}]", "note": why})
                flags.append("secret")
            equipment.append(item)
            row("equipment", f"equipment[{len(equipment) - 1}]", item["id"] + (f" ×{n}" if n and n > 1 else ""),
                it, flags, note=item.get("note", ""))
        money = {k: _int(getattr(a3, k), 0) for k in ("cp", "sp", "ep", "gp", "pp")}
        if any(money.values()):
            ans["money"] = {k: v for k, v in money.items() if v}
        if B.present(a3.focus):
            row("equipment", "spellcasting focus", _v(a3.focus), a3.focus,
                ["open choice"] if re.search(r"\bor\b|confirm", _v(a3.focus), re.I) else [])
    ans["equipment"] = equipment
    # ---- story (the form's boxes; the backstory's stages from area 4): a proposal (D19)
    story = {}
    for k in ("traits", "ideals", "bonds", "flaws", "appearance", "allies", "treasure"):
        v = fv(f"story.{k}")
        if (v is None or not _v(v)) and a4 is not None and B.present(getattr(a4, k)):
            v = getattr(a4, k)                          # no form box: what area 4 read from the pages
        if v is not None and _v(v):
            from .gate import scrub_text
            from .run import withheld_names
            # the withheld lines go first, line by line, then the wraps are undone (unwrapping first would make
            # the whole box one line, and one mention would take all of it)
            raw = str(getattr(v, "value", v) or "")
            text, removed = scrub_text(raw, withheld_names(plan.get("campaign"), slug, bool(plan.get("fixture"))))
            text = unwrap(text)
            story[k] = text
            flags = ["text-only"] if removed else []
            why = is_secret(text)
            if why:
                secrets.append({"path": f"story.{k}", "note": why})
                flags.append("secret")
            row("story", f"story.{k}", text[:120] + ("…" if len(text) > 120 else ""), v, flags,
                note=f"{removed} line(s) naming a party member without consent left out" if removed else "")
    if a4 and a4.backstory:
        story["backstory"] = [[_v(s.stage), _v(s.text).replace("\n\n", " ")] for s in a4.backstory if _v(s.text)]
        for s in a4.backstory:
            row("story", "story.backstory", f"{_v(s.stage)}: {_v(s.text)[:100]}", s)
    elif fv("story.backstory") is not None and _v(fv("story.backstory")):
        story["backstory"] = [["Backstory", _v(fv("story.backstory")).replace("\n\n", " ")]]
    story["status"] = "proposed"
    ans["story"] = story
    # ---- play_intent (area 4): a proposal the player confirms (D19)
    if a4 and B.present(a4.play_intent_text):
        names = {}
        d1, r1, *_ = cat(ans, rules)
        for f in r1.features:
            names[norm_name(f.name)] = f.rid
        spell_ids = [x for ch_ in ans.get("choices", {}).values() for x in (ch_ or []) if ":spell:" in str(x)]
        spell_ids += [f"x:spell:{x}" for x in list(r1.always_prepared) + list(r1.cantrips)]
        for x in spell_ids:
            e = rules.get("spell", x.split(":")[2])
            if e is not None:
                names[norm_name(e.name)] = _rid(e)
        for fid, _lv in r1.feats:
            e = rules.get("feat", fid.split(":")[2])
            if e is not None:
                names[norm_name(e.name)] = fid
        for b in build.get("boons") or []:              # a boon's parts: its bold run-in names
            e = rules.get("boon", b.split(":")[2])
            for part in re.findall(r"\*\*([^*]+?):?\*\*", " ".join(str(x) for x in (e.text if e else []))):
                names[norm_name(part.strip(" :"))] = f"{b} ({part.strip(' :')})"

        def lookup(text):
            t = norm_name(re.sub(r"\s*\(.*\)$", "", text))
            if t in names:
                return names[t]
            hits = sorted((n for n in names if re.search(rf"(?<![a-z']){re.escape(n)}(?![a-z'])", t)), key=len)
            return names[hits[-1]] if hits else None
        must = []
        for s in a4.must_use:
            rid_ = lookup(_v(s))
            if rid_ and rid_ not in must:
                must.append(rid_)
                row("intent", "play_intent.must_use", rid_, s)
            else:
                row("intent", "play_intent.must_use", _v(s), s, ["unresolved id"], note="not one of the character's "
                                                                                          "features, spells or feats")
        avoid = [_v(s) for s in a4.avoid if _v(s)]
        ans["play_intent"] = {"text": _v(a4.play_intent_text), "must_use": must, "avoid": avoid, "status": "proposed"}
        why = is_secret(_v(a4.play_intent_text))
        if why:
            secrets.append({"path": "play_intent.text", "note": why})
        row("intent", "play_intent.text", _v(a4.play_intent_text), a4.play_intent_text,
            ["proposed pick"] + (["secret"] if why else []), note="a proposal: the player confirms it (D19)")
        for i, s in enumerate([x for x in a4.avoid if _v(x)]):
            why = is_secret(_v(s))
            if why:
                secrets.append({"path": f"play_intent.avoid[{i}]", "note": why})
            row("intent", f"play_intent.avoid[{i}]", _v(s), s, ["secret"] if why else [])
    # ---- the companion (area 5): the DM's rows; RAW rows wait on the book check (D21, D24)
    rulings = []
    comp_src = next((f"{_rid(rules.get('subclass', build['subclass'].split(':')[2]))}/{f.id}"
                     for f in (rules.get("subclass", build["subclass"].split(":")[2]).features
                               if build.get("subclass") else []) if "companion" in f.id), None)
    if a5 and B.present(a5.name):
        def bv(s):
            return _v(s), s

        def flags_of(s):
            return ["pending ruling"] if getattr(s, "basis", "") == "RAW" else []

        def basis(s):
            return {"DM": "DM's stat block", "RAW": "RAW: waits on the book check"}.get(getattr(s, "basis", ""), "unmarked")
        comp = {"name": _v(a5.name), "source": comp_src or "the documents"}
        if _v(a5.kind):
            comp["kind"] = _v(a5.kind)
        comp["ac"] = _int(a5.ac, _v(a5.ac))
        comp["hp"] = _int(a5.hp, _v(a5.hp))
        comp["speeds"] = {_v(s.mode).lower(): _int(s.feet) for s in a5.speeds if _int(s.feet)}
        abl = {a: _int(getattr(a5, f"{a}_score")) for a in ABILITIES}
        if None not in abl.values():
            comp["abilities"] = abl
        comp["attacks"] = [{"name": _v(x.name), **({"to_hit": _v(x.to_hit)} if _v(x.to_hit) else {}),
                            **({"damage": _v(x.damage)} if _v(x.damage) else {}),
                            **({"notes": _v(x.notes)} if _v(x.notes) else {})} for x in a5.attacks if _v(x.name)]
        comp["traits"] = [{"name": _v(x.name), "text": _v(x.text)} for x in a5.traits if _v(x.name) and _v(x.text)]
        if "abilities" in comp:
            ans["companions"] = [comp]
        for label, s in (("name", a5.name), ("kind", a5.kind), ("ac", a5.ac), ("hp", a5.hp)):
            row("companion", f"companions[0].{label}", _v(s), s, flags_of(s), resolver=basis(s))
        for s in a5.speeds:
            row("companion", f"companions[0].speeds.{_v(s.mode).lower()}", _v(s.feet), s, flags_of(s),
                resolver=basis(s))
        for a in ABILITIES:
            s = getattr(a5, f"{a}_score")
            row("companion", f"companions[0].abilities.{a}", _v(s), s, flags_of(s), resolver=basis(s))
        for x in a5.attacks:
            row("companion", f"companions[0].attacks: {_v(x.name)}", f"{_v(x.to_hit)} {_v(x.damage)} {_v(x.notes)}".strip(),
                x, flags_of(x), resolver=basis(x))
        for x in a5.traits:
            row("companion", f"companions[0].traits: {_v(x.name)}", _v(x.text)[:120], x, flags_of(x),
                resolver=basis(x))
        if "abilities" not in comp:
            row("companion", "companions[0]", "not built", None, ["conflict"], note="the six ability scores are needed")
        for q in a5.open_questions:
            if _v(q):
                rulings.append({"about": comp_src or "companion", "by": "dm", "text": _v(q), "status": "pending",
                                "date": today})
                row("rulings", "rulings (companion)", _v(q), q, ["pending ruling"], resolver="by: dm, pending")
    # ---- rulings: what the rules data can't decide (D21)
    for msg in r0.rulings_needed:
        m = re.search(r"\(([a-z0-9.-]+:[a-z]+:[a-z0-9-]+)\)", msg)
        about = m.group(1) if m else "abilities"
        text = (f"How the ability scores were set: the sheet shows {', '.join(f'{a} {final[a]}' for a in ABILITIES)}. "
                f"{msg.split(';')[0].replace('ability scores: ', '').capitalize()}.")
        rulings.append({"about": about, "by": "dm", "text": text, "status": "pending", "date": today})
        row("rulings", f"rulings ({about})", text, None, ["pending ruling", "mixed edition"], resolver="by: dm, pending")
    if r0.spellcasting:
        rulings.append({"about": "core/focus-hand", "by": plan.get("campaign") or "dm", "text": FOCUS_HAND,
                        "status": "pending", "date": today})
        row("rulings", "rulings (core/focus-hand)", FOCUS_HAND, None, ["pending ruling"],
            resolver=f"by: {plan.get('campaign') or 'dm'} (a campaign ruling), pending")
    ans["rulings"] = rulings
    if secrets:
        ans["secret"] = secrets
    # ---- the owner's corrections, then the candidate
    from .review import apply_corrections
    applied = apply_corrections(ans, corrections or {})
    cand, res = B.draft(ans, rules)
    for x in res.conflicts:
        row("resolver", f"conflict [{x.code}]", x.message, None, ["conflict"])
    for ch in res.open:
        if not any(r_.path == ch.key for r_ in rows):
            row("resolver", ch.key, "-", None, ["open choice"], resolver=f"pick {ch.choose} ({ch.label})")
    for x in res.edition_notes:
        row("resolver", "edition note", x, None, ["mixed edition"])
    return ans, rows, cand, res, applied
