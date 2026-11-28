"""`dnd-doc-builder claude ...`: the Claude layer's commands (Phase 3b).

  claude check                       one tiny live call: the key, the model, a ledger line, the cost arithmetic
  claude spend [--since DATE] [--by task|command|step]   totals from the ledger
  claude card <rules_id> [--write] [--note TEXT] [--mode M] [--cap USD]   one library card (T1)
  claude library-guide <rules_id> [--write] [--note TEXT] [--mode M] [--cap USD]   one library guide section
  claude pack <slug | folder | rules_id> [--section NAME] [--out DIR]
                                     the grounding pack as JSON (no API call), with a token estimate per layer
  claude playbook <slug> [--write] [--force] [--note TEXT] [--effort E] [--mode M] [--cap USD]
                                     a character's playbook (D16): the decisions its sections follow
  claude guide <slug> [--section SLOT] [--write] [--force] [--note TEXT] [--effort E] [--consistency]
               [--playbook FILE | --no-playbook]   the guide slots and v2 sections (T2), from the playbook
  claude thin <slug | rules_id ...>  the thin-entry report (no API call): entries too thin to ground advice on
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import ledger as L
from .client import CapExceeded, Client, GenerationError, Meta
from .config import cost, load_config
from . import mapper as M
from .consent import ConsentError
from .replay import ReplayMissing
from .secrets import NoKeyError, scrub


def _common(p, live_only=False):
    p.add_argument("--cap", type=float, default=None, metavar="USD",
                   help="lower the per-command cap for this run (it can't be raised)")
    if not live_only:
        p.add_argument("--mode", choices=("live", "record", "replay"), default=None,
                       help="default: $DND_GEN_MODE, else live")


def cmd_check(a):
    cfg = load_config()
    client = Client("claude check", mode="live", cap=a.cap, config=cfg)
    req = client.request("check", None, [{"role": "user", "content": "Reply with the single word: ok"}])
    r = client.call(req, Meta(task="check", target="-"))
    u = r.usage
    p = cfg.price(req["model"])
    print(f"model {r.response.get('model')}  request {r.request_id}  stop {r.stop_reason}  outcome {r.outcome}")
    print(f"reply: {r.text!r}")
    print(f"usage: input {u.get('input_tokens')}, cache write {u.get('cache_creation_input_tokens')}, "
          f"cache read {u.get('cache_read_input_tokens')}, output {u.get('output_tokens')} "
          f"(of which thinking {r.thinking_tokens})")
    print(f"cost: {u.get('input_tokens')} × ${p.input}/M + {u.get('cache_creation_input_tokens') or 0} × "
          f"${p.cache_write_5m}/M + {u.get('cache_read_input_tokens') or 0} × ${p.cache_read}/M + "
          f"{u.get('output_tokens')} × ${p.output}/M = ${cost(u, p, cfg.cache_ttl):.6f}  (prices {p.date}, {p.source})")
    print("ledger line:")
    print(json.dumps(L.read()[-1], ensure_ascii=False))
    return 0 if r.outcome == "ok" else 1


def cmd_spend(a):
    lines = [x for x in L.read() if not a.since or x["time"][:10] >= a.since]
    for s in L.spend_lines(lines, a.by):
        print(s)
    cfg = load_config()
    total = L.phase_total(cfg.phase, cfg.caps.phase_start)
    print(f"phase {cfg.phase} (since {cfg.caps.phase_start}): ${total:.4f} of ${cfg.caps.phase_usd:.2f}")
    big = L.largest_run(lines)
    if big:
        run, command, calls, usd = big
        print(f"largest single run: {command} (run {run}, {calls} call(s)) ${usd:.4f} of the per-command cap "
              f"${cfg.caps.command_usd:.2f}")
    return 0


T2_SLOTS = ("guide.intro", "guide.glance", "guide.combat", "guide.outside-combat", "guide.spells",
            "guide.build-paths", "guide.tips", "guide.summary", "v2.combat-modes", "v2.your-turn", "v2.concentration")


def cmd_pack(a):
    from . import pack as P
    out = a.out or P.PACKS
    if ":" in a.subject:                                     # a rules_id: a card or a library guide section
        from ..paths import resources_dir
        from ..rules.loader import load_rules
        priv = a.private or ([resources_dir() / "private" / "rules"]
                             if (resources_dir() / "private" / "rules").is_dir() else [])
        rules = load_rules(private=priv)
        slot = "card" if "/" in a.subject else "library-guide"
        packs = [P.entry_pack(rules, a.subject, slot)]
    else:
        subj = P.locate(a.subject, a.characters)
        packs = [P.character_pack(subj, s) for s in (a.section or T2_SLOTS)]
    client = Client("claude pack", mode="live", cap=a.cap) if a.count else None
    for pk in packs:
        path = P.write(pk, out)
        if client is not None:
            from .run import request_for
            counted = client.count_layers(request_for(client, pk), pk.meta())
            est = ", ".join(f"{n} {t}" for n, t in counted) + " tokens (counted by the API)"
        else:
            est = ", ".join(f"{l.name} ~{l.tokens}" for l in pk.layers) + " tokens (estimate)"
        print(f"{path}: {est}; {len(pk.rules_ids)} rules entries; "
              f"{'shareable' if pk.shareable else 'private'}"
              + (f"; {pk.dropped} item(s) left out for consent" if pk.dropped else ""))
    return 0


def _private_rules(a):
    from ..paths import resources_dir
    return a.private or ([resources_dir() / "private" / "rules"]
                         if (resources_dir() / "private" / "rules").is_dir() else [])


def attempt_lines(cfg, task, attempts, effort=None) -> list[str]:
    """One line per attempt: effort, tokens (thinking included in output), cache, cost, outcome, messages."""
    t = cfg.task(task)
    shown = effort or t.effort
    out = []
    for i, r in enumerate(attempts, 1):
        u = r.usage or {}
        out.append(f"attempt {i}: {r.outcome}  effort {shown}, thinking {t.thinking}  request {r.request_id}")
        out.append(f"  tokens: input {u.get('input_tokens')}, cache write {u.get('cache_creation_input_tokens') or 0}, "
                   f"cache read {u.get('cache_read_input_tokens') or 0}, output {u.get('output_tokens')} "
                   f"(of which thinking {r.thinking_tokens})  cost ${r.cost_usd:.6f}")
        for m in r.messages:
            out.append(f"  {m}")
    return out


def _report(client, pk, g, dest, write, claims=None):
    from .run import retry_diff
    print("\n".join(attempt_lines(client.cfg, pk.task, g.attempts, client.effort.get(pk.task))))
    if len(g.attempts) > 1:
        print("what the retry changed:")
        print(retry_diff(g.attempts, g.kind) or "  (nothing)")
    if claims is not None:
        from .claims import summary
        print(summary(claims))
    print(f"reviewer notes: {g.output.reviewer_notes or '(none)'}")
    print(f"written to {dest}" + ("" if write else " (not the library: pass --write)"))


def _one_card(client, rules, priv, rules_id, write, note_args):
    """Write one card (a feature, option, feat or spell): (the card, (pack, generated, destination)).
    Raises like generate() when the reply fails its checks."""
    from ..content_yaml import dump
    from . import cards as K
    from . import pack as P
    from . import notes as N
    from .run import generate
    from .validators import entry_context
    spell = K.is_spell(rules_id)
    slot = "spell-card" if spell else "card"
    shareable = P.entry_pack(rules, rules_id, slot).shareable
    notes = N.update(N.of_file(K.destination(rules_id, shareable, rules, True), rules_id), **note_args)
    pk = P.entry_pack(rules, rules_id, slot).with_notes(notes)
    K.refuse_live_library_write(client.mode, K.destination(rules_id, pk.shareable, rules, write), write)
    ctx = entry_context(rules, pk)
    ctx.card_check = (K.spell_card_check if spell else K.card_check)(rules, rules_id, priv)
    g = generate(client, pk, ctx)
    mapped = (M.to_spell_card if spell else M.to_card)(g.output, rules, rules_id)
    card = K.stamp(mapped, rules, g.output.grounded_in, g.result.response.get("model") or client.cfg.task(pk.task).model,
                   notes, task=pk.task, request_sha256=g.result.key)
    dest = K.destination(rules_id, pk.shareable, rules, write)
    if write and spell:
        K.write_spell_card(dest, card, pk.shareable)
    elif write:
        source, order = ("Feats", []) if K.is_feat(rules_id) else K.owner_order(rules, rules_id)
        K.write_card(dest, card, order, pk.shareable, source)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(dump({"spells" if spell else "features": [card]}).encode("utf-8"))
    return card, (pk, g, dest)


def cmd_card(a):
    """Write one library card (T1): a feature, an option, a feat or (3c) a spell."""
    from ..content_yaml import dump
    from ..rules.loader import load_rules
    from . import notes as N
    priv = _private_rules(a)
    rules = load_rules(private=priv, campaign=getattr(a, "campaign", None))
    client = Client("claude card", mode=a.mode, cap=a.cap)
    card, (pk, g, dest) = _one_card(client, rules, priv, a.rules_id, a.write, N.args(a))
    print(dump(card), end="")
    _report(client, pk, g, dest, a.write)
    return 0


def cmd_cards(a):
    """`claude cards --missing <slug | folder | answers file>`: every "card missing" placeholder of the
    character's draft build (its v2 and guide stories, no PDF), each written as `claude card` writes
    one; check-library gates each. An answers file is made into a scratch character first."""
    import tempfile
    from pathlib import Path
    from ..rules.loader import load_rules
    from . import cards as K
    from . import pack as P
    from . import notes as N
    target = Path(a.missing)
    with tempfile.TemporaryDirectory() as tmp:
        if target.is_file() and target.suffix in (".yaml", ".yml"):
            subj = _scratch_from_answers(target, Path(tmp), a)
        else:
            subj = P.locate(a.missing, a.characters)
        priv_lib = K.private_library()
        extra = [priv_lib] if not subj.fixture and priv_lib.is_dir() else []
        ids, other = K.missing_cards(subj, extra)
        priv = list(subj.private)
        camp = P._load(subj)[5]                       # 3c: the campaign layer too (a campaign boon's card)
    print(f"{len(ids)} card(s) missing" + (f", {len(other)} placeholder(s) that name no rules entry" if other else ""))
    for x in other:
        print(f"  can't write: {x}")
    for rid in ids:
        print(f"  {rid}")
    if a.list or not ids:
        return 0
    rules = load_rules(private=priv, campaign=camp)
    client = Client("claude cards", mode=a.mode, cap=a.cap)
    failed = []
    for rid in ids:
        print(f"== {rid}")
        try:
            card, (pk, g, dest) = _one_card(client, rules, priv, rid, a.write, N.args(a))
        except GenerationError as e:
            failed.append(rid)
            print(f"failed: {scrub(str(e))}")
            continue
        print("\n".join(attempt_lines(client.cfg, pk.task, g.attempts)))
        print(f"written to {dest}" + ("" if a.write else " (not the library: pass --write)"))
    print(f"{len(ids) - len(failed)} of {len(ids)} card(s) written" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def _scratch_from_answers(answers, tmp, a):
    """A scratch character (base layouts) from an answers file, as `characters new` makes one."""
    from pathlib import Path
    from ..characters.create import create
    from ..characters.layouts import write_base_layout_files
    from ..content_yaml import dump, load
    from ..paths import resources_dir
    from ..rules.loader import load_rules
    from . import pack as P
    fixture = P.FIXTURES.resolve() in Path(answers).resolve().parents
    priv = [P.FIXTURES / "rules"] if fixture else (a.private or [resources_dir() / "private" / "rules"])
    data, problems = create(load(answers).data, load_rules(private=priv))
    if data is None:
        raise SystemExit(f"{answers}: " + "; ".join(str(x) for x in problems))
    folder = Path(tmp) / "scratch"
    folder.mkdir()
    (folder / "character.yaml").write_bytes(dump(data).encode("utf-8"))
    write_base_layout_files(folder, data)
    if fixture:
        return P.Subject("scratch", folder, True, [P.FIXTURES / "library"], [P.FIXTURES / "campaigns"], priv)
    c1b = resources_dir() / "content-1b"
    return P.Subject("scratch", folder, False, [c1b / "library"], [c1b / "campaigns"], priv)


def cmd_library_guide(a):
    """Write one library guide section (T1): a class, subclass, species or background."""
    from ..content_yaml import dump
    from ..rules.loader import load_rules
    from . import cards as K
    from . import pack as P
    from .run import generate
    from .validators import entry_context
    rules = load_rules(private=_private_rules(a))
    from . import notes as N
    shareable = P.entry_pack(rules, a.rules_id, "library-guide").shareable
    notes = N.update(N.of_file(K.guide_destination(a.rules_id, shareable, True)), **N.args(a))
    pk = P.entry_pack(rules, a.rules_id, "library-guide").with_notes(notes)
    from . import claims as V6
    ctx = entry_context(rules, pk)
    ctx.card_check = K.library_section_check(rules, a.rules_id)
    client = Client("claude library-guide", mode=a.mode, cap=a.cap)
    K.refuse_live_library_write(client.mode, K.guide_destination(a.rules_id, pk.shareable, a.write), a.write)
    ctx.claim_check = V6.checker(client, pk, lambda out: M.to_library_section(out, rules, a.rules_id)["blocks"])
    g = generate(client, pk, ctx)
    data = K.stamp(M.to_library_section(g.output, rules, a.rules_id), rules, g.output.grounded_in,
                   g.result.response.get("model") or client.cfg.task("library-guide").model, notes,
                   task="library-guide", request_sha256=g.result.key)
    dest = K.guide_destination(a.rules_id, pk.shareable, a.write)
    dest.parent.mkdir(parents=True, exist_ok=True)
    head = K.GUIDE_HEADER if pk.shareable else K.PRIVATE_HEADER
    dest.write_bytes(dump(data, head).encode("utf-8"))
    print(dump(data), end="")
    _report(client, pk, g, dest, a.write, ctx.claim_check)
    return 0


def _confirm_replace(name, target, st, force) -> bool:
    """D7 before writing: never a hand-written file; a locked one only with --force and a yes."""
    if st == "hand-written":
        print(f"{name}: {target.name} is hand-written: never replaced (D7); skipped")
        return False
    if st == "locked":
        if not force:
            print(f"{name}: {target.name} is locked (edited by hand): pass --force to replace it; skipped")
            return False
        if input(f"{name}: replace the hand-edited {target.name}? [y/N] ").strip().lower() != "y":
            print(f"{name}: kept")
            return False
    return True


def cmd_playbook(a):
    """D16: a character's playbook, the decisions its guide and v2 sections follow (generation/playbook.py)."""
    from ..characters import playbook as PBF
    from . import claims as V6
    from . import guide as GD
    from . import pack as P
    from . import playbook as GP
    from .run import generate
    from .validators import character_context
    subj = P.locate(a.slug, a.characters)
    target = PBF.path_of(subj.folder)
    cache = GD.CACHE / subj.slug / PBF.FILE
    if a.approve:                                      # 3c: approve, no call
        path = Path(a.playbook) if a.playbook else (target if target.exists() else cache)
        if not path.exists():
            raise GenerationError(f"{subj.slug}: no playbook to approve ({path})")
        was = PBF.approve(path)
        print(f"{path}: approved" + (f" (was {was})" if was != "approved" else " (already)"))
        return 0
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    if c.play_intent is not None and c.play_intent.status != "approved":
        raise GenerationError(f"{subj.slug}: play_intent is {c.play_intent.status}: the player confirms it first "
                              f"(set status: approved), then the playbook is written from it (D19)")
    from .readiness import refuse_unless_ready
    refuse_unless_ready(subj, "playbook")                   # 3c step 7 (D21): before any call
    st = PBF.state_of(target, d, r, rules).state if target.exists() else "new"
    if a.write and not _confirm_replace("playbook", target, st, a.force):
        return 0
    from . import intent as IC
    from . import notes as N
    notes = N.update(N.of_file(target) or ([] if a.write else N.of_file(cache)), **N.args(a))
    client = Client("claude playbook", mode=a.mode, cap=a.cap)
    if a.effort:
        client.effort["playbook"] = a.effort

    def write_one(notes_):
        pk_ = P.character_pack(subj, "playbook").with_notes(notes_)
        ctx_ = character_context(subj, pk_)
        ctx_.claim_check = V6.checker(client, pk_, GP.claim_blocks)
        g_ = generate(client, pk_, ctx_)
        data_, rest_ = GP.stamped(g_.output, subj, g_.result.response.get("model") or client.cfg.task(pk_.task).model,
                                  notes_, g_.result.key)
        return pk_, ctx_, g_, data_, rest_
    pk = P.character_pack(subj, "playbook").with_notes(notes)
    _thin(pk, subj.slug)
    pk, ctx, g, data, (dd, rr, rules_) = write_one(notes)
    checked, rep, why = IC.check(client, subj, data["playbook"])
    if rep is not None and checked:
        print("\n".join(IC.lines(checked, rep)))
    extra = IC.note(checked)
    if extra:                                          # once, with the intent items quoted (like V7)
        print("== playbook: regenerated once for the intent check")
        _report(client, pk, g, cache, False, ctx.claim_check)
        notes = N.update(notes, add=[extra])
        pk, ctx, g, data, (dd, rr, rules_) = write_one(notes)
        checked, rep, why = IC.check(client, subj, data["playbook"])
        left = [x for x in checked if x.verified and not x.explained]
        print("\n".join(IC.lines(checked, rep)) if rep is not None else f"intent check: not run ({why})")
        if left:
            print(f"intent check: {len(left)} finding(s) left after the regeneration (reported, not regenerated again)")
    elif rep is None and why != "no play_intent":
        print(f"intent check: not run ({why})")
    if a.write:
        PBF.write(target, data, dd, rr, rules_, force=a.force)
        dest = target
    else:
        dest = cache
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(dump_yaml(data).encode("utf-8"))
    print(f"== playbook ({st} -> generated)")
    print(dump_yaml(data["playbook"]), end="")
    _report(client, pk, g, dest, a.write, ctx.claim_check)
    print(f"run cost: ${client.spent:.4f}")
    return 0


