"""The import's outputs in `.cache/import/<slug>/`: candidate.yaml, provenance.yaml, gate.yaml and review.md,
and the owner's corrections.yaml.

corrections.yaml (the owner writes it; applied to the answers before the candidate is made, each listed
in the review sheet):

    signed_off: {by: sahib, date: 2026-11-28}        # absent until the owner signs off
    corrections:
    - {at: choices, key: 'srd-5.2.1:class:ranger/deft-explorer/languages', value: [srd-5.2.1:language:elvish, ...],
       by: sahib, date: 2026-11-28, note: ...}
    - {at: choices, key: core/languages, value: {pick: [srd-5.2.1:language:draconic], open: 1}, by: sahib, date: ...}
                                                                    # a partial answer: the rest stays open
    - {at: abilities.base, key: str, value: 11, by: sahib, date: ...}
    - {at: equipment, index: 3, value: {id: srd-5.2.1:gear:component-pouch}, by: sahib, date: ...}
    - {accept: 'equipment[3]', by: sahib, date: ..., note: 'as it is'}   # a flagged row accepted as it is
    - {unsecret: play_intent.text, by: sahib, date: ...}            # a field the import flagged secret isn't
    - {note: 'fixture:background:ferryhand/grant-tools', text: asking the player, by: sahib, date: ...}   # a note only

`--accept` refuses until the file is signed off and every unresolved id, unverified quote, low
confidence and conflict row has a correction or an accept: open choices and pending rulings may stay
(D21 draft items).
"""
from __future__ import annotations

import copy
from pathlib import Path

from ..content_yaml import dump, load

BLOCKING = ("unresolved id", "unverified quote", "low confidence", "conflict")


def load_corrections(folder) -> dict:
    p = Path(folder) / "corrections.yaml"
    return (load(p).data or {}) if p.exists() else {}


def target_of(c: dict) -> str:
    """The review-row path a correction is about (for the Correction column)."""
    if "accept" in c:
        return c["accept"]
    if "unsecret" in c:
        return c["unsecret"]
    if "note" in c and "text" in c and "at" not in c:
        return c["note"]
    at = c.get("at", "")
    if at == "choices" and "key" in c:                 # the choices' review rows are named by their key
        return c["key"]
    if "index" in c:
        return f"{at}[{c['index']}]"
    return f"{at}.{c['key']}" if "key" in c else at


def apply_corrections(ans: dict, corr: dict) -> list[tuple[str, str]]:
    """Apply the corrections to the answers: [(the row path it's about, the line the review sheet lists)]."""
    out = []
    for c in corr.get("corrections") or []:
        who = f"{c.get('by', '?')}, {c.get('date', '?')}"
        if "accept" in c:
            out.append((target_of(c), f"accepted as it is ({who})" + (f": {c['note']}" if c.get("note") else "")))
            continue
        if "unsecret" in c:
            before = len(ans.get("secret") or [])
            ans["secret"] = [x for x in ans.get("secret") or [] if x.get("path") != c["unsecret"]]
            out.append((target_of(c), f"not secret ({who}); {before - len(ans['secret'])} secret item(s) removed"))
            continue
        if "note" in c and "text" in c and "at" not in c:
            out.append((target_of(c), f"note: {c['text']} ({who})"))
            continue
        at = c.get("at", "")
        node = ans
        parts = [p for p in at.split(".") if p]
        for i_, part in enumerate(parts):              # a list made where an index is given (notes[99] on none yet)
            empty = [] if "index" in c and i_ == len(parts) - 1 else {}
            node = node.setdefault(part, empty) if isinstance(node, dict) else node
        if "index" in c and isinstance(node, list):
            i = int(c["index"])
            if c.get("value") is None and i < len(node):
                node.pop(i)
            elif i < len(node):
                node[i] = copy.deepcopy(c["value"])
            else:
                node.append(copy.deepcopy(c["value"]))
        elif isinstance(node, dict) and "key" in c:
            if c.get("value") is None:
                node.pop(c["key"], None)
            else:
                node[c["key"]] = copy.deepcopy(c["value"])
        out.append((target_of(c), f"set to {c.get('value')!r} ({who})" + (f": {c['note']}" if c.get("note") else "")))
    return out


