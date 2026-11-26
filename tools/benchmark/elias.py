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


def stage_playbook(n, mode):
    return run(["claude", "playbook", SLUG, "--mode", mode], logs(n) / "playbook.log")


def stage_approve(n):
    return run(["claude", "playbook", SLUG, "--approve", "--playbook", str(PLAYBOOK)], logs(n) / "approve.log")


def stage_sections(n, mode):
    code = 0
    for slot, f in SWAPS.items():
        code |= run(["claude", "guide", SLUG, "--section", slot, "--swap", f"{slot}={f}", "--playbook", str(PLAYBOOK),
                     "--mode", mode], logs(n) / f"{slot}.log")
    swaps = [x for slot, f in SWAPS.items() for x in ("--swap", f"{slot}={f}")]
    code |= run(["claude", "guide", SLUG, "--consistency", "--out", str(DRY), "--playbook", str(PLAYBOOK), *swaps,
                 "--mode", mode], logs(n) / "v7.log")
    return code


# ---------------------------------------------------------------- the report
def _section_text(path: Path) -> list[str]:
    from dnd_doc_builder.generation.claims import section_lines
    data = load(path).data
    blocks = data.get("blocks") if isinstance(data, dict) else data
    out = []
    for blk in blocks or []:                 # an approved file may hold blocks section_lines doesn't read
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
    """(#, item, result, evidence) for the ten items; '(you)' where only Sahib can judge."""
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
    absolute = len(re.findall(r'"never" / "always" in advice', text))
    nevers = [m.group(0) for m in re.finditer(r"[^.\n]*\b(?:never|always)\b[^.\n]*", " ".join(secs.values()), re.I)]
    out.append(("6", "no rigid \"never\" outside a rule", f"{absolute} V4 warning(s) in the logs; judge the sentences (you)",
                "; ".join(f'"{x.strip()}"' for x in nevers) or "no never / always in the sections"))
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
    return out


def report(n):
    p = ROOT / ".cache" / "reports" / f"phase-3c-benchmark-{n}.md"
    L = [f"# Phase 3c Elias benchmark, run {n}", "",
         "Dry run only (`.cache/generation/elias-lumeri/`): his playbook, then `v2.concentration` and `guide.combat`, "
         "each standing for its approved file, then V7. His folder isn't written.", "",
         "## Checklist (D20)", "", "| # | Item | Result | Evidence |", "|---|---|---|---|"]
    for row in checklist(n):
        L.append("| " + " | ".join(x.replace("|", "/").replace("\n", " ") for x in row) + " |")
    L += ["", "## The playbook (generated)", "", "```yaml",
          dump(load(PLAYBOOK).data).rstrip() if PLAYBOOK.exists() else "(not written yet)", "```", ""]
    for slot, f in SWAPS.items():
        L += [f"## {slot}", "", f"### Approved ({f})", "", "```"] + _section_text(folder() / f) + ["```", ""]
        L += ["### Generated", "", "```"] + (_section_text(DRY_FILES[slot]) if DRY_FILES[slot].exists()
                                              else ["(not written yet)"]) + ["```", ""]
    for name in ("playbook", "approve", *SWAPS, "v7"):
        t = _read(logs(n) / f"{name}.log")
        if t:
            L += [f"## Log: {name}", "", "```", t.rstrip(), "```", ""]
    costs = re.findall(r"run cost: \$([0-9.]+)", "\n".join(_read(x) for x in logs(n).glob("*.log")))
    L += ["## Cost", "", f"Runs: {', '.join('$' + c for c in costs) or '-'}; total "
          f"${sum(float(c) for c in costs):.4f} (V7's own run cost is in its log).", ""]
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"report: {p}")


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("n", type=int)
    a.add_argument("stage", choices=("playbook", "approve", "sections", "report"))
    a.add_argument("--mode", default="record", choices=("live", "record", "replay"))
    a = a.parse_args(argv)
    code = {"playbook": lambda: stage_playbook(a.n, a.mode), "approve": lambda: stage_approve(a.n),
            "sections": lambda: stage_sections(a.n, a.mode), "report": lambda: 0}[a.stage]()
    report(a.n)
    return code


if __name__ == "__main__":
    sys.exit(main())
