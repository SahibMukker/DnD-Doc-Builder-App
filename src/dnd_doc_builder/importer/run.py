"""`characters import <slug> --plan plan.yaml`: one character's import into `.cache/import/<slug>/`.

The plan (in .cache, private) says what to read and where it goes:

    slug: rook-example                                                       # an invented example
    campaign: hollow
    rules: '2024'
    files:
    - path: 03-other-characters/rook/Rook_Character_Sheet_Level4.pdf        # under the resources folder
      reader: official-form                                                  # no model (forms.py)
      fields: {2: [text.features, text.proficiencies, text.attacks], 3: [text.equipment, story.treasure],
               4: [story.traits, story.ideals, ...], 5: [text.features_2]}  # the free-text boxes each area reads
    - path: 03-other-characters/rook/Rook_Character_Sheet_v2_Level4.pdf
      pages: {4: [9, 10, 11, 12], 5: [3]}                                    # through the D17 gate
      secret: [13]
    notes: 03-other-characters/rook/info.md                                  # every area reads it
    secret_terms: [Moon Vial]                                                # items / fields held back (F14)

Writes candidate.yaml, provenance.yaml, review.md and gate.yaml there, and nothing else (D4).
"""
from __future__ import annotations

import re
from pathlib import Path

from ..content_yaml import dump, load
from ..paths import REPO_DIR, resources_dir
from . import areas as A
from . import build as B
from . import forms as F
from . import gate as G

OUT = REPO_DIR / ".cache" / "import"


def norm(s) -> str:
    return " ".join(str(s).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
                    .replace("*", "").lower().split())


# ---------------------------------------------------------------- the consent side
def path_of(p) -> Path:
    """A plan's file: an absolute path (a fixture's rendered PDF), else one under the resources folder."""
    p = Path(p)
    return p if p.is_absolute() else resources_dir() / p


def withheld_names(campaign: str | None, slug: str, fixture: bool = False) -> list[str]:
    """Every name of the campaign's party members without an `api` consent (as the pack leaves them out)."""
    from ..generation import consent as C
    if not campaign or fixture:
        return []
    camp = resources_dir() / "content-1b" / "campaigns" / campaign / "campaign.yaml"
    data = load(camp).data or {} if camp.exists() else {}
    reg = C.load_register()
    blocked = []
    for p in data.get("party") or []:
        n = p.get("character")
        s = C.slug_for(n, reg) if n else None
        if n and (s is None or "api" not in reg.characters[s].scope):
            blocked.append(n)
    return C.withheld_names(blocked, reg)


# ---------------------------------------------------------------- evidence
def evidence_for(plan, forms_read, withheld) -> tuple[dict[int, list], list[G.Page]]:  # noqa: C901
    """{area: [Evidence]} and every gated page (for the gate log)."""
    ev: dict[int, list] = {}
    gated: list[G.Page] = []
    notes = plan.get("notes")
    for f in plan["files"]:
        path = path_of(f["path"])
        if f.get("reader"):
            gated += G.gate_file(path, withheld, form=True)
            vals = forms_read[f["path"]]
            for area, keys in (f.get("fields") or {}).items():
                for k in keys:
                    v = vals.get(k)
                    if v is None or not str(v.value).strip():
                        continue
                    text, removed = G.scrub_text(v.value, withheld)
                    ev.setdefault(int(area), []).append(A.Evidence("field", v.file, v.page, v.field, text,
                                                                   lines_removed=removed))
            continue
        wanted = sorted({p for ps in (f.get("pages") or {}).values() for p in ps})
        pages = G.gate_file(path, withheld, select=wanted, secret=f.get("secret") or [])
        gated += pages
        by = {pg.page: pg for pg in pages}
        for area, ps in (f.get("pages") or {}).items():
            for p in ps:
                pg = by.get(p)
                if pg is not None and pg.sent:
                    ev.setdefault(int(area), []).append(A.Evidence("page", pg.file, pg.page, "", pg.text, gate=pg,
                                                                   lines_removed=pg.lines_removed))
    if notes:
        np = path_of(notes)
        text, removed = G.scrub_text(np.read_text(encoding="utf-8"), withheld)
        for area in ev:
            ev[area].append(A.Evidence("notes", np.name, 0, "", text, lines_removed=removed))
    return ev, gated


