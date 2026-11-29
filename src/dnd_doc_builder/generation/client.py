"""The Claude API client: every call goes through Client.call(), which in order

1. runs the consent guard (consent.check) on what the pack holds, then the fail-closed scan
   (consent.scan): no name withheld for consent anywhere in the request. Either refusal is a
   `refused_by_consent` ledger line and ConsentError, and nothing is sent;
2. replay mode: answers from the replay store (no network, no ledger line, a missing replay is an
   error); live / record mode:
3. checks both caps against the call's worst case (config.worst_case: input tokens from the
   token-counting endpoint, or a conservative offline estimate if that fails, and all of
   max_tokens as output). Over a cap: a `refused_by_cap` ledger line and CapExceeded;
4. calls the API (the `anthropic` SDK is imported here only, in LiveTransport);
5. prices the usage, runs the caller's validator, and writes one ledger line per attempt
   (outcome ok | validation_failed | refusal | max_tokens | error); record mode also saves the
   response (replay.Store).

Modes: `live`, `record`, `replay` ($DND_GEN_MODE, or the command's --mode; default live; the test
suite sets replay). The key never leaves secrets.api_key(): error text is scrubbed.
"""
from __future__ import annotations

import json
import math
import os
import sys
import secrets
from dataclasses import dataclass, field

from . import ledger as L
from .config import Config, cost, load_config, worst_case
from .consent import ConsentError, Holds, check as consent_check, request_parts, scan
from .replay import Store, canonical, request_key
from .secrets import api_key, scrub

MODES = ("live", "record", "replay")


class GenerationError(RuntimeError):
    pass


class CapExceeded(GenerationError):
    pass


@dataclass
class Meta:
    """What a call is for and what its pack holds (written by the pack builder)."""
    task: str                                  # a generation.yaml task
    target: str                                # rules_id, or <slug>:<section>
    holds: Holds = field(default_factory=Holds)
    rules_ids: list = field(default_factory=list)
    shareable: bool = False                    # nothing private in the pack: its replay may be committed
    withheld: list = field(default_factory=list)   # names left out for consent: the scan refuses any hit
    layers: list = field(default_factory=list)     # the pack's layer names, in request order (for messages)


@dataclass
class Result:
    text: str | None
    stop_reason: str | None
    usage: dict
    cost_usd: float
    request_id: str | None
    outcome: str
    messages: list = field(default_factory=list)      # the validator's messages
    response: dict = field(default_factory=dict)
    key: str = ""

    @property
    def thinking_tokens(self) -> int:
        return int(((self.usage or {}).get("output_tokens_details") or {}).get("thinking_tokens") or 0)


def text_of(response: dict) -> str | None:
    for b in response.get("content") or []:
        if b.get("type") == "text":
            return b.get("text")
    return None


def offline_estimate(request: dict) -> int:
    """A conservative input-token estimate when the counting endpoint can't be used: one token per
    3 characters of the canonical request (real text runs nearer 4)."""
    return math.ceil(len(canonical(request)) / 3)


TIMEOUT_S = 1200            # one API call's timeout (seconds)


class LiveTransport:
    def __init__(self, retries: int = 2):
        """retries: the SDK's own retries of connection errors, 429 and 5xx (unbilled: no answer came)."""
        import anthropic                      # the only import of the SDK
        self._c = anthropic.Anthropic(api_key=api_key(), max_retries=retries)

    def count_tokens(self, request: dict) -> int:
        kw = {k: v for k, v in request.items() if k in ("model", "system", "messages", "tools", "output_config", "thinking")
              and v is not None}
        return int(self._c.messages.count_tokens(**kw).input_tokens)

    def create(self, request: dict):
        kw = {k: v for k, v in request.items() if v is not None}
        # 3c: an explicit timeout. Without one the SDK refuses a non-streaming call whose max_tokens could
        # take over 10 minutes (the playbook's 32000). Not part of the request, so no replay key changes.
        msg = self._c.messages.create(**kw, timeout=TIMEOUT_S)
        return msg.to_dict(), getattr(msg, "_request_id", None)


