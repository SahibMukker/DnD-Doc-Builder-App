"""The request contract: one small, deliberate check that today's prompts still build the request
they built when it was last recorded. Library texts are checked against the request they stored
(generated.request_sha256), so a prompt change fails none of them; this one test is what notices
the change. It builds the request for Wren's first guide section (guide.intro) and compares its
key with tests/fixtures/contract/wren-guide-intro.json, whose replay is committed.

Re-record it only on purpose, after a prompt change you mean: `dnd-doc-builder claude contract --record`
(one live call)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
from pathlib import Path

from ..paths import REPO_DIR

FIXTURES = REPO_DIR / "tests" / "fixtures"
CONTRACT = FIXTURES / "contract" / "wren-guide-intro.json"
SLOT = "guide.intro"


def wren(dst: Path):
    """The invented Wren at level 5, built from her answers file into `dst` (a pack.Subject)."""
    from ..cli import main
    from . import pack as P
    with contextlib.redirect_stdout(io.StringIO()):
        assert main(["characters", "new", "wren-example", "--answers", str(FIXTURES / "answers" / "wren-level5.yaml"),
                     "--out", str(dst), "--private", str(FIXTURES / "rules"),
                     "--campaigns", str(FIXTURES / "campaigns")]) == 0
    return P.Subject("wren-example", dst / "wren-example", True, [FIXTURES / "library"], [FIXTURES / "campaigns"],
                     [FIXTURES / "rules"])


def build(client):
    """(pack, request) for Wren's guide.intro, as today's prompts build it."""
    from . import pack as P
    from .run import request_for
    with tempfile.TemporaryDirectory() as d:
        pk = P.character_pack(wren(Path(d)), SLOT)
    return pk, request_for(client, pk)


def stored() -> dict:
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def record(client) -> dict:
    """One live call (record mode): the replay, and the contract file with its key."""
    from .replay import request_key
    pk, req = build(client)
    r = client.call(req, pk.meta())
    data = {"slot": SLOT, "request_sha256": request_key(req), "prompt_version": _pv(), "outcome": r.outcome}
    CONTRACT.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    return data


def _pv():
    from .cards import prompt_version
    return prompt_version()
