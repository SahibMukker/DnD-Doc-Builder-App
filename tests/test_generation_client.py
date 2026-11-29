"""Phase 3b step 1: the Claude client: cost arithmetic, both caps, --cap, the consent guard,
record / replay, the key never written anywhere, and the network guard. A fake transport stands in
for the API; nothing here touches the network (conftest blocks it)."""
from __future__ import annotations

import json

import pytest

from conftest import BLOCKED
from dnd_doc_builder.cli import main
from dnd_doc_builder.content_yaml import dump
from dnd_doc_builder.generation import ledger as L
from dnd_doc_builder.generation.client import CapExceeded, Client, GenerationError, LiveTransport, Meta
from dnd_doc_builder.generation.config import cost, load_config, worst_case
from dnd_doc_builder.generation.consent import ConsentError, Holds, check
from dnd_doc_builder.generation.replay import ReplayMissing, Store, request_key

CFG = load_config()
P = CFG.price("claude-sonnet-5-5")
PLANTED = "sk-ant-api03-PLANTEDtestKEYnotREAL0123456789abcdefXYZ"


def usage(i=1000, w=2000, r=3000, o=400, thinking=100, split=None):
    u = {"input_tokens": i, "cache_creation_input_tokens": w, "cache_read_input_tokens": r, "output_tokens": o,
         "output_tokens_details": {"thinking_tokens": thinking}}
    if split:
        u["cache_creation"] = split
    return u


class Fake:
    """count_tokens / create like LiveTransport, from canned values; records what it was sent."""
    def __init__(self, n_in=1000, use=None, stop="end_turn", text='{"ok": true}', fail=None):
        self.n_in, self.use, self.stop, self.text, self.fail = n_in, use or usage(), stop, text, fail
        self.sent = []

    def count_tokens(self, request):
        return self.n_in

    def create(self, request):
        self.sent.append(request)
        if self.fail:
            raise RuntimeError(self.fail)
        return ({"id": "msg_1", "model": request["model"], "stop_reason": self.stop, "usage": self.use,
                 "content": [{"type": "text", "text": self.text}]}, "req_fake")


@pytest.fixture
def ledger(tmp_path):
    return tmp_path / "ledger.jsonl"


def client(ledger, tmp_path, transport=None, mode="live", **kw):
    return Client("test", mode=mode, config=CFG, ledger_path=ledger, transport=transport or Fake(),
                  store=Store(tmp_path / "committed", tmp_path / "private"), **kw)


def req(c, text="hello"):
    return c.request("card", [{"type": "text", "text": "system"}], [{"role": "user", "content": text}])


# ---------------------------------------------------------------- config and arithmetic
def test_the_price_table_has_its_date_and_source():
    assert (P.input, P.output, P.cache_write_5m, P.cache_write_1h, P.cache_read) == (2.0, 10.0, 2.5, 4.0, 0.1)
    assert P.date == "2026-11-25" and P.source.startswith("https://platform.claude.com/")
    assert (CFG.caps.phase_usd, CFG.caps.command_usd, CFG.caps.run_floor_usd) == (25, 2, 1)   # 3c: $25 (2026-11-29)
    assert CFG.phase == "3c" and CFG.caps.phase_start == "2026-11-25"
    assert (CFG.task("import").effort, CFG.task("import").model) == ("medium", "claude-sonnet-5-5")
    assert {t: CFG.task(t).retries for t in CFG.tasks} == {t: 0 if t in ("claim-check", "consistency") else 1 for t in CFG.tasks}


def test_cost_with_all_four_token_kinds():
    # 1000 × 2 + 2000 × 2.5 + 3000 × 0.1 + 400 × 10 = 2000 + 5000 + 300 + 4000 = 11300 per M
    assert cost(usage(), P) == pytest.approx(0.0113)
    # the TTL breakdown: 500 at the 5 min price, 1500 at the 1 h price
    split = {"ephemeral_5m_input_tokens": 500, "ephemeral_1h_input_tokens": 1500}
    assert cost(usage(split=split), P) == pytest.approx((2000 + 500 * 2.5 + 1500 * 4 + 300 + 4000) / 1e6)
    assert cost(usage(), P, ttl="1h") == pytest.approx((2000 + 2000 * 4 + 300 + 4000) / 1e6)
    assert cost({}, P) == 0