# ---------------------------------------------------------------- the numbers the sheet printed, against ours
def _num(s):
    import re
    m = re.search(r"[+-]?\d+", str(s or ""))
    return int(m.group(0)) if m else None


def cross_check(cand: dict, form: dict, rules, plan) -> list:
    """Review rows comparing every derived number the sheet printed with what the candidate derives."""
    import tempfile
    from ..characters.layouts import context_for, write_base_layout_files
    from ..common import Character, SKILLS
    from ..generation.cards import private_library
    from ..paths import resources_dir
    from .build import Row
    c1b = resources_dir() / "content-1b"
    rows = []
    from ..paths import cache_tempdir
    with cache_tempdir("import-") as d:
        folder = Path(d) / "x"
        folder.mkdir()
        (folder / "character.yaml").write_bytes(dump(cand).encode("utf-8"))
        write_base_layout_files(folder, cand)
        try:
            ch = Character(folder, library_dirs=[c1b / "library", private_library()], campaign_dirs=[c1b / "campaigns"])
            context_for(ch, rules)
        except Exception as e:                         # the candidate doesn't load: that's the finding
            return [Row("cross-check", "character", "doesn't load", flags=["conflict"], note=f"{type(e).__name__}: {e}")]
        ours = {"ac": cand.get("ac", {}).get("value"), "hp_max": ch.hp_max, "initiative": ch.initiative,
                "prof_bonus": ch.pb, "passive_perception": ch.passive("Perception"), "speed": cand.get("speed")}
        for a in ("str", "dex", "con", "int", "wis", "cha"):
            ours[f"save.{a}"] = ch.save[a]
            ours[f"mod.{a}"] = ch.mod[a]
        for sk, _ in SKILLS:
            ours[f"skill.{sk}"] = ch.skill_bonus(sk)
        if cand.get("spellcasting"):
            ours["spellcasting.dc"], ours["spellcasting.attack"] = ch.dc, ch.atk
        for k, v in ours.items():
            fv = form.get(k)
            if fv is None or not str(fv.value).strip():
                continue
            theirs = _num(fv.value)
            same = theirs == v
            rows.append(Row("cross-check", k, str(fv.value), f"{fv.file} p{fv.page} / {fv.field}", "form field",
                            f"ours: {v:+d}" if isinstance(v, int) and k not in ("ac", "hp_max", "speed", "passive_perception",
                                                                                "spellcasting.dc")
                            else f"ours: {v}", [] if same else ["cross-check"],
                            "" if same else "the sheet and the candidate disagree: a sheet error, or a pick to correct"))
    return rows


# ---------------------------------------------------------------- writing
def _md(s) -> str:
    return str(s).replace("|", "/").replace("\n", " ").strip()


