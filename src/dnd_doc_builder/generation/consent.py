"""The consent register (D13): `<resources>/private/consents.yaml`, private, never committed.

    characters:
      <slug>: {by: <who consented>, date: YYYY-MM-DD, scope: [private, api], names: [other spellings]}
    campaigns:
      <name>: {by: ..., date: ..., scope: [storage, api]}

Scopes: `private` (kept and used locally for testing), `storage` (a campaign's text kept locally),
`api` (may be sent to the Claude API in a grounding pack). The client refuses any call whose pack
holds a character or campaign that isn't listed with `api`, or any such call when the register is
missing. Committed fixtures (the invented Wren and Tess, the fixture campaign) need no entry.

Fail-closed scan (scan, after the pack is built, before any call): every name and alias of every
character left out for consent (withheld_names) is searched for in the whole request, whole words,
case-insensitive, possessives counted ("Bram's", "Bram’s", "Brams'"). One hit refuses the call.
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


# ---------------------------------------------------------------- names left out, and the scan
def name_pattern(names) -> re.Pattern | None:
    """Whole-word, case-insensitive matcher of `names`, possessives included; None for no names."""
    names = sorted({n.strip() for n in names if n and n.strip()}, key=lambda n: (-len(n), n))
    if not names:
        return None
    alt = "|".join(re.escape(n) for n in names)
    return re.compile(rf"(?<!\w)(?:{alt})(?:['’]s|s['’])?(?!\w)", re.IGNORECASE)


def withheld_names(party_names, reg: Register | None) -> list[str]:
    """Every name to keep out of a pack for the party members without `api` consent: the name the
    campaign gives, its first word when it has several (a given name), and the register's other
    names for that character if it's listed (without `api`)."""
    out = set()
    for n in party_names:
        out.add(n)
        words = n.split()
        if len(words) > 1 and len(words[0]) >= 3:
            out.add(words[0])
        s = slug_for(n, reg) if reg is not None else None
        if s is not None:
            out.update(reg.characters[s].names)
    return sorted(out)


@dataclass
class Hit:
    layer: str          # static | subject | section | messages[i]
    line: int           # 1-based, in that layer's text
    column: int         # 1-based
    name: str           # the withheld name it matched


def scan(parts, names) -> list[Hit]:
    """Every place in `parts` ([(layer, text)]) that names one of `names`."""
    pat = name_pattern(names)
    hits = []
    if pat is None:
        return hits
    for layer, text in parts:
        for i, line in enumerate(str(text).splitlines(), 1):
            for m in pat.finditer(line):
                hits.append(Hit(layer, i, m.start() + 1, m.group(0)))
    return hits


def request_parts(request: dict, layers=()) -> list[tuple[str, str]]:
    """A request's text, by layer: system blocks (named by `layers`, in order), then messages."""
    out = []
    system = request.get("system") or []
    if isinstance(system, str):
        system = [{"text": system}]
    for i, b in enumerate(system):
        out.append((layers[i] if i < len(layers) else f"system[{i}]", b.get("text", "")))
    rest = list(layers[len(system):])
    for i, m in enumerate(request.get("messages") or []):
        c = m.get("content")
        texts = [c] if isinstance(c, str) else [x.get("text", "") for x in c or [] if isinstance(x, dict)]
        name = rest[0] if i == 0 and rest else f"messages[{i}]"
        out += [(name, t) for t in texts]
    return out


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