# ---------------------------------------------------------------- the quote check
def quote_check(s, sources: dict) -> str:
    """verified | unverified | - (absent): the quote, normalized, in the text of the page or field it names."""
    if not (B.present(s) or getattr(s, "quote", "")):
        return "-"
    q = norm(s.quote)
    if not q:
        return "unverified"
    key = (s.file, s.page, s.field)
    hay = sources.get(key) or (sources.get((s.file, s.page, "")) if not s.field else None)
    if hay is None and s.field:
        hay = sources.get((s.file, s.page, s.field.strip()))
    return "verified" if hay is not None and q in norm(hay) else "unverified"


def source_texts(ev: dict, forms_read, plan) -> dict:
    """(file, page, field) -> the full text a quote may come from: pypdf's text of every gated page (all
    of it, even the lines removed before sending: the quote is checked locally), every form field, the notes."""
    from pypdf import PdfReader
    out = {}
    for f in plan["files"]:
        path = path_of(f["path"])
        if f.get("reader"):
            for k, v in forms_read[f["path"]].items():
                for x in (v if isinstance(v, list) else [v]):           # spells.all, equipment.rows: tuples
                    for y in (x if isinstance(x, tuple) else (x,)):
                        if isinstance(y, F.Value):
                            out[(y.file, y.page, y.field)] = y.value
            continue
        r = PdfReader(str(path))
        for i, p in enumerate(r.pages, 1):
            out[(path.name, i, "")] = p.extract_text() or ""
    if plan.get("notes"):
        np = path_of(plan["notes"])
        out[(np.name, 0, "")] = np.read_text(encoding="utf-8")
    return out


def recorded(target: str) -> dict | None:
    """The last call the ledger has for this target that was really made (live or record) and accepted."""
    from ..generation import ledger as LG
    hits = [x for x in LG.read() if x.get("target") == target and x.get("mode") in ("live", "record")
            and x.get("outcome") == "ok"]
    return hits[-1] if hits else None