def _thin(pk, what):
    from . import thin as T
    print("\n".join(T.lines(T.report(T.entries_of_pack(pk)), what)))


def cmd_thin(a):
    """The thin-entry report for a character's pack, or for rules entries by rules_id (no API call)."""
    from . import pack as P
    from . import thin as T
    ids = [x for x in a.subject if ":" in x]
    if ids:
        from ..rules.loader import load_rules
        rules = load_rules(private=_private_rules(a))
        print("\n".join(T.lines(T.report(T.entries_of_ids(rules, ids)), ", ".join(ids))))
    for slug in (x for x in a.subject if ":" not in x):
        subj = P.locate(slug, a.characters)
        _thin(P.character_pack(subj, "playbook"), subj.slug)
    return 0


def _use_playbook(subj, a, d, res, rules):
    """D16: the sections are written from a current playbook; refuse without one (--no-playbook: tests)."""
    from ..characters import playbook as PBF
    if a.no_playbook:
        subj.no_playbook = True
        return
    if a.playbook:
        subj.playbook_file = a.playbook
    path = subj.playbook_path()
    ok, st = PBF.current(path, d, res, rules)
    if st == "proposed":
        raise GenerationError(f"{subj.slug}: the playbook ({path}) is proposed, not approved: read it, then "
                              f"`claude playbook {subj.slug} --approve" + (f" --playbook {path}" if a.playbook else "") + "`")
    if not ok:
        raise GenerationError(f"{subj.slug}: no current playbook ({path.name} is {st}): write it first with "
                              f"`claude playbook {subj.slug} --write`, or pass --playbook FILE")


