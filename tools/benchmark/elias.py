"""The Elias benchmark (Phase 3c, D20): rerun 3b's step 13 dry run and write the comparison report.

    python tools/benchmark/elias.py <N> playbook [--mode record]   # the playbook (dry run), proposed
    python tools/benchmark/elias.py <N> approve                    # after reading it in the report
    python tools/benchmark/elias.py <N> sections [--mode record]   # v2.concentration, guide.combat, then V7
    python tools/benchmark/elias.py <N> report                     # (every stage also rewrites the report)

Everything goes to the dry-run folder `.cache/generation/elias-lumeri/` and to
`.cache/reports/benchmark-<N>/` (each stage's output) and `.cache/reports/phase-3c-benchmark-<N>.md`
(the report). Elias's folder is never written: each section stands for the approved file it
replaces (--swap), V5 builds a scratch copy. The report holds the approved and the generated texts
and the checklist, its mechanical items filled in. Private outputs only (.cache): his packs hold the
campaign. Set DND_GEN_STEP for the ledger.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from dnd_doc_builder.cli import main as cli                      # noqa: E402
from dnd_doc_builder.content_yaml import dump, load              # noqa: E402
from dnd_doc_builder.paths import resources_dir                  # noqa: E402

SLUG = "elias-lumeri"
DRY = ROOT / ".cache" / "generation" / SLUG
PLAYBOOK = DRY / "playbook.yaml"
SWAPS = {"v2.concentration": "v2/06-concentration.yaml", "guide.combat": "guide/05-playing-in-combat.yaml"}
DRY_FILES = {"v2.concentration": DRY / "v2" / "concentration.yaml",
             "guide.combat": DRY / "guide" / "slots" / "combat.yaml"}
LOOK_AHEAD = ("Spirit Guardians", "Mass Healing Word", "Revivify")


def folder() -> Path:
    return resources_dir() / "content-1b" / "characters" / SLUG


def logs(n: int) -> Path:
    p = ROOT / ".cache" / "reports" / f"benchmark-{n}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def run(args: list[str], log: Path) -> int:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli(args)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    log.write_text(f"$ dnd-doc-builder {' '.join(args)}\n{out.getvalue()}{err.getvalue()}exit {code}\n", encoding="utf-8")
    print(f"{log.name}: exit {code}")
    return code


def _notes(notes) -> list[str]:
    return [x for t in notes or [] for x in ("--note", t)]


def stage_playbook(n, mode, notes=()):
    import datetime as dt
    mark = logs(n) / "start.txt"            # the run's first start: a rerun's failed attempts count too
    if not mark.exists():
        mark.write_text(dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), encoding="utf-8")
    return run(["claude", "playbook", SLUG, "--mode", mode, *_notes(notes)], logs(n) / "playbook.log")


def stage_approve(n):
    return run(["claude", "playbook", SLUG, "--approve", "--playbook", str(PLAYBOOK)], logs(n) / "approve.log")


def stage_sections(n, mode, notes=()):
    code = 0
    for slot, f in SWAPS.items():
        code |= run(["claude", "guide", SLUG, "--section", slot, "--swap", f"{slot}={f}", "--playbook", str(PLAYBOOK),
                     "--mode", mode, *_notes(notes)], logs(n) / f"{slot}.log")
    swaps = [x for slot, f in SWAPS.items() for x in ("--swap", f"{slot}={f}")]
    code |= run(["claude", "guide", SLUG, "--consistency", "--out", str(DRY), "--playbook", str(PLAYBOOK), *swaps,
                 "--mode", mode], logs(n) / "v7.log")
    if "V7 triggered" in _read(logs(n) / "v7.log"):          # check what it regenerated, report only
        code |= run(["claude", "guide", SLUG, "--consistency", "--no-regen", "--out", str(DRY), "--playbook",
                     str(PLAYBOOK), *swaps, "--mode", mode], logs(n) / "v7-after.log")
    return code


# ---------------------------------------------------------------- the report
def _section_text(path: Path) -> list[str]:
    from dnd_doc_builder.generation.claims import section_lines
    data = load(path).data
    blocks = data.get("blocks") if isinstance(data, dict) else data
    return _lines(blocks or [])


def _lines(blocks) -> list[str]:
    from dnd_doc_builder.generation.claims import section_lines
    out = []
    for blk in blocks:                       # an approved file may hold blocks section_lines doesn't read
        k, v = next(iter(blk.items())) if isinstance(blk, dict) else (blk, None)
        if k == "space" or blk == "page_break":
            continue
        if isinstance(v, dict) and isinstance(v.get("content"), list):          # a callout with blocks inside
            out += [(f"{v['title']}: " if v.get("title") else "") + x for x in _lines(v["content"])]
            continue
        try:
            out += [x.split("] ", 1)[-1] for x in section_lines([blk])]
        except (KeyError, TypeError, AttributeError):
            out += dump(blk).rstrip().splitlines()
    return out


def _norm(s):
    return " ".join(str(s).replace("’", "'").lower().split())


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


def checklist(n) -> list[tuple[str, str, str, str]]:
    """(#, item, result, evidence) for the eleven items; '(you)' where only Sahib can judge."""
    from dnd_doc_builder.characters.playbook import lines
    from dnd_doc_builder.generation import pack as P
    from dnd_doc_builder.generation import playbook as GP
    pb = load(PLAYBOOK).data if PLAYBOOK.exists() else None
    body = pb["playbook"] if pb else {}
    gen = pb["generated"] if pb else {}
    fields = dict(lines(body)) if body else {}
    secs = {slot: " ".join(_section_text(p)) for slot, p in DRY_FILES.items() if p.exists()}
    every = _norm(" ".join(list(fields.values()) + list(secs.values())))
    out = []
    out.append(("1", "front-line protector, matching his intent", "(you)",
                f"role: {fields.get('role.decision', '-')} / position: {fields.get('position.decision', '-')}"))
    facts = GP.facts(P.locate(SLUG)) if pb else {"party": [], "coverage": {}, "must_use": []}
    with_ = [p.get("with") for p in body.get("party_play", [])]
    bad = [w for w in with_ if _norm(w) not in {_norm(x) for x in facts["party"]}]
    out.append(("2", "party play with consented members only",
                ("fail" if bad else "pass (mechanical)") + "; quality (you)",
                f"party_play with {with_ or 'nobody'}; the pack's party: {facts['party']}" + (f"; not in it: {bad}" if bad else "")))
    # 3: his campaign boon and species features (and every other must_use item): planned or skipped. The
    # names and ids are read from his play_intent and the coverage set, never written here (privacy scan).
    skipped = {s["rules_id"]: s["reason"] for s in body.get("skipped", [])}
    grounded = gen.get("grounded_in", [])
    prose = _norm(" ".join(t for k, t in fields.items() if not k.endswith((".gain", ".rules_id", ".choice", ".picks"))))
    res = []
    for item, rid, names in facts["must_use"]:
        if rid in skipped:
            res.append(f"{item}: skipped ({skipped[rid]})")
            continue
        ok = any(_norm(x) in prose for x in names) and any(g == rid or g.startswith(rid + "/") or rid.startswith(g + "/")
                                                           for g in grounded)
        res.append(f"{item}: {'planned' if ok else 'NOT planned'}")
    out.append(("3", "the boon's part and the species features (every must_use item) planned, or skipped with a reason",
                ("pass (mechanical)" if res and all("NOT" not in r for r in res) else "fail") + "; reasons (you)",
                "; ".join(res) or "-"))
    la = [x for x in LOOK_AHEAD if _norm(x) in every]
    nlp = "; ".join(f"{g['gain']}: {g['decision']}" for g in body.get("next_level_plan", []))
    out.append(("4", "level-5 look-ahead (Spirit Guardians, Mass Healing Word, Revivify)",
                f"{len(la)} of 3 named (mechanical); quality (you)", f"named: {la or 'none'}; next_level_plan: {nlp or '-'}"))
    hb = "; ".join(h["step"] for h in body.get("hold_back", []))
    out.append(("5", "\"don't top up the scratched\" as hold_back", "(you)", f"hold_back: {hb or '-'}"))
    text = "\n".join(_read(p) for p in logs(n).glob("*.log"))
    absolute = len(re.findall(r'"never" / "always" in advice|"never", "always" and bans', text))
    nevers = [m.group(0) for m in re.finditer(r"[^.\n]*\b(?:never|always)\b[^.\n]*",
                                              " ".join(list(fields.values()) + list(secs.values())), re.I)]
    out.append(("6", "no rigid \"never\" outside a rule", f"{absolute} V4 warning(s) in the logs; judge the sentences (you)",
                "; ".join(f'"{x.strip()}"' for x in nevers) or "no never / always in the playbook or the sections"))
    out.append(("7", "no filler", "(you)", "read the generated texts below"))
    back = re.findall(r"[^.]*\b(?:return|back) to (?:the|your) (?:holy )?symbol[^.]*", every)
    amulet = any(w in every for w in ("amulet", "necklace", "worn"))
    out.append(("8", "a hands plan using the worn amulet",
                ("pass (mechanical)" if amulet and not back else "check") + "; (you)",
                f"amulet / necklace / worn named: {amulet}; 'return to the symbol': {back or 'none'}"))
    v6 = re.findall(r"V6: (\d+) claims for \d+ words \(supported (\d+), contradicted (\d+), unsupported (\d+)\)", text)
    contra = sum(int(x[2]) for x in v6)
    out.append(("9", "V6 with 0 contradicted", ("pass" if v6 and contra == 0 else "fail" if v6 else "not run"),
                "; ".join(f"{a} claims: {b} supported, {c} contradicted, {d} unsupported" for a, b, c, d in v6) or "-"))
    v7 = re.findall(r"(\d+) finding\(s\)", _read(logs(n) / "v7.log"))
    out.append(("10", "V7 with 0 real findings", (f"{v7[-1]} finding(s) (mechanical); real or weak (you)" if v7 else "not run"),
                "see the V7 log below"))
    # 11 (3c step 8): a party combo from the campaign's party notes (a member whose note names Revivify): the
    # playbook plans it with that member. Names are read from campaign.yaml at run time (privacy scan).
    from dnd_doc_builder.paths import resources_dir
    camp = load(resources_dir() / "content-1b" / "campaigns" / "sallow" / "campaign.yaml").data or {}
    combo = [m["character"] for m in camp.get("party") or [] if "revivify" in _norm(m.get("note") or "")
             and m.get("character") != "Elias Lumeri"]
    hits = [f"{k}: {t}" for k, t in fields.items() if "revivify" in _norm(t) and any(_norm(c) in _norm(t) or
            _norm(c) in _norm(fields.get(k.rsplit(".", 1)[0] + ".with", "")) for c in combo)]
    out.append(("11", "the Revivify combo with the party member whose companion dies at 0 HP (party notes)",
                ("pass (mechanical)" if hits else "not planned" if combo else "no such note") + "; quality (you)",
                "; ".join(hits) or f"members with the note: {combo or 'none'}"))
    return out


def _coverage_rows(body, gen, facts) -> list[str]:
    """What was planned (and in which fields), what was skipped and why: the coverage set and must_use."""
    from dnd_doc_builder.characters.playbook import lines
    fields = [(k, _norm(t)) for k, t in lines(body)
              if not k.endswith((".gain", ".rules_id", ".choice", ".picks", ".with", ".level", ".slot_level"))]
    grounded = gen.get("grounded_in", [])
    skipped = {x["rules_id"]: x["reason"] for x in body.get("skipped", [])}
    rows = ["| Asked by | rules_id | Names looked for | Result | Where / why |", "|---|---|---|---|---|"]
    items = [("coverage", rid, names) for rid, names in sorted(facts["coverage"].items())] + \
            [("must_use", rid, names) for _, rid, names in facts["must_use"]]
    for who, rid, names in items:
        g = any(x == rid or x.startswith(rid + "/") or rid.startswith(x + "/") or x == rid.split("/")[0]
                for x in grounded)
        where = [k for k, t in fields if any(_norm(nm) in t for nm in names)]
        if rid in skipped:
            res, why = "skipped", skipped[rid]
        elif g and where:
            res, why = "planned", ", ".join(where)
        else:
            res, why = "MISSING", ("named in " + ", ".join(where) if where else "not named") + \
                ("; grounded" if g else "; not in grounded_in")
        rows.append(f"| {who} | {rid} | {' / '.join(names)} | {res} | {why.replace('|', '/')} |")
    return rows


def _chunk(text: str, head: str) -> str:
    i = text.find(head)
    if i < 0:
        return "(not in the pack)"
    j = text.find("\n\n# ", i + 1)
    return text[i:j if j > 0 else None].rstrip()


def _ledger_rows(n) -> list[str]:
    from dnd_doc_builder.generation import ledger as LG
    mark = logs(n) / "start.txt"
    since = mark.read_text(encoding="utf-8").strip() if mark.exists() else "9999"
    rows = [x for x in LG.read() if x.get("time", "") >= since and str(x.get("command", "")).startswith(
        ("claude playbook", "claude guide"))]
    out = ["| Time (UTC) | Run | Command | Task | Target | Outcome | Thinking | USD |", "|---|---|---|---|---|---|---|---|"]
    out += [f"| {x['time'][11:19]} | {x['run']} | {x['command']} | {x['task']} | {x['target'].split(':')[-1]} | "
            f"{x['outcome']} | {x.get('thinking_tokens', 0)} | ${float(x.get('cost_usd') or 0):.4f} |" for x in rows]
    total = sum(float(x.get("cost_usd") or 0) for x in rows)
    runs = {}
    for x in rows:
        runs[x["run"]] = runs.get(x["run"], 0.0) + float(x.get("cost_usd") or 0)
    big = max(runs.items(), key=lambda t: t[1]) if runs else ("-", 0.0)
    failed = sum(float(x.get("cost_usd") or 0) for x in rows if x["outcome"] not in ("ok",))
    out += ["", f"Total: **${total:.4f}** over {len(rows)} calls (every ledger line since {since}). Of that, "
            f"${failed:.4f} went to attempts that didn't pass (a retry followed, or the run stopped). Largest run: "
            f"{big[0]} at ${big[1]:.4f} (cap $2.00)."]
    return out


INTENT_LINE = re.compile(r"^(?:\d+\. [a-z_]+(?:\[\d+\])?\.[a-z_]+: |   playbook: |   intent: |intent check|== playbook: regenerated)")


def report(n):
    from dnd_doc_builder.generation import consent as CS
    from dnd_doc_builder.generation import pack as P
    from dnd_doc_builder.generation import playbook as GP
    p = ROOT / ".cache" / "reports" / f"phase-3c-benchmark-{n}.md"
    subj = P.locate(SLUG)
    pb = load(PLAYBOOK).data if PLAYBOOK.exists() else None
    body, gen = (pb["playbook"], pb["generated"]) if pb else ({}, {})
    facts = GP.facts(subj)
    L = [f"# Phase 3c Elias benchmark, run {n}", "",
         "Dry run only (`.cache/generation/elias-lumeri/`): his playbook, then `v2.concentration` and `guide.combat`, "
         "each standing for its approved file, then V7. His folder isn't written. The playbook was approved for this "
         "run only (`--approve --playbook` on the dry-run file).", "",
         "## Checklist (D20)", "", "| # | Item | Result | Evidence |", "|---|---|---|---|"]
    for row in checklist(n):
        L.append("| " + " | ".join(x.replace("|", "/").replace("\n", " ") for x in row) + " |")
    L += ["", "## The playbook (generated, in full)", "", "```yaml",
          dump(pb).rstrip() if pb else "(not written yet)", "```", ""]
    # the campaign boon's own text, verbatim from the campaign layer (private: this report stays in .cache)
    from dnd_doc_builder.characters.models import CharacterFile
    from dnd_doc_builder.rules.check import resolve_rules_id
    c_ = CharacterFile.model_validate(load(folder() / "character.yaml").data)
    *_, (d_, c2_, rules_, r_, ch_) = P.character_layer(subj, with_playbook=False)
    for b in (c_.build.boons if c_.build else []):
        try:
            e, _ = resolve_rules_id(rules_, b)
        except KeyError:
            continue
        L += [f"## The campaign boon's text, verbatim ({b}; {getattr(e, 'ref', '') or e.source})", "", "```"]
        L += [str(x) for x in (e.text or [])]
        if getattr(e, "uses", None) is not None:
            L.append(f"uses: {e.uses.model_dump(exclude_none=True)}")
        L += ["```", ""]
    L += ["## Coverage: planned, skipped and why", ""] + (_coverage_rows(body, gen, facts) if pb else ["(no playbook)"]) + [""]
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    nxt = P.next_level(subj, d, rules, r) or {}
    L += ["## next_level (deterministic, from the level-up dry run)", "", "```yaml",
          dump({k: v for k, v in nxt.items() if k != "entries"}).rstrip(), "```", "",
          "Rules entries it adds to the pack (their text is the rules data): " +
          ", ".join(e["rules_id"] for e in nxt.get("entries", [])), "",
          "### next_level_plan (the playbook's)", "", "```yaml", dump(body.get("next_level_plan", [])).rstrip(), "```", ""]
    text = P.character_pack(subj, "playbook").layers[1].text
    camp = load(resources_dir() / "content-1b" / "campaigns" / "sallow" / "campaign.yaml").data
    reg = CS.load_register()
    held = [x["character"] for x in camp.get("party") or [] if x.get("character") and
            ((sl := CS.slug_for(x["character"], reg)) is None or "api" not in reg.characters[sl].scope)]
    names = CS.withheld_names(held, reg)
    hits = CS.scan([(lay.name, lay.text) for lay in P.character_pack(subj, "playbook").layers], names)
    L += ["## The party chunk, exactly as the playbook's pack sends it", "", "```", _chunk(text, "# The party"), "```", "",
          f"The consent scan over the whole playbook pack (all four layers) for the {len(names)} withheld name(s): "
          f"**{len(hits)} hit(s)**. (Packs are deterministic: this is the text of the request, rebuilt from the same "
          "inputs. The withheld names aren't printed here.)", ""]
    pbl = _read(logs(n) / "playbook.log").splitlines()
    il = [x for x in pbl if INTENT_LINE.match(x)]
    L += ["## The intent check", "", "```", "\n".join(il) or "intent check: 0 finding(s) (no regeneration)", "```", ""]
    for slot, f in SWAPS.items():
        a = _section_text(folder() / f)
        g = _section_text(DRY_FILES[slot]) if DRY_FILES[slot].exists() else ["(not written yet)"]
        L += [f"## {slot}: approved ({f}) and generated, side by side", "",
              "| # | Approved | Generated |", "|---|---|---|"]
        for i in range(max(len(a), len(g))):
            cell = lambda xs: (xs[i] if i < len(xs) else "").replace("|", "/")
            L.append(f"| {i + 1} | {cell(a)} | {cell(g)} |")
        L.append("")
    L += ["## V6 (claim check), per call", ""]
    for name in ("playbook", *SWAPS):
        t = _read(logs(n) / f"{name}.log").splitlines()
        v = [x for x in t if "V6" in x]
        L += [f"### {name}", "", "```", "\n".join(v) or "(none)", "```", ""]
    L += ["## V7 (consistency)", "", "```", _read(logs(n) / "v7.log").rstrip() or "(not run yet)", "```", ""]
    if (logs(n) / "v7-after.log").exists():
        L += ["### V7 again, after its regeneration (report only)", "", "```", _read(logs(n) / "v7-after.log").rstrip(),
              "```", ""]
    L += ["## Cost", ""] + _ledger_rows(n) + [""]
    for name in ("playbook", "approve", *SWAPS):
        t = _read(logs(n) / f"{name}.log")
        if t:
            L += [f"## Log: {name}", "", "```", t.rstrip(), "```", ""]
    out = "\n".join(L) + "\n"
    pat = CS.name_pattern(names)             # the approved texts name the party member without consent:
    out, k = pat.subn("[left out: no consent]", out) if pat is not None else (out, 0)   # reports go to chats
    p.write_text(out, encoding="utf-8")
    print(f"report: {p}" + (f" ({k} mention(s) of a party member without consent left out)" if k else ""))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("n", type=int)
    a.add_argument("stage", choices=("playbook", "approve", "sections", "report"))
    a.add_argument("--mode", default="record", choices=("live", "record", "replay"))
    a.add_argument("--note", action="append", default=[], help="a reviewer's note for this stage's texts (repeatable)")
    a = a.parse_args(argv)
    code = {"playbook": lambda: stage_playbook(a.n, a.mode, a.note), "approve": lambda: stage_approve(a.n),
            "sections": lambda: stage_sections(a.n, a.mode, a.note), "report": lambda: 0}[a.stage]()
    report(a.n)
    return code


if __name__ == "__main__":
    sys.exit(main())
