"""The consent register (D13): `<resources>/private/consents.yaml`, private, never committed.

    characters:
      <slug>: {by: <who consented>, date: YYYY-MM-DD, scope: [private, api], names: [other spellings]}
    campaigns:
      <name>: {by: ..., date: ..., scope: [storage, api]}

Scopes: `private` (kept and used locally for testing), `storage` (a campaign's text kept locally),
`api` (may be sent to the Claude API in a grounding pack). The client refuses any call whose pack
holds a character or campaign that isn't listed with `api`, or any such call when the register is
missing. Committed fixtures (the invented Wren and Tess, the fixture campaign) need no entry.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..content_yaml import load
from ..paths import resources_dir

Scope = Literal["private", "storage", "api"]


class ConsentError(RuntimeError):
    """A pack holds data nobody has agreed to send to the API."""


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    by: str = Field(min_length=1)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    scope: list[Scope] = Field(min_length=1)
    names: list[str] = []        # how campaign text names the character (a nickname, a misspelling), besides its slug


class Register(BaseModel):
    model_config = ConfigDict(extra="forbid")
    characters: dict[str, Consent] = {}
    campaigns: dict[str, Consent] = {}


def register_path() -> Path:
    return resources_dir() / "private" / "consents.yaml"


def load_register(path=None) -> Register:
    path = Path(path or register_path())
    if not path.is_file():
        raise ConsentError(f"no consent register at {path}: nothing with character or campaign data is sent")
    return Register.model_validate(load(path).data or {})


@dataclass
class Holds:
    """What a pack holds, as the pack builder records it."""
    characters: list[tuple[str, bool]] = field(default_factory=list)   # (slug, is a committed fixture)
    campaigns: list[tuple[str, bool]] = field(default_factory=list)    # (name, is a committed fixture)

    @property
    def real(self) -> bool:
        return any(not fx for _, fx in self.characters + self.campaigns)


def check(holds: Holds, path=None):
    """Raise ConsentError unless every non-fixture character and campaign in the pack is listed
    with `api`. A pack of rules entries and fixtures only never reads the register."""
    if not holds.real:
        return
    reg = load_register(path)
    bad = []
    for kind, items, listed in (("character", holds.characters, reg.characters),
                                ("campaign", holds.campaigns, reg.campaigns)):
        for name, fixture in items:
            if fixture:
                continue
            c = listed.get(name)
            if c is None:
                bad.append(f"{kind} {name!r} isn't in the consent register")
            elif "api" not in c.scope:
                bad.append(f"{kind} {name!r} is listed without `api` (scope: {', '.join(c.scope)})")
    if bad:
        raise ConsentError("consent guard: " + "; ".join(bad) + " (nothing was sent)")


def slug_for(name: str, reg: Register) -> str | None:
    """The register slug a character's printed name belongs to (its slug, or one of its names)."""
    k = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    for slug, c in reg.characters.items():
        if k == slug or name in c.names:
            return slug
    return None


def allowed(kind: str, name: str, path=None) -> bool:
    """Whether a character / campaign may be named in a pack (the pack builder leaves the rest out)."""
    try:
        reg = load_register(path)
    except ConsentError:
        return False
    c = (reg.characters if kind == "character" else reg.campaigns).get(name)
    return c is not None and "api" in c.scope