def cmd_guide(a):
    """T2: a character's guide slots and v2 sections (generation/guide.py), from its playbook (D16).

    Without --write it is a dry run into --out (default .cache/generation/<slug>/). A character without
    base layouts (Elias) only takes a dry run: `--swap SLOT=FILE` names the approved file a slot stands
    for, so the pack leaves that file out of "the other sections" and V5 builds a scratch copy with the
    generated blocks in its place."""
    from ..characters.layouts import uses_base
    from . import guide as GD
    from . import pack as P
    subj = P.locate(a.slug, a.characters)
    base = uses_base(subj.folder)
    if not base and a.write:
        raise GenerationError(f"{subj.slug}: no base layouts (extends: base): --write needs named slots; a dry run "
                              f"(no --write) goes to --out")
    subj.swaps = _swaps(a)
    from .readiness import refuse_unless_ready
    refuse_unless_ready(subj, "sections")                   # 3c step 7 (D21): before any call
    *_, (d, c, rules, r, ch) = P.character_layer(subj, with_playbook=False)
    from ..characters.resolve import resolve
    res = resolve(c, rules, check_fields=False)
    if a.consistency:
        if a.no_playbook:
            subj.no_playbook = True
        elif a.playbook:
            subj.playbook_file = a.playbook
        return _consistency(subj, a, d, res, rules)
    _use_playbook(subj, a, d, res, rules)
    slots = a.section or GD.slots_for(subj, ch)
    specs = P.slot_specs()
    for slot in slots:
        if slot not in specs:
            raise GenerationError(f"unknown section {slot!r}: one of {', '.join(GD.GUIDE_SLOTS + ('v2.roleplay',) + GD.V2_SECTIONS)}")
        if not base and slot not in subj.swaps:
            raise GenerationError(f"{slot}: {subj.slug} has no base layouts: say which approved file it stands for "
                                  f"with --swap {slot}=<doc>/<file>.yaml")
    _thin(P.character_pack(subj, slots[0]), subj.slug)              # one report: every section's pack holds them
    for slot in slots:
        _write_slot(subj, slot, a, d, res, rules)
    if not a.section and a.write:                      # a full run: V7 on the sections as they now are
        _consistency(subj, a, d, res, rules)
    return 0


