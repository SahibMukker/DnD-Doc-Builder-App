"""The API key: ANTHROPIC_API_KEY from the environment, else from the repo's .env (gitignored,
never committed). The key is never printed, logged, written to a replay or ledger line, or put in
an error message: scrub() removes it from any text that leaves the client."""
from __future__ import annotations

import os
import re

from ..paths import REPO_DIR

ENV_FILE = REPO_DIR / ".env"
KEY_NAME = "ANTHROPIC_API_KEY"


class NoKeyError(RuntimeError):
    pass


def _from_env_file(path=ENV_FILE):
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(rf"^\s*(?:export\s+)?{KEY_NAME}\s*=\s*(.*?)\s*$", line)
        if m:
            v = m.group(1)
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            return v or None
    return None


def api_key(env_file=ENV_FILE) -> str:
    key = os.environ.get(KEY_NAME) or _from_env_file(env_file)
    if not key:
        raise NoKeyError(f"no {KEY_NAME}: set it in the environment or in {env_file.name} at the repo root")
    return key


def have_key(env_file=ENV_FILE) -> bool:
    try:
        api_key(env_file)
        return True
    except NoKeyError:
        return False


def scrub(text, key=None) -> str:
    """`text` with the key (and anything shaped like an Anthropic key) replaced."""
    text = str(text)
    if key is None:
        try:
            key = api_key()
        except NoKeyError:
            key = None
    if key:
        text = text.replace(key, "[key]")
    return re.sub(r"sk-ant-[A-Za-z0-9_\-]{8,}", "[key]", text)