def test_worst_case_uses_the_dearer_input_price_and_all_of_max_tokens():
    assert worst_case(10_000, 6000, P) == pytest.approx((10_000 * 2.5 + 6000 * 10) / 1e6)
    assert worst_case(10_000, 6000, P, ttl="1h") == pytest.approx((10_000 * 4 + 6000 * 10) / 1e6)


# ---------------------------------------------------------------- caps
def test_the_command_cap_refuses_before_sending(ledger, tmp_path):
    fake = Fake(use=usage(i=10, w=0, r=0, o=10))
    c = client(ledger, tmp_path, fake, cap=0.1)
    worst = worst_case(1000, CFG.task("card").max_tokens, P)           # 0.0625
    c.call(req(c), Meta("card", "x"))                                   # spent 0.00012
    assert c.spent + worst <= 0.1
    c.spent = 0.05                                                      # as if earlier calls cost that
    with pytest.raises(CapExceeded, match=r"per-command cap: spent \$0.0500 .* \+ worst case \$0.0625 .* > \$0.10"):
        c.call(req(c, "again"), Meta("card", "y"))
    assert len(fake.sent) == 1                                          # the refused call never went out
    assert [x["outcome"] for x in L.read(ledger)] == ["ok", "refused_by_cap"]
    assert L.read(ledger)[-1]["cost_usd"] == 0


def _spent(ledger, usd):
    ph, start = CFG.phase, CFG.caps.phase_start                        # the current phase (generation.yaml)
    L.append(L.line(phase=ph, command="earlier", task="card", target="x", model="m", mode="live", attempt=1,
                    outcome="ok", cost_usd=usd, time=f"{start}T10:00:00+00:00"), ledger)
    L.append(L.line(phase="3a", command="older", task="card", target="x", model="m", mode="live", attempt=1,
                    outcome="ok", cost_usd=100.0, time="2026-11-20T10:00:00+00:00"), ledger)    # another phase


def test_the_phase_cap_counts_the_ledger(ledger, tmp_path):
    """The run floor stops a run that could cross the phase cap before it starts; the per-call phase cap still
    holds when another command spends in the meantime."""
    _spent(ledger, 20.0)                                               # $5 left: the run starts
    fake = Fake()
    c = client(ledger, tmp_path, fake)
    c.call(req(c), Meta("card", "x"))
    L.append(L.line(phase=CFG.phase, command="elsewhere", task="card", target="x", model="m", mode="live", attempt=1,
                    outcome="ok", cost_usd=4.97, time=f"{CFG.caps.phase_start}T11:00:00+00:00"), ledger)
    with pytest.raises(CapExceeded, match=rf"phase cap: \$24.9[0-9]+ spent in phase {CFG.phase} \+ worst case \$0.0625 > \$25.00"):
        c.call(req(c, "again"), Meta("card", "y"))
    assert len(fake.sent) == 1


def test_a_run_whose_worst_case_would_leave_under_the_floor_never_starts(ledger, tmp_path, capsys):
    """3c: the phase budget is printed before a run's first call; a run whose cap would leave under $1 stops."""
    _spent(ledger, 22.10)                                              # $2.90 left: a $2 run would leave $0.90
    fake = Fake()
    c = client(ledger, tmp_path, fake)
    with pytest.raises(CapExceeded, match=r"run floor: this run's worst case \(its cap, \$2.00\) would leave \$0.90 .* under \$1.00"):
        c.call(req(c), Meta("card", "x"))
    assert fake.sent == [] and "budget: $2.90 left of $25.00; this run may spend up to $2.00" in capsys.readouterr().err
    c2 = client(ledger, tmp_path, fake, cap=1.5)                       # a lower cap leaves $1.40: it runs
    c2.call(req(c2), Meta("card", "x"))
    assert len(fake.sent) == 1
    c2.call(req(c2, "again"), Meta("card", "y"))                       # printed and checked once per run
    assert capsys.readouterr().err.count("budget:") == 1


def test_cap_can_lower_but_not_raise(ledger, tmp_path):
    assert client(ledger, tmp_path, cap=0.5).cap == 0.5
    with pytest.raises(GenerationError, match="can only lower it"):
        client(ledger, tmp_path, cap=2.5)


def test_claude_check_refuses_a_raised_cap(capsys):
    assert main(["claude", "check", "--cap", "5"]) == 1
    assert "can only lower it" in capsys.readouterr().err