def _swaps(a) -> dict:
    out = {}
    for x in a.swap or []:
        slot, _, rel = x.partition("=")
        if not rel:
            raise GenerationError(f"--swap {x!r}: SLOT=<doc>/<file>.yaml")
        out[slot.strip()] = rel.strip().replace("\\", "/")
    return out


def _out_dir(subj, a):
    from pathlib import Path
    from . import guide as GD
    return Path(a.out) if a.out else GD.CACHE / subj.slug


def _write_slot(subj, slot, a, d, res, rules, extra_notes=(), cli_notes=True):
    """Generate one slot (D7 before writing; the notes build up) and write it: into the folder with
    --write, else into the dry-run folder. Returns the destination, or None if skipped."""
    from . import claims as V6
    from . import guide as GD
    from . import notes as N
    from . import pack as P
    from .run import generate
    from .validators import character_context
    spec = P.slot_specs()[slot]
    target = GD.path_of(subj.folder, slot, spec)
    st = GD.state(target, d, res, rules)
    if a.write and not _confirm_replace(slot, target, st, a.force):
        return None
    dest = target if a.write else _out_dir(subj, a) / target.relative_to(subj.folder)
    prev = N.of_file(target) or ([] if a.write else N.of_file(dest))
    kw = N.args(a) if cli_notes else {"add": [], "clear": False, "drop": []}
    kw["add"] = list(kw["add"]) + list(extra_notes)
    notes = N.update(prev, **kw)
    pk = P.character_pack(subj, slot).with_notes(notes)
    ctx = character_context(subj, pk)
    client = Client("claude guide", mode=a.mode, cap=a.cap)
    eff = a.effort or client.cfg.slot_effort.get(slot)
    if eff:
        client.effort[pk.task] = eff                        # the section's call only, not V6
    ctx.claim_check = V6.checker(client, pk, lambda out, spec=spec: M.to_section(out, spec))
    g = generate(client, pk, ctx)
    data, dd, rr, rules_ = GD.stamped(g.output, spec, slot, subj, g, notes,
                                      g.result.response.get("model") or client.cfg.task(pk.task).model)
    if a.write:
        prev_state = GD.write(subj.folder, slot, spec, data, dd, rr, rules_, a.force)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(dump_yaml(data).encode("utf-8"))
        prev_state = st
    print(f"== {slot} ({prev_state} -> generated)" + (f"; stands for {subj.swaps[slot]}" if slot in subj.swaps else ""))
    print(dump_yaml(data["blocks"]), end="")
    if notes:
        print("review notes sent:\n" + "\n".join(f"  {i}. [{n['date']}] {n['text']}" for i, n in enumerate(notes, 1)))
    _report(client, pk, g, dest, a.write, ctx.claim_check)
    print(f"run cost: ${client.spent:.4f}")
    return dest