class Client:
    def __init__(self, command: str, mode: str | None = None, cap: float | None = None, config: Config | None = None,
                 store: Store | None = None, transport=None, consents=None, ledger_path=None):
        self.cfg = config or load_config()
        self.command = command
        self.mode = mode or os.environ.get("DND_GEN_MODE") or "live"
        if self.mode not in MODES:
            raise GenerationError(f"mode {self.mode!r}: one of {', '.join(MODES)}")
        top = self.cfg.caps.command_usd
        if cap is not None and cap > top:
            raise GenerationError(f"--cap {cap} is over the per-command cap of {top} in generation.yaml; it can only lower it")
        self.cap = top if cap is None else cap
        self.store = store or Store()
        self._transport = transport
        self.consents = consents
        self.ledger_path = ledger_path
        self.spent = 0.0
        self.run = secrets.token_hex(4)          # this run's id on its ledger lines
        self._budget_checked = False             # 3c: the phase budget, printed before the run's first call
        self.effort = {}                          # {task: effort}: a run's override (claude guide --effort)

    # ---- requests
    def request(self, task: str, system, messages, schema: dict | None = None) -> dict:
        t = self.cfg.task(task)
        oc = {"effort": self.effort.get(task, t.effort)}
        if schema is not None:
            oc["format"] = {"type": "json_schema", "schema": schema}
        return {"model": t.model, "max_tokens": t.max_tokens, "system": system, "messages": messages,
                "output_config": oc, "thinking": {"type": t.thinking}}

    def transport(self):
        if self._transport is None:
            self._transport = LiveTransport()
        return self._transport

    # ---- the call
    def _guard(self, request: dict, meta: Meta):
        consent_check(meta.holds, self.consents)
        from ..importer.gate import check_documents     # 3c, D17: a PDF page goes only with the gate's receipt
        check_documents(request)
        hits = scan(request_parts(request, meta.layers), meta.withheld)
        if hits:
            where = "; ".join(f"{h.layer} layer, line {h.line}, column {h.column} ({h.name!r})" for h in hits[:5])
            more = f" and {len(hits) - 5} more" if len(hits) > 5 else ""
            raise ConsentError(f"consent scan: a name left out for consent is still in the request: {where}{more} "
                               f"(nothing was sent)")

    def count_layers(self, request: dict, meta: Meta) -> list[tuple[str, int]]:
        """Real input tokens per layer (the token-counting endpoint, free; no ledger line): the
        request counted with its first 1, 2, ... system blocks, then whole. Same guards as a call."""
        self._guard(request, meta)
        tr = self.transport()
        system = request["system"]
        names = list(meta.layers) or [f"system[{i}]" for i in range(len(system))] + ["section"]
        stub = [{"role": "user", "content": "."}]
        counts = [tr.count_tokens(dict(request, system=system[:i], messages=stub)) for i in range(1, len(system) + 1)]
        counts.append(tr.count_tokens(request))
        base = tr.count_tokens(dict(request, system=[{"type": "text", "text": "."}], messages=stub))
        out, prev = [], base
        for name, n in zip(names, counts):
            out.append((name, n - prev))
            prev = n
        return out

    def call(self, request: dict, meta: Meta, attempt: int = 1, validate=None) -> Result:
        model = request["model"]
        try:
            self._guard(request, meta)
        except ConsentError:
            self._log(meta, model, attempt, "refused_by_consent", None, {}, 0.0)
            raise
        key = request_key(request)
        prices = self.cfg.price(model)
        ttl = self.cfg.cache_ttl
        if self.mode == "replay":
            data = self.store.load(key)
            return self._finish(data["response"], None, key, meta, attempt, validate, prices, ttl, log=False)
        # caps, against the worst case of this call
        tr = self.transport()
        try:
            n_in = tr.count_tokens(request)
        except Exception:                                   # counting failed: estimate, high
            n_in = offline_estimate(request)
        worst = worst_case(n_in, request["max_tokens"], prices, ttl)
        phase_spent = L.phase_total(self.cfg.phase, self.cfg.caps.phase_start, self.ledger_path)
        why = None
        if not self._budget_checked:
            self._budget_checked = True
            left = self.cfg.caps.phase_usd - phase_spent
            floor = self.cfg.caps.run_floor_usd
            print(f"phase {self.cfg.phase} budget: ${left:.2f} left of ${self.cfg.caps.phase_usd:.2f}; this run may spend "
                  f"up to ${self.cap:.2f}", file=sys.stderr)
            if left - self.cap < floor:
                why = (f"run floor: this run's worst case (its cap, ${self.cap:.2f}) would leave ${left - self.cap:.2f} "
                       f"of phase {self.cfg.phase}'s ${self.cfg.caps.phase_usd:.2f}, under ${floor:.2f}: stopped before "
                       f"it started (tell the owner)")
        if why:
            pass
        elif self.spent + worst > self.cap:
            why = (f"per-command cap: spent ${self.spent:.4f} in this command + worst case ${worst:.4f} "
                   f"({n_in} input tokens, {request['max_tokens']} max_tokens) > ${self.cap:.2f}")
        elif phase_spent + worst > self.cfg.caps.phase_usd:
            why = (f"phase cap: ${phase_spent:.4f} spent in phase {self.cfg.phase} + worst case ${worst:.4f} "
                   f"> ${self.cfg.caps.phase_usd:.2f}")
        if why:
            self._log(meta, model, attempt, "refused_by_cap", None, {}, 0.0)
            raise CapExceeded(f"refused, nothing sent: {why}")
        try:
            response, request_id = tr.create(request)
        except Exception as e:
            self._log(meta, model, attempt, "error", None, {}, 0.0)
            raise GenerationError(f"API call failed ({type(e).__name__}): {scrub(e)}") from None
        if self.mode == "record":
            self.store.save(key, model, response, meta.rules_ids, meta.shareable)
        return self._finish(response, request_id, key, meta, attempt, validate, prices, ttl, log=True)

    def _finish(self, response, request_id, key, meta, attempt, validate, prices, ttl, log) -> Result:
        usage = response.get("usage") or {}
        usd = cost(usage, prices, ttl)
        stop = response.get("stop_reason")
        text = text_of(response)
        outcome = {"refusal": "refusal", "max_tokens": "max_tokens"}.get(stop, "ok")
        msgs = []
        if outcome == "ok" and validate is not None:
            msgs = list(validate(text) or [])
            if any(getattr(m, "level", "error") == "error" for m in msgs):     # warnings don't fail
                outcome = "validation_failed"
        r = Result(text, stop, usage, usd if log else 0.0, request_id, outcome, msgs, response, key)
        if log:
            self.spent = round(self.spent + usd, 6)
            self._log(meta, response.get("model") or "", attempt, outcome, request_id, usage, usd)
        return r

    def _log(self, meta, model, attempt, outcome, request_id, usage, usd):
        L.append(L.line(phase=self.cfg.phase, run=self.run, command=self.command, task=meta.task, target=meta.target, model=model,
                        mode=self.mode, attempt=attempt, outcome=outcome, request_id=request_id,
                        **{t: usage.get(t) for t in L.TOKENS},
                        thinking_tokens=(usage.get("output_tokens_details") or {}).get("thinking_tokens"),
                        cost_usd=usd), self.ledger_path)


def parse_json(text):
    """The structured output's JSON, or None."""
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None