# ---------------------------------------------------------------- the import
def run_import(slug: str, plan_path, client, log=print, areas=None) -> Path:
    from ..rules.loader import load_rules
    plan = load(Path(plan_path)).data
    campaign = plan.get("campaign")
    fixture = bool(plan.get("fixture"))                # an invented character: nothing real is sent
    # the write guard (3c), before anything is read or sent: a real character's import is written only under .cache/
    from ..paths import guard_write, is_real_character
    guard_write(Path(plan.get("out") or OUT / slug),
                real=any(is_real_character(path_of(f["path"])) for f in plan["files"])
                or (plan.get("notes") is not None and is_real_character(path_of(plan["notes"]))))
    withheld = withheld_names(campaign, slug, fixture)
    forms_read = {}
    for f in plan["files"]:
        if f.get("reader") == "official-form":
            forms_read[f["path"]] = F.read_official(path_of(f["path"]))
        elif f.get("reader") == "dndb-form":                # the D&D Beyond layout: widgets, no /AcroForm
            forms_read[f["path"]] = F.read_dndb(path_of(f["path"]))
        elif f.get("reader"):
            raise SystemExit(f"{f['path']}: reader {f['reader']!r}: official-form or dndb-form")
    ev, gated = evidence_for(plan, forms_read, withheld)
    replies, calls = {}, []
    from ..generation.client import Client
    prev = {}                                            # --replay: the keys the last run recorded (gate.yaml)
    g_prev = Path(plan.get("out") or OUT / slug) / "gate.yaml"
    if g_prev.exists():
        for c in (load(g_prev).data or {}).get("calls") or []:
            a_, p_ = str(c.get("area", "")).split(".") if "." in str(c.get("area", "")) else (c.get("area"), 0)
            if c.get("key") and c.get("outcome") == "ok":
                prev.setdefault(int(a_), {})[int(p_)] = c["key"]
    replayer = Client(client.command, mode="replay") if areas else None
    for area in sorted(ev):
        cl = client if not areas or area in areas else replayer      # --areas: only these are called
        out, why, rs = A.call(cl, slug, area, ev[area], campaign, withheld, fixture,
                              keys=prev.get(area) if cl.mode == "replay" else None)
        for i, r in enumerate(rs):
            req_id, usd, replayed = r.request_id, r.cost_usd, False
            if cl.mode == "replay":                    # what the recorded call cost, and its request id (the ledger)
                rec = recorded(f"{slug}:area{area}.{i}")
                if rec is not None:
                    req_id, usd, replayed = rec["request_id"], rec["cost_usd"], True
            calls.append({"area": f"{area}.{i}", "outcome": r.outcome, "request_id": req_id, "key": r.key,
                          "cost_usd": round(usd, 6), "tokens": r.usage, "why": why if i == len(rs) - 1 else None,
                          "replayed": replayed})
        log(f"area {area} ({A.S.NAMES[area]}): {len(rs)} call(s), {rs[-1].outcome}, ${sum(r.cost_usd for r in rs):.4f}"
            + (f" ({why})" if why else ""))
        if out is not None:
            replies[area] = out
    if fixture:
        from ..generation.pack import FIXTURES
        camp_dir = FIXTURES / "campaigns" / campaign if campaign else None
        rules = load_rules(private=[FIXTURES / "rules"], campaign=camp_dir)
    else:
        camp_dir = resources_dir() / "content-1b" / "campaigns" / campaign if campaign else None   # the campaign folder
        rules = load_rules(private=[resources_dir() / "private" / "rules"], campaign=camp_dir)
    form = next(iter(forms_read.values()), {})
    from .mapper import map_import
    from .review import cross_check, load_corrections
    folder = Path(plan.get("out") or OUT / slug)
    ans, rows, cand, res, applied = map_import(slug, plan, form, replies, rules, load_corrections(folder))
    if form:
        rows += cross_check(cand, form, rules, plan)
    for path, text in applied:                          # the Correction column
        for r in rows:
            if r.path == path or (path.startswith("play_intent.must_use") and r.path == "play_intent.must_use"
                                  and "unresolved id" in r.flags):
                r.correction = (getattr(r, "correction", "") + "; " if getattr(r, "correction", "") else "") + text
    for c in load_corrections(folder).get("corrections") or []:    # a choice correction that places an unplaced value
        if c.get("at") == "choices" and "key" in c and c.get("value") is not None:
            v = c["value"]
            placed = set(v.get("pick") or [] if isinstance(v, dict) else v)
            for r in rows:
                if r.path.startswith("unplaced ") and r.value in placed:
                    text = f"placed in {c['key']} ({c.get('by', '?')}, {c.get('date', '?')})"
                    r.correction = (getattr(r, "correction", "") + "; " if getattr(r, "correction", "") else "") + text
    texts = source_texts(ev, forms_read, plan)
    for row in rows:
        s = getattr(row, "_sourced", None)
        if s is not None:
            row.quote = quote_check(s, texts)
            if row.quote == "unverified":
                row.flags.append("unverified quote")
            if getattr(s, "confidence", "high") == "low":
                row.flags.append("low confidence")
    folder.mkdir(parents=True, exist_ok=True)
    from .review import write_outputs
    write_outputs(folder, slug, plan, cand, res, rows, gated, calls, ev, ans, applied)
    log(f"wrote {folder} (candidate.yaml, provenance.yaml, review.md, gate.yaml); nothing else was written")
    return folder