def _consistency(subj, a, d, res, rules):
    """V7 on the sections in the folder (or in --out, a dry run's). A section sentence that contradicts a
    playbook field (quotes checked) regenerates that section once, with a note quoting the field;
    contradictions between two sections stay report-only."""
    from . import consistency as V7
    from . import pack as P
    folder = subj.folder if _in_folder(subj, a) else _out_dir(subj, a)
    client = Client("claude guide --consistency", mode=a.mode, cap=a.cap)
    checked, rep, why = V7.check(client, subj, folder=folder)
    print(f"== V7, consistency ({folder})")
    if rep is None:
        print(f"not run: {why}")
        return 0
    print("\n".join(V7.lines(checked, rep)))
    print(f"run cost: ${client.spent:.4f}")
    pb = P.playbook_body(subj)
    triggered = [] if getattr(a, "no_regen", False) else V7.triggers(checked, pb, P.slot_specs())
    for slot, note in triggered:
        print(f"== V7 triggered: {slot} contradicts the playbook; regenerated once with the note: {note}")
        _write_slot(subj, slot, a, d, res, rules, extra_notes=[note], cli_notes=False)
    if triggered:
        print(f"V7 triggered {len(triggered)} regeneration(s): {', '.join(s for s, _ in triggered)} "
              f"(run --consistency again to check them)")
    return 0