def write_outputs(folder, slug, plan, cand, res, rows, gated, calls, ev, ans, corrections_applied=(), form=None,
                  rules=None):
    folder = Path(folder)
    head = f"# Import candidate for {slug} (not the character's file: `characters import {slug} --accept` copies it)\n"
    (folder / "candidate.yaml").write_bytes(dump(cand, head).encode("utf-8"))
    (folder / "answers.yaml").write_bytes(dump(ans).encode("utf-8"))
    (folder / "provenance.yaml").write_bytes(dump({"rows": [
        {"area": r.area, "path": r.path, "value": r.value, "source": r.source, "quote": r.quote,
         "quote_text": getattr(getattr(r, "_sourced", None), "quote", ""),
         "confidence": getattr(getattr(r, "_sourced", None), "confidence", ""), "resolver": r.resolver,
         "flags": r.flags, "note": r.note, "correction": getattr(r, "correction", "")} for r in rows]}).encode("utf-8"))
    (folder / "gate.yaml").write_bytes(dump({"pages": [
        {"file": p.file, "page": p.page, "result": p.result, "lines_removed": p.lines_removed,
         "sha256": p.sha256, "filled_widgets": p.widgets, "image": p.image} for p in gated],
        "calls": [{k: v for k, v in c.items() if k != "tokens"} for c in calls]}).encode("utf-8"))
    L = [f"# Review sheet: {cand.get('name', slug)} ({slug})", "",
         "Every field of the candidate character.yaml, where it came from, the quote check, what the rules data "
         "and resolver say, and a flag where you need to look. Nothing has been written to the character's folder.", ""]
    L += ["## Files", ""]
    from .gate import sha256
    from .run import path_of
    for f in plan["files"]:
        p = path_of(f["path"])
        L.append(f"- `{p.name}`: {f.get('reader') or 'pages'}; sha256 `{sha256(p.read_bytes())[:16]}…`")
    if plan.get("notes"):
        L.append(f"- `{Path(plan['notes']).name}`: the owner's notes (text)")
    L += ["", "## The D17 gate (every page of every file)", "", "| File | Page | Result | Lines removed |", "|---|---|---|---|"]
    for p in gated:
        L.append(f"| {p.file} | {p.page} | {p.result} | {p.lines_removed or ''} |")
    fields_scrubbed = [e for es in ev.values() for e in es if e.kind == "field" and e.lines_removed]
    if fields_scrubbed:
        L += ["", "Form fields sent with lines left out (a party member without consent): " +
              ", ".join(sorted({f"`{e.field}` ({e.lines_removed})" for e in fields_scrubbed}))]
    L += ["", "## The calls", "", "| Area | Outcome | Request | USD |", "|---|---|---|---|"]
    total = 0.0
    for c in calls:
        total += c["cost_usd"]
        rec = " (recorded)" if c.get("replayed") else ""
        L.append(f"| {c['area']} | {c['outcome']}{' (' + c['why'] + ')' if c.get('why') else ''} | {c['request_id'] or '-'}{rec} | "
                 f"${c['cost_usd']:.4f}{rec} |")
    L += ["", f"Total: **${total:.4f}**", ""]
    from collections import Counter
    cnt = Counter(f for r in rows for f in r.flags)
    L += ["## Summary", "", f"- {len(rows)} rows; flags: " + (", ".join(f"{k} {v}" for k, v in sorted(cnt.items())) or "none"),
          f"- resolver: {len(res.open)} open choice(s), {len(res.conflicts)} conflict(s), "
          f"{len(res.rulings_needed)} ruling(s) needed, {len(res.rulings_pending)} pending, "
          f"{len(res.edition_notes)} edition note(s)", ""]
    if corrections_applied:
        L += ["## Your corrections (applied)", ""] + [f"- `{p}`: {x}" for p, x in corrections_applied] + [""]
    sign = (load_corrections(folder).get("signed_off") or {})
    if sign:
        L += [f"**Signed off** by {sign.get('by')} on {sign.get('date')}.", ""]
    order = ["identity", "build", "abilities", "choices", "spells", "equipment", "story", "intent", "companion",
             "rulings", "resolver", "cross-check"]
    for area in order:
        rs = [r for r in rows if r.area == area]
        if not rs:
            continue
        L += [f"## {area.capitalize()}", "", "| # | Field | Value | Source | Quote check | Resolver | Flags | Note | Correction |",
              "|---|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(rs, 1):
            L.append(f"| {i} | {_md(r.path)} | {_md(r.value)} | {_md(r.source)} | {_md(r.quote)} | {_md(r.resolver)} | "
                     f"{_md(', '.join(r.flags))} | {_md(r.note)} | {_md(getattr(r, 'correction', ''))} |")
        L.append("")
    L += ["## Correcting and signing off", "",
          f"Write `.cache/import/{slug}/corrections.yaml` (the format is at the top of `importer/review.py`), rerun the "
          f"import with `--replay` (no new calls), and sign off with `signed_off: {{by, date}}`. `--accept` needs every "
          f"{', '.join(BLOCKING)} row corrected or accepted; open choices and pending rulings may stay (D21).", ""]
    (folder / "review.md").write_bytes("\n".join(L).encode("utf-8"))
