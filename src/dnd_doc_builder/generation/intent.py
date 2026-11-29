"""The intent check (3c): one call that reads a playbook against the player's intent (`play_intent`:
its text and `avoid` list) and lists every playbook line that contradicts it, and (3c step 8, the
playbook's self-check) every pair of its own lines a player can't both follow (the combat mode's default
against `hold_back` against the Concentration plan). Like V7 (consistency.py), each finding's quotes are
checked: its sentence must be the named field's text, and its intent item words of the intent text or
one avoid item, or its other sentence the other field's text.

A verified finding regenerates the playbook once (`claude playbook`), with a note quoting the intent
item and the field, or both fields of a self-contradiction. A finding against the intent whose field's
own reason quotes the intent (it says why a rule forces the difference) is reported, not regenerated: the
playbook already explains itself. A self-contradiction is never explained away. Whatever is left after
the regeneration goes to the report.

The request has the playbook pack's system layers (layers 1-3, without the task layer) and one user
message: intent.md, the intent and the playbook as numbered lines. Ledgered as task `intent-check`
(its settings: task `consistency` in generation.yaml).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from .schema import _inline

HERE = Path(__file__).resolve().parent
TASK = HERE / "intent.md"
LABEL = re.compile(r"^(?:text|must_use|avoid):\s*")    # the intent lines' labels (intent_lines)
QUOTE_WORDS = 6             # a reason "quotes the intent" when it holds this many consecutive intent words


class IntentFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    playbook_field: str
    sentence: str
    intent_item: str             # "" for a self-contradiction
    why: str
    other_field: str = ""        # 3c step 8: a self-contradiction's other playbook line (else "")
    other_sentence: str = ""

    @property
    def is_self(self) -> bool:
        return bool(self.other_field.strip())


class IntentReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    findings: list[IntentFinding]
    reviewer_notes: str


SCHEMA = _inline(IntentReport.model_json_schema())
_item = SCHEMA["properties"]["findings"]["items"]
_item["required"] = list(_item["properties"])          # strict output: every key, "" when it doesn't apply
for _k in ("other_field", "other_sentence"):
    _item["properties"][_k].pop("default", None)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).replace("’", "'").replace("*", "")).strip().lower()


def intent_lines(intent) -> list[str]:
    lines = [f"text: {intent.text}"]
    lines += [f"must_use: {x}" for x in intent.must_use]
    lines += [f"avoid: {x}" for x in intent.avoid]
    return lines


def request(client, pack, intent, body) -> dict:
    from ..characters.playbook import lines
    parts = [TASK.read_text(encoding="utf-8").strip(),
             "# The player's intent\n" + "\n".join(intent_lines(intent)),
             "# The playbook (field: text)\n" + "\n".join(f"{f}: {t}" for f, t in lines(body))]
    return client.request("consistency", pack.system(client.cfg.cache_ttl, task=False),
                          [{"role": "user", "content": "\n\n".join(parts) + "\n"}], SCHEMA)


def parse(text):
    try:
        return IntentReport.model_validate(json.loads(text or "")), None
    except (ValueError, ValidationError) as e:
        return None, type(e).__name__


@dataclass
class Checked:
    finding: IntentFinding
    verified: bool              # the sentence is the field's text, the item is the intent's words
    explained: bool             # the field's reason quotes the intent (reported, not regenerated)


def quotes_intent(reason: str, intent) -> bool:
    """Whether `reason` holds QUOTE_WORDS consecutive words of the intent text, or a whole avoid item."""
    r = _norm(reason)
    if any(_norm(a) in r for a in intent.avoid):
        return True
    words = _norm(intent.text).split()
    return any(" ".join(words[i:i + QUOTE_WORDS]) in r for i in range(max(0, len(words) - QUOTE_WORDS + 1)))


def reason_field(field: str) -> str:
    """The reason that goes with a field: `position.decision` -> `position.reason`,
    `healing_order[1].step` -> `healing_order[1].reason`."""
    return re.sub(r"\.[a-z_]+$", ".reason", field)


def verify(rep: IntentReport, intent, body) -> list[Checked]:
    from ..characters.playbook import lines
    fields = dict(lines(body))
    norm_fields = {f: _norm(t) for f, t in fields.items()}
    whole = _norm(" ".join([intent.text, *intent.avoid, *intent.must_use]))
    from .consistency import NOT_REAL
    out = []
    for f in [x for x in rep.findings if x.sentence.strip() and not NOT_REAL.search(x.why)]:
        here = _norm(f.sentence)[:80] in norm_fields.get(f.playbook_field, "")
        if f.is_self:                                        # the playbook against itself: both lines quoted
            there = (bool(f.other_sentence.strip()) and f.other_field != f.playbook_field
                     and _norm(f.other_sentence)[:80] in norm_fields.get(f.other_field, ""))
            out.append(Checked(f, here and there, False))
            continue
        item = LABEL.sub("", _norm(f.intent_item))         # the model may copy the line's label ("avoid: ...")
        ok = here and bool(item.strip()) and item[:80] in whole
        explained = quotes_intent(fields.get(reason_field(f.playbook_field), ""), intent)
        out.append(Checked(f, ok, explained))
    return out


def note(checked) -> str | None:
    """The regeneration's note: every verified, unexplained finding, the intent item quoted."""
    parts = []
    for c in checked:
        if not c.verified or c.explained:
            continue
        f = c.finding
        if f.is_self:
            part = (f"Playbook `{f.playbook_field}` said \"{f.sentence}\" and `{f.other_field}` said "
                    f"\"{f.other_sentence}\": a player can't follow both ({f.why.rstrip('.')}). Make them one decision, "
                    f"with the same trigger in both fields.")
        else:
            part = (f"The player's intent says \"{f.intent_item}\". Playbook `{f.playbook_field}` said \"{f.sentence}\", "
                    f"which contradicts it: follow the intent.")
        if part not in parts:
            parts.append(part)
    return " ".join(parts) or None


def check(client, subject, body):
    """(checked findings, report or None, why): the intent check of `body` (a playbook body) for the
    character. Nothing to check without a play_intent."""
    from . import pack as P
    from ..characters.models import CharacterFile
    c = P._load(subject)[1]
    intent = c.play_intent if isinstance(c, CharacterFile) else None
    if intent is None:
        return [], None, "no play_intent"
    pk = P.character_pack(subject, "playbook")
    meta = pk.meta(task=False)
    meta.task = "intent-check"
    r = client.call(request(client, pk, intent, body), meta)
    rep, why = parse(r.text)
    if rep is None:
        return [], None, why or r.outcome
    return verify(rep, intent, body), rep, None


def lines(checked, rep) -> list[str]:
    out = []
    for i, c in enumerate(checked, 1):
        f = c.finding
        tag = "" if c.verified else "  (a quote isn't where it says: check by hand)"
        tag += "  (its reason quotes the intent: reported only)" if c.explained else ""
        out += [f"{i}. {f.playbook_field}: {f.why}{tag}", f"   playbook: \"{f.sentence}\""]
        out += ([f"   against {f.other_field}: \"{f.other_sentence}\""] if f.is_self
                else [f"   intent: \"{f.intent_item}\""])
    out.append(f"intent check: {len(checked)} finding(s)" + (f"; reviewer notes: {rep.reviewer_notes}"
                                                            if rep and rep.reviewer_notes else ""))
    return out