def _in_folder(subj, a) -> bool:
    """--consistency reads the character's own folder, unless --out names a dry run's or the character
    has no base layouts (its generated sections are only ever in a dry run's folder)."""
    from ..characters.layouts import uses_base
    return not a.out and uses_base(subj.folder)


def dump_yaml(v):
    from ..content_yaml import dump
    return dump(v)


def cmd_claims(a):
    """V6 on a library guide section already in the library (committed, else private)."""
    from ..content_yaml import load
    from ..rules.loader import load_rules
    from . import cards as K
    from . import claims as V6
    from . import pack as P
    from .client import Meta
    rules = load_rules(private=_private_rules(a), campaign=getattr(a, "campaign", None))
    if K.is_spell(a.rules_id):                              # 3c: a spell card: its description and higher line
        pk = P.entry_pack(rules, a.rules_id, "spell-card")
        card = next(c for c in load(K.destination(a.rules_id, pk.shareable, rules, True)).data["spells"]
                    if c.get("rules_id") == a.rules_id)
        blocks = [{"para": card["desc"]}] + ([{"para": f"At higher levels: {card['higher']}"}] if card.get("higher")
                                             else [])
    elif "/" in a.rules_id or K.is_feat(a.rules_id) or ":boon:" in a.rules_id:   # a card: text lines and tip
        pk = P.entry_pack(rules, a.rules_id, "card")
        card = next(c for c in load(K.destination(a.rules_id, pk.shareable, rules, True)).data["features"]
                    if c["rules_id"] == a.rules_id)
        text = card["text"] if isinstance(card["text"], list) else [card["text"]]
        blocks = [{"para": t} for t in text] + ([{"para": f"Tip: {card['tip']}"}] if card.get("tip") else [])
    else:
        pk = P.entry_pack(rules, a.rules_id, "library-guide")
        blocks = load(K.guide_destination(a.rules_id, pk.shareable, True)).data["blocks"]
    client = Client("claude claims", mode=a.mode, cap=a.cap)
    rep, why, _ = V6.run_check(client, pk, blocks)
    if rep is None:
        print(f"no report: {why}")
        return 1
    if why == "sparse":
        print(f"the claim check didn't read the section: {len(rep.claims)} claims, twice")
    lines = V6.section_lines(blocks)
    for c in rep.claims:
        print(f"{c.verdict:<13} {c.location:<6} {c.claim}" + (f"  <- \"{c.quote}\"" if c.quote else ""))
    for m in V6.messages(rep, V6.pack_text(pk)):
        print(f"  {m}")
    print(f"claims: {len(rep.claims)} ({', '.join(f'{v} {sum(c.verdict == v for c in rep.claims)}' for v in ('supported', 'contradicted', 'unsupported'))}); "
          f"{len(lines)} lines, {V6.content_words(blocks)} words; ${client.spent:.4f}")
    print(f"reviewer notes: {rep.reviewer_notes or '(none)'}")
    return 0


