"""`dnd-doc-builder claude ...`: the Claude layer's commands (Phase 3b).

  claude check                       one tiny live call: the key, the model, a ledger line, the cost arithmetic
  claude spend [--since DATE] [--by task|command|step]   totals from the ledger
  claude pack <slug | folder | rules_id> [--section NAME] [--out DIR]
                                     the grounding pack as JSON (no API call), with a token estimate per layer
"""
from __future__ import annotations

import json
import sys

from . import ledger as L
from .client import CapExceeded, Client, GenerationError, Meta
from .config import cost, load_config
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
    worst = max((x for x in L.totals(lines, "command")), key=lambda g: g["cost_usd"], default=None)
    if worst:
        print(f"largest command: {worst['group']} ${worst['cost_usd']:.4f} (cap ${cfg.caps.command_usd:.2f})")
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
    for pk in packs:
        path = P.write(pk, out)
        est = ", ".join(f"{l.name} ~{l.tokens}" for l in pk.layers)
        print(f"{path}: {est} tokens (estimate); {len(pk.rules_ids)} rules entries; "
              f"{'shareable' if pk.shareable else 'private'}"
              + (f"; {pk.dropped} item(s) left out for consent" if pk.dropped else ""))
    return 0


def run(fn, a):
    """Run a command; the layer's errors are one scrubbed line and exit 1 (never a traceback with data)."""
    try:
        return fn(a)
    except (CapExceeded, ConsentError, ReplayMissing, NoKeyError, GenerationError) as e:
        print(f"error: {scrub(e)}", file=sys.stderr)
        return 1


def add_parsers(sub):
    p = sub.add_parser("claude", help="the Claude layer: check | spend | pack")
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
    q.set_defaults(func=lambda a: run(cmd_pack, a))
    q = csub.add_parser("spend", help="ledger totals")
    q.add_argument("--since", metavar="YYYY-MM-DD")
    q.add_argument("--by", choices=("task", "command", "step"))
    q.set_defaults(func=lambda a: run(cmd_spend, a))