# ---------------------------------------------------------------- the consent guard
def register(tmp_path, characters=None, campaigns=None):
    p = tmp_path / "consents.yaml"
    p.write_text(dump({"characters": characters or {}, "campaigns": campaigns or {}}), encoding="utf-8")
    return p


OK = {"by": "Someone", "date": "2026-11-22", "scope": ["private", "api"]}


def test_consent_missing_register(tmp_path):
    with pytest.raises(ConsentError, match="no consent register"):
        check(Holds(characters=[("someone", False)]), tmp_path / "nope.yaml")


def test_consent_unlisted_and_not_for_the_api(tmp_path):
    p = register(tmp_path, {"listed": OK, "local": {**OK, "scope": ["private"]}}, {"camp": OK})
    with pytest.raises(ConsentError, match="character 'other' isn't in the consent register"):
        check(Holds(characters=[("other", False)]), p)
    with pytest.raises(ConsentError, match=r"character 'local' is listed without `api` \(scope: private\)"):
        check(Holds(characters=[("local", False)]), p)
    with pytest.raises(ConsentError, match="campaign 'gone' isn't in the consent register"):
        check(Holds(characters=[("listed", False)], campaigns=[("gone", False)]), p)


def test_consent_listed_passes_and_fixtures_need_nothing(tmp_path):
    p = register(tmp_path, {"listed": OK}, {"camp": OK})
    check(Holds(characters=[("listed", False)], campaigns=[("camp", False)]), p)
    check(Holds(characters=[("wren-example", True)], campaigns=[("hollow", True)]), tmp_path / "no-register.yaml")
    check(Holds(), tmp_path / "no-register.yaml")                       # rules entries only


def test_the_client_runs_the_guard_before_anything(ledger, tmp_path):
    fake = Fake()
    c = client(ledger, tmp_path, fake, consents=tmp_path / "none.yaml")
    with pytest.raises(ConsentError):
        c.call(req(c), Meta("card", "x", holds=Holds(characters=[("someone", False)])))
    (line,) = L.read(ledger)                                     # one refusal line, nothing sent, nothing spent
    assert fake.sent == [] and line["outcome"] == "refused_by_consent" and line["cost_usd"] == 0
    assert not line["input_tokens"] and line["request_id"] is None


# ---------------------------------------------------------------- record / replay
def test_record_then_replay(ledger, tmp_path):
    rec = client(ledger, tmp_path, Fake(text='{"blocks": []}'), mode="record")
    r1 = rec.call(req(rec), Meta("card", "srd-5.2.1:class:ranger/favored-enemy",
                                 rules_ids=["srd-5.2.1:class:ranger/favored-enemy"], shareable=True))
    key = request_key(req(rec))
    saved = tmp_path / "committed" / f"{key}.json"                    # shareable: the committed store
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert set(data) == {"key", "model", "date", "rules_ids", "response"}
    assert "hello" not in saved.read_text(encoding="utf-8") and "system" not in json.dumps(data["response"])
    # replay: no transport, no ledger line, the same text
    rep = client(ledger, tmp_path, transport=object(), mode="replay")
    r2 = rep.call(req(rep), Meta("card", "x"))
    assert (r2.text, r2.outcome) == (r1.text, "ok") and len(L.read(ledger)) == 1
    # a private pack's replay goes to the private store
    rec.call(req(rec, "private"), Meta("guide-section", "x", shareable=False))
    assert (tmp_path / "private" / f"{request_key(req(rec, 'private'))}.json").is_file()


def test_a_replay_miss_is_an_error_naming_the_key(ledger, tmp_path):
    c = client(ledger, tmp_path, transport=object(), mode="replay")
    with pytest.raises(ReplayMissing, match=request_key(req(c, "never recorded"))):
        c.call(req(c, "never recorded"), Meta("card", "x"))


def test_the_key_covers_effort_schema_and_thinking(ledger, tmp_path):
    c = client(ledger, tmp_path)
    a = req(c)
    assert request_key(a) != request_key({**a, "output_config": {"effort": "high"}})
    assert request_key(a) != request_key({**a, "thinking": {"type": "between_tools"}})
    assert request_key(a) != request_key({**a, "output_config": {**a["output_config"], "format": {"type": "json_schema",
                                                                                                  "schema": {}}}})