def cmd_status(a):
    """The library's texts: current / locked (edited by hand), and prompt drift (information only)."""
    from ..characters.sections import text_hash
    from ..content_yaml import load
    from . import cards as K
    now = K.prompt_version()
    rows = []
    for base, where in ((K.LIBRARY, "library"), (K.private_library(), "private")):
        for f in sorted((base / "features").glob("*.yaml")):
            rows += [(where, c) for c in load(f).data.get("features") or []]
        for f in sorted((base / "guide").glob("*.yaml")):
            rows.append((where, load(f).data))
    drift = 0
    for where, t in rows:
        g = t.get("generated") or {}
        body = {k: v for k, v in t.items() if k not in ("generated", "verified")}
        state = "hand-written" if not g else "locked" if text_hash(body) != g.get("text_sha256") else "generated-current"
        d = bool(g) and g.get("prompt_version") != now
        drift += d
        print(f"{where:<8} {t.get('rules_id')}: {state}" + (f"  prompt drift ({g.get('prompt_version')})" if d else ""))
    print(f"{len(rows)} text(s); {drift} with prompt drift (today: {now}); nothing is regenerated unless asked")
    return 0


def cmd_contract(a):
    """The request contract (contract.py): compare today's request with the recorded one; --record re-records it."""
    from . import contract as T
    from .replay import Store, request_key
    if a.record:
        d = T.record(Client("claude contract", mode="record", cap=a.cap))
        print(f"recorded {d['slot']}: request {d['request_sha256']} ({d['prompt_version']}), outcome {d['outcome']}")
        return 0
    _, req = T.build(Client("claude contract", mode="replay"))
    key, want = request_key(req), T.stored()["request_sha256"]
    print(f"today's request {key}; recorded {want}: " + ("the same" if key == want else "DIFFERENT (prompts changed: "
          "re-record on purpose with --record)") + ("; replay present" if Store().find(want) else "; replay MISSING"))
    return 0 if key == want else 1


def run(fn, a):
    """Run a command; the layer's errors are one scrubbed line and exit 1 (never a traceback with data)."""
    from ..characters.sections import LockedError
    try:
        return fn(a)
    except (CapExceeded, ConsentError, ReplayMissing, NoKeyError, GenerationError, LockedError) as e:
        print(f"error: {scrub(e)}", file=sys.stderr)
        return 1


def cmd_ready(a):
    """3c step 7 (D21): what a character's playbook, sections and non-draft builds wait for. No call."""
    from . import pack as P
    from .readiness import report
    lines, ready = report(P.locate(a.slug, a.characters))
    print("\n".join(lines))
    return 0 if ready else 1


