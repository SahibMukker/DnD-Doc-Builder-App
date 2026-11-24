"""Record / replay of API calls.

The key is the sha256 of the canonical request: canonical JSON (sorted keys, no spaces) of the
fields that decide the answer: model, max_tokens, system, messages, tools, output_config (the
schema and effort) and thinking. A replay file `<key>.json` holds the key, the model, the date, the
rules_ids in the pack and the response as JSON, **never the request text** (nor the key).

Where replays live:
  tests/replays/    committed: only calls whose pack holds nothing private (SRD and fixture rules,
                    the invented Wren); recorded there automatically for such packs
  .cache/replays/   everything else (gitignored)
Replay mode looks in both. A missing replay is an error naming the key, never a silent live call.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

from ..paths import REPO_DIR

COMMITTED = REPO_DIR / "tests" / "replays"
PRIVATE = REPO_DIR / ".cache" / "replays"
KEY_FIELDS = ("model", "max_tokens", "system", "messages", "tools", "output_config", "thinking")


class ReplayMissing(RuntimeError):
    pass


def canonical(request: dict) -> str:
    return json.dumps({k: request.get(k) for k in KEY_FIELDS}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def request_key(request: dict) -> str:
    return hashlib.sha256(canonical(request).encode("utf-8")).hexdigest()


class Store:
    def __init__(self, committed=COMMITTED, private=PRIVATE):
        self.committed, self.private = Path(committed), Path(private)

    def find(self, key) -> Path | None:
        for d in (self.committed, self.private):
            p = d / f"{key}.json"
            if p.is_file():
                return p
        return None

    def load(self, key) -> dict:
        p = self.find(key)
        if p is None:
            raise ReplayMissing(f"no replay for request {key} (in {self.committed} or {self.private}); "
                                f"record it first (mode record), nothing was sent")
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, key, model, response: dict, rules_ids, shareable: bool) -> Path:
        d = self.committed if shareable else self.private
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{key}.json"
        data = {"key": key, "model": model, "date": dt.date.today().isoformat(),
                "rules_ids": sorted(set(rules_ids)), "response": response}
        p.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8",
                     newline="\n")
        return p