# ---------------------------------------------------------------- outcomes and the ledger
@pytest.mark.parametrize("stop, outcome", [("end_turn", "ok"), ("refusal", "refusal"), ("max_tokens", "max_tokens")])
def test_stop_reasons_and_validation(ledger, tmp_path, stop, outcome):
    c = client(ledger, tmp_path, Fake(stop=stop))
    r = c.call(req(c), Meta("card", "x"), validate=lambda text: ["V4: too long"])
    assert r.outcome == (outcome if stop != "end_turn" else "validation_failed")
    line = L.read(ledger)[-1]
    assert line["outcome"] == r.outcome and line["cost_usd"] == pytest.approx(cost(usage(), P))   # billed anyway
    assert (line["input_tokens"], line["output_tokens"], line["thinking_tokens"]) == (1000, 400, 100)


def test_a_ledger_line_takes_no_text():
    with pytest.raises(ValueError, match="unknown fields"):
        L.line(outcome="ok", prompt="anything")


def test_spend_totals(ledger, tmp_path):
    c = client(ledger, tmp_path)
    c.call(req(c, "a"), Meta("card", "x"))
    c.call(req(c, "b"), Meta("guide-section", "y"))
    t = {g["group"]: g for g in L.totals(L.read(ledger), "task")}
    assert t["card"]["calls"] == 1 and t["card"]["cache_hit_rate"] == pytest.approx(3000 / 6000)
    assert sum(g["cost_usd"] for g in t.values()) == pytest.approx(2 * 0.0113)


# ---------------------------------------------------------------- the key
def test_the_key_never_reaches_a_ledger_line_a_replay_or_an_error(ledger, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", PLANTED)
    rec = client(ledger, tmp_path, Fake(), mode="record")
    rec.call(req(rec), Meta("card", "x", shareable=True))
    bad = client(ledger, tmp_path, Fake(fail=f"401 invalid x-api-key {PLANTED}"), mode="record")
    with pytest.raises(GenerationError) as err:
        bad.call(req(bad, "boom"), Meta("card", "x"))
    assert PLANTED not in str(err.value) and "[key]" in str(err.value)
    written = ledger.read_text(encoding="utf-8") + "".join(p.read_text(encoding="utf-8")
                                                           for p in tmp_path.rglob("*.json"))
    assert PLANTED not in written and PLANTED[10:30] not in written


# ---------------------------------------------------------------- the network guard
@pytest.mark.slow          # importing the anthropic SDK takes ~4 s; the guard itself is on in every run
def test_a_live_call_in_the_default_suite_fails_loudly(ledger, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", PLANTED)
    before = len(BLOCKED)
    c = client(ledger, tmp_path, LiveTransport(retries=0))
    with pytest.raises(GenerationError, match="API call failed"):
        c.call(req(c), Meta("card", "x"))
    assert len(BLOCKED) > before                                        # the guard refused the socket
    assert [x["outcome"] for x in L.read(ledger)] == ["error"]


def test_the_guard_refuses_outbound_sockets_and_dns_lookups():
    import socket
    with pytest.raises(socket.gaierror, match="network blocked"):
        socket.create_connection(("api.anthropic.com", 443), timeout=1)
    s = socket.socket()
    try:
        with pytest.raises(ConnectionRefusedError, match="network blocked"):
            s.connect(("160.79.104.10", 443))
    finally:
        s.close()


# ---------------------------------------------------------------- thinking is part of output_tokens
def test_thinking_tokens_are_information_only():
    """The API counts thinking inside output_tokens; cost_usd uses output_tokens alone, so the same
    output with more or less of it thinking costs the same."""
    assert cost(usage(o=400, thinking=0), P) == cost(usage(o=400, thinking=399), P) == pytest.approx(0.0113)
    assert cost(usage(o=800, thinking=399), P) == pytest.approx(0.0113 + 400 * 10 / 1e6)


def test_the_ledger_prices_output_tokens_and_records_thinking_apart(ledger, tmp_path):
    c = client(ledger, tmp_path, Fake(use=usage(i=0, w=0, r=0, o=1000, thinking=900)))
    c.call(req(c), Meta("card", "x"))
    line = L.read(ledger)[-1]
    assert (line["output_tokens"], line["thinking_tokens"]) == (1000, 900)
    assert line["cost_usd"] == pytest.approx(1000 * 10 / 1e6)          # not (1000 + 900) × $10/M