def add_parsers(sub):
    p = sub.add_parser("claude", help="the Claude layer: check | spend | pack | card | library-guide")
    csub = p.add_subparsers(dest="claude_command", required=True)
    q = csub.add_parser("check", help="one tiny live call (key, model, ledger line, cost)")
    _common(q, live_only=True)
    q.set_defaults(func=lambda a: run(cmd_check, a))
    q = csub.add_parser("pack", help="write a grounding pack as JSON (no API call)")
    q.add_argument("subject", help="a character slug or folder, or a rules_id (a card or a library guide section)")
    q.add_argument("--section", action="append", metavar="NAME", help="a slot (slots.yaml), repeatable; default: all T2 slots")
    q.add_argument("--out", metavar="DIR", help="default: .cache/packs/")
    q.add_argument("--characters", action="append", default=[], metavar="DIR")
    q.add_argument("--private", action="append", default=[], metavar="DIR", help="private rules for a rules_id")
    q.add_argument("--count", action="store_true",
                   help="count each layer's tokens with the API's counting endpoint (free; needs the key)")
    q.add_argument("--cap", type=float, default=None, help=argparse.SUPPRESS)
    q.set_defaults(func=lambda a: run(cmd_pack, a))
    q = csub.add_parser("card", help="write one library card from its rules entry (T1)")
    q.add_argument("rules_id", help="a feature or option: <source>:<kind>:<id>/<feature>[/<option>]")
    q.add_argument("--write", action="store_true", help="into the library (default: .cache/generation/cards/)")
    q.add_argument("--private", action="append", default=[], metavar="DIR")
    q.add_argument("--campaign", metavar="DIR", help="a campaign folder (its rules/ layer: a campaign boon's card)")
    from . import notes as _N
    _N.add_arguments(q)
    _common(q)
    q.set_defaults(func=lambda a: run(cmd_card, a))
    q = csub.add_parser("cards", help="write every card a character's draft build is missing (3c)")
    q.add_argument("--missing", required=True, metavar="SLUG|FOLDER|ANSWERS",
                   help="a character (slug or folder) or an answers file: its draft build's 'card missing' placeholders")
    q.add_argument("--write", action="store_true", help="into the libraries (default: .cache/generation/cards/)")
    q.add_argument("--list", action="store_true", help="only list the missing cards (no API call)")
    q.add_argument("--private", action="append", default=[], metavar="DIR")
    q.add_argument("--characters", action="append", default=[], metavar="DIR")
    from . import notes as _N
    _N.add_arguments(q)
    _common(q)
    q.set_defaults(func=lambda a: run(cmd_cards, a))
    q = csub.add_parser("library-guide", help="write one library guide section (a class, subclass or species)")
    q.add_argument("rules_id", help="<source>:<kind>:<id>")
    q.add_argument("--write", action="store_true", help="into the library (default: .cache/generation/guide/)")
    q.add_argument("--private", action="append", default=[], metavar="DIR")
    from . import notes as _N
    _N.add_arguments(q)
    _common(q)
    q.set_defaults(func=lambda a: run(cmd_library_guide, a))
    q = csub.add_parser("playbook", help="write a character's playbook (D16): the decisions its sections follow")
    q.add_argument("slug", help="a character folder or slug")
    q.add_argument("--write", action="store_true", help="into the character folder (default: .cache/generation/<slug>/)")
    q.add_argument("--force", action="store_true", help="also replace a locked (hand-edited) playbook; asks y/N")
    q.add_argument("--effort", choices=("low", "medium", "high"), help="this run's effort (default: generation.yaml)")
    q.add_argument("--approve", action="store_true",
                   help="approve the playbook (the folder's, else the dry run's, or --playbook FILE); no call")
    q.add_argument("--playbook", metavar="FILE", help="with --approve: the playbook file to approve")
    from . import notes as _N
    _N.add_arguments(q)
    q.add_argument("--characters", action="append", default=[], metavar="DIR")
    _common(q)
    q.set_defaults(func=lambda a: run(cmd_playbook, a))
    q = csub.add_parser("guide", help="write a character's guide slots and v2 sections (T2)")
    q.add_argument("slug", help="a character folder or slug")
    q.add_argument("--section", action="append", metavar="SLOT", help="guide.<x> or v2.<x> (repeatable); default: all")
    q.add_argument("--write", action="store_true", help="into the character folder (default: .cache/generation/<slug>/)")
    q.add_argument("--force", action="store_true", help="also replace a locked (hand-edited) section; asks y/N")
    q.add_argument("--effort", choices=("low", "medium", "high"), help="the sections' effort for this run (not V6's)")
    q.add_argument("--consistency", action="store_true", help="only V7, the consistency check of every section")
    q.add_argument("--no-regen", action="store_true", help="with --consistency: report only (no V7-triggered regeneration)")
    g = q.add_mutually_exclusive_group()
    g.add_argument("--playbook", metavar="FILE", help="write from this playbook instead of the folder's (a dry run's)")
    g.add_argument("--no-playbook", action="store_true", help="write without a playbook (tests only)")
    q.add_argument("--out", metavar="DIR", help="a dry run's folder (default: .cache/generation/<slug>/); "
                                                "--consistency reads it")
    q.add_argument("--swap", action="append", metavar="SLOT=FILE",
                   help="a character without base layouts: the approved file a slot stands for (V5 swaps it out)")
    from . import notes as _N
    _N.add_arguments(q)
    q.add_argument("--characters", action="append", default=[], metavar="DIR")
    _common(q)
    q.set_defaults(func=lambda a: run(cmd_guide, a))
    q = csub.add_parser("ready", help="what a character's playbook, sections and non-draft builds wait for "
                                      "(D21; no API call)")
    q.add_argument("slug", help="a character slug or folder")
    q.add_argument("--characters", action="append", default=[], metavar="DIR")
    q.set_defaults(func=lambda a: run(cmd_ready, a))
    q = csub.add_parser("thin", help="the thin-entry report: entries too thin to ground advice on (no API call)")
    q.add_argument("subject", nargs="+", help="a character slug or folder, or rules_ids (an entry: all its parts)")
    q.add_argument("--characters", action="append", default=[], metavar="DIR")
    q.add_argument("--private", action="append", default=[], metavar="DIR")
    q.set_defaults(func=lambda a: run(cmd_thin, a))
    q = csub.add_parser("claims", help="V6, the claim check, on a library guide section or card in the library")
    q.add_argument("rules_id")
    q.add_argument("--private", action="append", default=[], metavar="DIR")
    q.add_argument("--campaign", metavar="DIR", help="a campaign folder (its rules/ layer: a campaign boon's card)")
    _common(q)
    q.set_defaults(func=lambda a: run(cmd_claims, a))
    q = csub.add_parser("status", help="the library's texts: current / locked, and prompt drift")
    q.set_defaults(func=lambda a: run(cmd_status, a))
    q = csub.add_parser("contract", help="today's request for Wren's guide.intro against the recorded one")
    q.add_argument("--record", action="store_true", help="re-record it (one live call; only on purpose)")
    q.add_argument("--cap", type=float, default=None, metavar="USD")
    q.set_defaults(func=lambda a: run(cmd_contract, a))
    q = csub.add_parser("spend", help="ledger totals")
    q.add_argument("--since", metavar="YYYY-MM-DD")
    q.add_argument("--by", choices=("task", "command", "step"))
    q.set_defaults(func=lambda a: run(cmd_spend, a))
