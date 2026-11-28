"""The grounding pack: everything one generation call is given, in layers, shared ones first so that
every task shares one cached prefix (step 10d):

  1. static (system, cache breakpoint): the same for every task: the style guide, the validators in
     plain words, the template catalogue, and the SRD rules of play and conditions (kinds `rule`,
     `condition`);
  (a card's class layer: the owner's features, cached once per owner; below)
  2. subject (system, cache breakpoint):
     - a character: character.yaml (player text included), the full resolver output, the template
       values, every rules entry of its resolved features, options, feats, spells and items (SRD
       verbatim; private stubs as written), the class table, the choices at the character's next
       two choice levels with every allowed option's entry (`characters choices --level`: build
       paths name only these), the campaign layer if it has one, the character's playbook (D16:
       its decisions, for every guide and v2 section; not in the playbook's own pack), and
       exemplars (D12: none for Elias or the fixtures);
     - a card or library guide section: the rules entry and the entries it refers to; no character;
  3. task (system, cache breakpoint): the task's own instructions and its output contract (schema
     meaning, Markdown-lite, numbers). The claim check (V6) and the consistency check (V7) send the
     layers above without it, so they read the same cache as the call they check;
  4. section (the user message, never cached): the slot, its purpose and length budget, the rules_ids
     it focuses on, and the titles of the document's other sections.

The builder records what the pack holds (consent.Holds) and every rules_id in it (V1, V2).
Consent (D13): the campaign layer and the character's own text leave out every list item or field
that names a party member without an `api` consent (whole words, any case, possessives counted,
mapping keys too); `withheld` keeps those names, so the client's fail-closed scan can refuse a call
whose request still holds one anywhere. Packs are deterministic (same inputs, same
bytes: cache hits and stable replay keys). Nothing here opens a PDF.
"""
from __future__ import annotations

import json
import math
import copy
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..content_yaml import dump, load
from ..paths import REPO_DIR, resources_dir
from . import consent as C
from .consent import Holds
from .templates import catalogue_text, values

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
STYLE = HERE / "style.md"
SLOTS = HERE / "slots.yaml"
PACKS = REPO_DIR / ".cache" / "packs"
FIXTURES = REPO_DIR / "tests" / "fixtures"
CHARS_PER_TOKEN = 2.5      # measured on the first live cards: 2.63 for the static layer, 2.05 for a card's entry
CARD_CLASS_LEVELS = 5      # the class layer of a card pack: the owner's features up to this level
NO_EXEMPLARS = ("elias-lumeri",)          # D12: Elias's own text is never an exemplar for himself
TASK_FILES = {"card": "task-card.md", "spell-card": "task-spell-card.md", "library-guide": "task-library-guide.md",
              "guide-section": "task-guide-section.md", "v2-section": "task-v2-section.md",
              "playbook": "task-playbook.md"}
OUTPUT_FILES = {"playbook": "output-playbook.md"}          # else output.md (the D10 blocks)
PLAYBOOK_HEAD = "# The playbook"


# ---------------------------------------------------------------- the pack
@dataclass
class Layer:
    name: str            # static | subject | section
    text: str
    cache: bool

    @property
    def tokens(self) -> int:
        """Offline estimate: CHARS_PER_TOKEN characters a token (`claude pack --count` asks the API)."""
        return math.ceil(len(self.text) / CHARS_PER_TOKEN)


@dataclass
class Pack:
    target: str          # rules_id, or <slug>:<slot>
    task: str            # a generation.yaml task
    slot: str            # a slots.yaml key
    layers: list
    holds: Holds = field(default_factory=Holds)
    rules_ids: list = field(default_factory=list)      # every rules entry in the pack (sorted)
    focus: list = field(default_factory=list)
    shareable: bool = False                            # nothing private: its replay may be committed
    names: list = field(default_factory=list)          # character / companion / place names (V2's warnings)
    dropped: int = 0                                   # list items / fields left out for consent
    withheld: list = field(default_factory=list)       # names left out for consent (the client's scan)

    def section_text(self) -> str:
        return next(l.text for l in self.layers if l.name == "section")

    def with_notes(self, notes):
        """The pack with the reviewer's notes, oldest first, in its section layer (never cached)."""
        from .notes import section_text
        text = section_text(notes)
        if not text:
            return self
        layers = [Layer(l.name, l.text + text, l.cache) if l.name == "section" else l for l in self.layers]
        return Pack(self.target, self.task, self.slot, layers, self.holds, self.rules_ids, self.focus, self.shareable,
                    self.names, self.dropped, self.withheld)

    def system(self, ttl="5m", task=True) -> list:
        """The system blocks; task=False: without the task layer (V6, V7: their own instructions follow)."""
        cc = {"type": "ephemeral", **({"ttl": "1h"} if ttl == "1h" else {})}
        return [{"type": "text", "text": l.text, **({"cache_control": cc} if l.cache else {})}
                for l in self.layers if l.name != "section" and (task or l.name != "task")]

    def layer(self, name) -> str:
        return next(l.text for l in self.layers if l.name == name)

    def messages(self) -> list:
        return [{"role": "user", "content": self.section_text()}]

    def meta(self, task=True):
        from .client import Meta
        return Meta(task=self.task, target=self.target, holds=self.holds, rules_ids=list(self.rules_ids),
                    shareable=self.shareable, withheld=list(self.withheld),
                    layers=[l.name for l in self.layers if task or l.name != "task"])

    def to_data(self) -> dict:
        return {"target": self.target, "task": self.task, "slot": self.slot,
                "layers": [{"name": l.name, "cache": l.cache, "tokens_estimate": l.tokens, "text": l.text}
                           for l in self.layers],
                "holds": {"characters": [list(x) for x in self.holds.characters],
                          "campaigns": [list(x) for x in self.holds.campaigns]},
                "rules_ids": self.rules_ids, "focus": self.focus, "shareable": self.shareable,
                "names": self.names, "dropped_for_consent": self.dropped, "withheld": len(self.withheld)}

    def to_json(self) -> str:
        return json.dumps(self.to_data(), indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def write(pack: Pack, out_dir=PACKS) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / (re.sub(r"[^A-Za-z0-9.@-]+", "_", pack.target) + ".json")
    from ..paths import guard_write
    guard_write(p, real=not pack.shareable)
    p.write_text(pack.to_json(), encoding="utf-8", newline="\n")
    return p


def slot_specs() -> dict:
    return load(SLOTS).data


def style_version() -> int:
    m = re.search(r"^version:\s*(\d+)", STYLE.read_text(encoding="utf-8"), re.M)
    return int(m.group(1)) if m else 0


# ---------------------------------------------------------------- layer 1
def _rules_of_play(rules) -> tuple[str, list]:
    entries = sorted(rules.all("rule"), key=lambda e: e.id) + sorted(rules.all("condition"), key=lambda e: e.id)
    data = [{"rules_id": _rid(e), "name": e.name, **({"tag": e.tag} if getattr(e, "tag", None) else {}),
             "text": e.model_dump(mode="json")["text"]} for e in entries]
    return dump(data), [_rid(e) for e in entries]


def static_layer(rules) -> tuple[str, list]:
    """Layer 1, the same for every task (one cache for all of them)."""
    parts = [STYLE.read_text(encoding="utf-8"), (STATIC / "validators.md").read_text(encoding="utf-8"),
             catalogue_text()]
    rop, ids = _rules_of_play(rules)
    parts.append("# Rules of play and conditions (SRD 5.2.1, verbatim)\n" + rop)
    return "\n\n".join(p.strip() for p in parts) + "\n", ids


def task_layer(task: str) -> str:
    """The task's own instructions and its output contract, after the shared layers."""
    parts = [(STATIC / TASK_FILES[task]).read_text(encoding="utf-8"),
             (STATIC / OUTPUT_FILES.get(task, "output.md")).read_text(encoding="utf-8")]
    return "\n\n".join(p.strip() for p in parts) + "\n"


# ---------------------------------------------------------------- helpers
def _rid(e, feature=None):
    return f"{e.source}:{e.kind}:{e.id}" + (f"/{feature}" if feature else "")


def _data(rules, rid):
    from ..characters.sections import rules_data
    return rules_data(rules, rid)


def _shippable(rules, rid) -> bool:
    src = rid.split(":")[0]
    s = rules.sources.get(src)
    return bool(s and s.shippable)


def _class_table(k) -> list:
    keys = [c.key for c in k.table_columns]
    out = []
    for row in k.table:
        extra = row.model_extra or {}
        out.append({"level": row.level, "pb": row.pb, "features": list(row.features),
                    **{c: extra.get(c) for c in keys}, **({"slots": dict(row.slots)} if row.slots else {})})
    return out


def _entry_summary(e) -> dict:
    """An entry without its features / traits / table (those go in apart)."""
    d = e.model_dump(by_alias=True, exclude_none=True, mode="json")
    for k in ("features", "traits", "table", "options", "spell_list"):
        d.pop(k, None)
    return {"rules_id": _rid(e), **d}


# ---------------------------------------------------------------- consent filtering
PATH = re.compile(r"^(?P<key>[a-z_]+)(?:\[(?P<i>\d+)\])?(?:\.(?P<sub>[a-z_]+))?(?:\[(?P<j>\d+)\])?$")


def secret_paths(d: dict) -> list[str]:
    """The paths of character.yaml's `secret` items the owner hasn't opted in (api: true)."""
    return [x["path"] for x in d.get("secret") or [] if isinstance(x, dict) and not x.get("api")]


def hold_back_secrets(d: dict) -> tuple[dict, int]:
    """character data without its secret fields (and without the `secret` list itself): (data, how many)."""
    out = copy.deepcopy(d)
    n = 0
    drop_items: dict[str, set] = {}
    for p in secret_paths(d):
        m = PATH.match(p)
        if not m:
            continue
        k, i, sub, j = m["key"], m["i"], m["sub"], m["j"]
        if sub is not None and j is not None:          # an item of a list inside a field: play_intent.avoid[4]
            lst = (out.get(k) or {}).get(sub) if isinstance(out.get(k), dict) else None
            if isinstance(lst, list) and int(j) < len(lst):
                lst[int(j)] = None
                n += 1
            continue
        if i is not None:
            drop_items.setdefault(k, set()).add(int(i))
        elif sub is not None and isinstance(out.get(k), dict) and sub in out[k]:
            del out[k][sub]
            n += 1
        elif sub is None and k in out:
            del out[k]
            n += 1
    for k, idx in drop_items.items():
        if isinstance(out.get(k), list):
            n += sum(1 for j in idx if j < len(out[k]))
            out[k] = [x for j, x in enumerate(out[k]) if j not in idx]
    for v in out.values():                              # the list items left out above
        if isinstance(v, dict):
            for kk, vv in list(v.items()):
                if isinstance(vv, list) and None in vv:
                    v[kk] = [x for x in vv if x is not None]
    out.pop("secret", None)
    return out, n
def _mentions(v, pat) -> bool:
    if pat is None:
        return False
    if isinstance(v, str):
        return pat.search(v) is not None
    if isinstance(v, dict):
        return any(_mentions(k, pat) or _mentions(x, pat) for k, x in v.items())
    if isinstance(v, list):
        return any(_mentions(x, pat) for x in v)
    return False


def leave_out(v, names):
    """`v` without every list item / mapping field that mentions one of `names` (consent.name_pattern:
    whole words, any case, possessives; a field's key counts); (data, how many left out)."""
    return _leave_out(v, C.name_pattern(names))


def _leave_out(v, pat):
    n = 0
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if _mentions(k, pat):
                n += 1
                continue
            if isinstance(x, (str, int, float, bool)) or x is None:
                if _mentions(x, pat):
                    n += 1
                    continue
                out[k] = x
            else:
                out[k], m = _leave_out(x, pat)
                n += m
        return out, n
    if isinstance(v, list):
        out = []
        for x in v:
            if _mentions(x, pat) and not isinstance(x, list):
                n += 1
                continue
            y, m = _leave_out(x, pat)
            n += m
            out.append(y)
        return out, n
    return v, 0


# ---------------------------------------------------------------- subjects
@dataclass
class Subject:
    slug: str
    folder: Path
    fixture: bool
    library_dirs: list
    campaign_dirs: list
    private: list
    exemplar_sources: list = field(default_factory=list)   # D12: approved sections other characters may see
    playbook_file: Path | None = None                       # D16: another playbook (a dry run's), not the folder's
    no_playbook: bool = False                               # `claude guide --no-playbook` (tests only)
    swaps: dict = field(default_factory=dict)               # {slot: <doc>/<file>.yaml}: a non-base character's dry run

    def playbook_path(self) -> Path | None:
        """The playbook the sections are written from: --playbook FILE, else <folder>/playbook.yaml."""
        if self.no_playbook:
            return None
        from ..characters.playbook import path_of
        return Path(self.playbook_file) if self.playbook_file else path_of(self.folder)


def locate(slug_or_folder, characters=()) -> Subject:
    """A character by folder or slug, with its layers: committed fixtures (tests/fixtures), then
    the resources folder's content-1b, then --characters folders."""
    p = Path(slug_or_folder)
    res = resources_dir()
    c1b = res / "content-1b"
    cands = [p] if (p / "character.yaml").exists() else []
    for base in [FIXTURES / "characters", c1b / "characters", *map(Path, characters)]:
        if (base / str(slug_or_folder) / "character.yaml").exists():
            cands.append(base / str(slug_or_folder))
    if not cands:
        raise SystemExit(f"no character {slug_or_folder!r} (a folder, or a slug in tests/fixtures/characters, "
                         f"content-1b/characters or --characters)")
    folder = cands[0].resolve()
    fixture = FIXTURES.resolve() in folder.parents
    if fixture:
        return Subject(folder.name, folder, True, [FIXTURES / "library"], [FIXTURES / "campaigns"], [FIXTURES / "rules"])
    return Subject(folder.name, folder, False, [c1b / "library"], [c1b / "campaigns"], [res / "private" / "rules"])


def exemplars(subject: Subject) -> list[str]:
    """D12: approved sections given as style examples; never for Elias himself or a fixture."""
    if subject.fixture or subject.slug in NO_EXEMPLARS:
        return []
    return [Path(p).read_text(encoding="utf-8") for p in subject.exemplar_sources]


_LOAD_CACHE: dict = {}


def _fingerprint(folders) -> tuple:
    out = []
    for f in folders:
        p = Path(f) if f else None
        if p is not None and p.exists():
            for x in sorted(p.rglob("*")):
                if x.is_file():
                    st = x.stat()
                    out.append((str(x), st.st_size, st.st_mtime_ns))
    return tuple(out)


def _load(subject: Subject):
    """The character loaded and resolved, once per process for the same files (step 14: the packs, the
    validators' context and the writers each load it; the key is every file's path, size and mtime under
    the folders it reads, as the rules loader's cache). The character data is a copy each time."""
    import copy
    folders = [subject.folder, *subject.library_dirs, *subject.campaign_dirs, *subject.private]
    key = (str(subject.folder), _fingerprint(folders))
    hit = _LOAD_CACHE.get(key)
    if hit is None:
        if len(_LOAD_CACHE) > 16:
            _LOAD_CACHE.clear()
        hit = _LOAD_CACHE[key] = _load_uncached(subject)
    d, *rest = hit
    return (copy.deepcopy(d), *rest)


def _load_uncached(subject: Subject):
    from ..characters.layouts import context_for, uses_base
    from ..characters.models import CharacterFile
    from ..characters.resolve import resolve
    from ..common import Character
    from ..rules.loader import load_rules
    d = load(subject.folder / "character.yaml").data
    camp = None
    if d.get("campaign"):
        for base in subject.campaign_dirs:
            if (Path(base) / d["campaign"] / "campaign.yaml").exists():
                camp = Path(base) / d["campaign"]
                break
    rules = load_rules(private=subject.private, campaign=camp, character=subject.folder)
    ch = Character(subject.folder, library_dirs=subject.library_dirs, campaign_dirs=subject.campaign_dirs)
    if uses_base(subject.folder):
        context_for(ch, rules)
    c = CharacterFile.model_validate(d)
    r = resolve(c, rules, check_fields=False)
    if not uses_base(subject.folder) and c.build is not None and r.columns:
        # 3c: the class table's columns for a character with a build but no base layouts (Elias), so the
        # col.<column> templates the catalogue offers evaluate for it too (generation only: no build reads this)
        from ..characters.layouts import _Attr
        ch.extra_ns = {**(getattr(ch, "extra_ns", None) or {}), "col": _Attr(dict(r.columns))}
    return d, c, rules, r, ch, camp


# ---------------------------------------------------------------- layer 2: a character
CHOICE_LEVELS = 2


def player_notes_on(char_data: dict, coming: list) -> list:
    """The player's notes (already consent-filtered, secrets held back) about a coming choice."""
    keys = {x["key"] for x in coming}
    return [n for n in char_data.get("notes") or [] if isinstance(n, dict) and n.get("about") in keys]


def next_choices(c, rules, level: int, n: int = CHOICE_LEVELS) -> list:
    """The choices first opened at the character's next `n` choice levels (as `characters choices
    --level L` lists them), with every allowed option as a rules entry: [{level, key, label, choose,
    options: [{rules_id, name, entry}]}]."""
    from ..characters.resolve import resolve
    from ..rules.check import resolve_rules_id, rules_option
    out, levels = [], 0
    for lv in range(level + 1, 21):
        r2 = resolve(c, rules, level=lv, check_fields=False)
        new = [x for x in r2.choices if x.level == lv and not x.creation_only and not x.answer]
        if not new:
            continue
        for x in sorted(new, key=lambda x: x.key):
            opts = []
            for a in x.allowed:
                rid = a if ":" in a else f"{x.owner}/{a}"
                try:
                    e, f = resolve_rules_id(rules, rid)
                except KeyError:
                    opts.append({"id": a})
                    continue
                o = rules_option(rules, rid)
                obj = o or f or e
                data = obj.model_dump(by_alias=True, exclude_none=True, mode="json")
                opts.append({"rules_id": rid, "name": obj.name, "entry": data})
            out.append({"level": lv, "key": x.key, "label": x.label, "choose": x.choose, "options": opts})
        levels += 1
        if levels == n:
            break
    return out


def focus_ids(kind, r, c, rules) -> list:
    feats = [f.rid for f in r.features if f.rid.split("/")[-1] not in ("ability-score-improvement", "spellcasting")]
    spells = _spell_ids(c, rules)
    if kind == "features":
        return feats
    if kind == "spells":
        return spells
    if kind == "concentration":
        return [s for s in spells if (e := _entry(rules, s)) is not None and e.duration.concentration] + \
               ["srd-5.2.1:rule:concentration"]
    if kind == "gear":
        return [it.id for it in c.equipment]
    if kind == "outside":
        return [f.rid for f in r.features if f.origin in ("species", "background", "feat")] + \
               ["srd-5.2.1:rule:influence", "srd-5.2.1:rule:search", "srd-5.2.1:rule:study"]
    b = c.build
    return [x for x in (b.class_, b.subclass, b.species, b.background, *b.boons) if x]


def _entry(rules, rid):
    parts = rid.split("/")[0].split(":")
    if len(parts) != 3:
        return None
    e = rules.get(parts[1], parts[2])
    return e if e is not None and e.source == parts[0] else None


def _spell_ids(c, rules) -> list:
    sc = c.spellcasting
    if sc is None:
        return []
    out = []
    for x in list(sc.cantrips) + list(sc.spells):
        e = rules.by_name("spell", x.name)
        if e is not None:
            out.append(_rid(e))
    return sorted(set(out))


def weapon_attack_templates(ch) -> list[str]:
    """Step 11: the attacks table's templates per weapon (base-layout characters), the chunk a section
    copies a weapon's attack bonus and damage from: never `atk`, which is the spell attack."""
    from ..characters.layouts import weapon_rows
    layout = getattr(ch, "layout", None)
    rows = weapon_rows(layout) if layout is not None else []
    if not rows:
        return []
    data = {r["name"]: {"to_hit": r["to_hit"], "damage": r["damage"]} for r in rows}
    return ["# Weapon attack templates (the attacks table: a weapon's attack bonus and damage are these, never "
            "atk, which is the spell attack)\n" + dump(data)]


def playbook_body(subject: Subject) -> dict | None:
    from ..characters.playbook import read
    p = subject.playbook_path()
    return read(p)[0] if p is not None and p.exists() else None


def character_layer(subject: Subject, consents=None, with_playbook: bool = True):
    """(text, rules_ids, holds, names, dropped, withheld, loaded) for a character's layer 2; with its
    playbook (D16) unless with_playbook is False (the playbook's own pack)."""
    from ..characters.resolve import to_data
    d, c, rules, r, ch, camp = _load(subject)
    holds = Holds(characters=[(subject.slug, subject.fixture)])
    names = [d.get("name"), d.get("short_name")] + [x.name for x in c.companions]
    blocked, dropped, camp_data, reg = [], 0, None, None
    if camp is not None:
        camp_data = load(camp / "campaign.yaml").data or {}
        fixture_camp = FIXTURES.resolve() in camp.resolve().parents
        holds.campaigns.append((camp.name, fixture_camp))
        party = [p.get("character") for p in camp_data.get("party") or [] if p.get("character")]
        if party and not fixture_camp:
            reg = C.load_register(consents)
            for n in party:
                s = C.slug_for(n, reg)
                if s is None or "api" not in reg.characters[s].scope:
                    blocked.append(n)
                elif s != subject.slug and (s, False) not in holds.characters:
                    holds.characters.append((s, False))
                    names.append(n)
        blocked = C.withheld_names(blocked, reg)
        camp_data, dropped = leave_out(camp_data, blocked)
        names += list((camp_data.get("terms") or {}).values()) if isinstance(camp_data.get("terms"), dict) else []
    char_data, n = leave_out(d, blocked)
    dropped += n
    char_data, n = hold_back_secrets(char_data)          # 3c (F14): the party doesn't know these
    dropped += n
    # rules entries: the build, every resolved feature / option / feat / boon, spells, items, the campaign's
    ids = set()
    b = c.build
    build = [x for x in (b.class_, b.subclass, b.species, b.background) if x]
    entries = []
    for x in build:
        e = _entry(rules, x)
        if e is not None:
            entries.append(_entry_summary(e))
            ids.add(x)
    for f in r.features:
        data = _data(rules, f.rid)
        if data is not None:
            entries.append({"rules_id": f.rid, "level": f.level, "origin": f.origin, **data})
            ids.add(f.rid)
    for s in _spell_ids(c, rules) + sorted(f"{e.source}:spell:{x}" for x, _ in r.always_prepared.items()
                                           for e in [rules.get("spell", x)] if e is not None):
        if s not in ids:
            entries.append({"rules_id": s, **_data(rules, s)})
            ids.add(s)
    for it in c.equipment:
        e = _entry(rules, it.id)
        if e is not None and it.id not in ids:
            entries.append({"rules_id": it.id, **e.model_dump(by_alias=True, exclude_none=True, mode="json")})
            ids.add(it.id)
    for lid in sorted(r.languages):                           # the languages the character knows
        e = rules.get("language", lid)
        if e is not None and _rid(e) not in ids:
            entries.append({"rules_id": _rid(e), **e.model_dump(by_alias=True, exclude_none=True, mode="json")})
            ids.add(_rid(e))
    if camp is not None:
        for e in sorted((x.entry for x in rules.entries.values() if x.layer.name == "campaign"), key=_rid):
            if _rid(e) not in ids:
                entries.append({"rules_id": _rid(e), **e.model_dump(by_alias=True, exclude_none=True, mode="json")})
                ids.add(_rid(e))
    if c.play_intent is not None:                  # 3c: the must_use ids (an option of a trait) may be grounded in
        from ..characters.models import must_use_parts
        from ..rules.check import resolve_rules_id
        for item in c.play_intent.must_use:
            rid_, _ = must_use_parts(item)
            try:
                resolve_rules_id(rules, rid_)
                ids.add(rid_)
            except KeyError:
                pass
    coming = next_choices(c, rules, r.level)
    for ch_ in coming:
        for o in ch_["options"]:
            if "rules_id" in o:
                ids.add(o["rules_id"])
    k = _entry(rules, b.class_)
    future = [{"level": f.level, "rules_id": _rid(e, f.id), "name": f.name}
              for e in [k, _entry(rules, b.subclass) if b.subclass else None] if e is not None
              for f in e.features if f.level > r.level]
    parts = [
        "# The character (character.yaml; the player's own text included)\n" + dump(char_data),
        "# Resolver output (what the rules give this character)\n" + dump(to_data(r)),
        "# Template values for this character\n" + dump(values(ch)),
        *weapon_attack_templates(ch),
        "# Rules entries of this character (SRD verbatim; private sources as written)\n" + dump(entries),
        f"# {k.name} class table (levels 1-20)\n" + dump(_class_table(k)),
        "# Class and subclass features still to come\n" + dump(future),
        f"# Choices at the next {CHOICE_LEVELS} choice levels, with every allowed option (build paths name only "
        "these)\n" + (dump(coming) if coming else "(none)\n"),
    ]
    planned = player_notes_on(char_data, coming)
    if planned:                                    # 3c: only when a note is about a coming choice (no drift otherwise)
        parts.append("# The player's notes about these choices (character.yaml notes): next_choices follows each "
                     "one; if it doesn't, its reason says why not\n" + dump(planned))
    if camp_data is not None:
        parts.append(f"# The campaign ({camp.name}; DM's text, consented)\n" + dump(camp_data))
        mates = party_members(subject, camp_data, reg)
        if mates:
            parts.append("# The party (the other members this text may name: only these; party_play names them "
                         "exactly so)\n" + dump(mates))
    nxt = next_level(subject, d, rules, r)
    if nxt is not None:
        nxt, n_ = leave_out(nxt, blocked)
        dropped += n_
        ids |= {x["rules_id"] for x in nxt["entries"]}
        parts.append(f"# The next level (level {nxt['level']}, from the level-up dry run: what it adds; the playbook's "
                     "next_level_plan names each gain that matters by its `gain`)\n" + dump(nxt))
    pb = playbook_body(subject) if with_playbook else None
    if pb is not None:
        pb, n = leave_out(pb, blocked)
        dropped += n
        parts.append(f"{PLAYBOOK_HEAD} (this character's tactical decisions: every section follows them and never "
                     "offers another choice in their place; decisions, not rules)\n" + dump(pb))
    ex = exemplars(subject)
    parts.append("# Exemplars (approved sections, for style only)\n" + ("\n\n".join(ex) if ex else "(none)"))
    return ("\n\n".join(parts) + "\n", sorted(ids), holds, [x for x in names if x], dropped, blocked,
            (d, c, rules, r, ch))


# ---------------------------------------------------------------- 3c: the next level and the party
_NEXT_CACHE: dict = {}


def next_level(subject: "Subject", d: dict, rules, r) -> dict | None:
    """What the next level adds (D20, 3c), deterministic: the level-up dry run to level + 1
    (characters/levelup.plan, nothing written). `gains` are what the playbook's next_level_plan
    entries name: a new feature or always-prepared spell (its rules_id), a new or larger slot level
    (slots:<level>), more prepared spells or cantrips (prepared:+N, cantrips:+N), a new choice (its
    key). `entries`: the rules entries of the new features and spells, and the class's spells of each
    new slot level (what the new slots and prepared spells can be). None at level 20 or without a build."""
    import copy
    from ..characters.levelup import LevelUpError, plan
    if r.level >= 20 or not d.get("build"):
        return None
    key = (str(subject.folder), _fingerprint([subject.folder, *subject.library_dirs, *subject.campaign_dirs,
                                              *subject.private]))
    if key in _NEXT_CACHE:
        return copy.deepcopy(_NEXT_CACHE[key])
    try:
        _, rep = plan(copy.deepcopy(d), rules, r.level + 1)
    except LevelUpError:
        return None
    r0, r1 = rep["r0"], rep["r1"]
    gains, entries, seen = [], [], set()

    def add_entry(rid_):
        if rid_ in seen:
            return
        data = _data(rules, rid_)
        if data is not None:
            entries.append({"rules_id": rid_, **data})
            seen.add(rid_)
    for f in rep["new_features"]:
        gains.append({"gain": f.rid, "what": f"new feature: {f.name}"})
        add_entry(f.rid)
    for sid in sorted(set(r1.always_prepared) - set(r0.always_prepared)):
        e = rules.get("spell", sid)
        if e is not None:
            gains.append({"gain": f"{e.source}:spell:{e.id}", "what": f"always prepared from now on: {e.name}"})
            add_entry(f"{e.source}:spell:{e.id}")
    s0 = {int(k): v for k, v in ((r0.spellcasting or {}).get("slots") or {}).items() if v}
    s1 = {int(k): v for k, v in ((r1.spellcasting or {}).get("slots") or {}).items() if v}
    cls = rules.get("class", d["build"]["class"].split(":")[2])
    for lv in sorted(s1):
        if s1[lv] != s0.get(lv, 0):
            what = (f"new spell slot level {lv} ({s1[lv]} slots)" if lv not in s0
                    else f"level {lv} slots {s0[lv]} -> {s1[lv]}")
            gains.append({"gain": f"slots:{lv}", "what": what})
            if lv not in s0 and cls is not None:
                for e in sorted(rules.all("spell"), key=lambda e: e.name):
                    if e.level == lv and cls.id in (e.classes or []):
                        add_entry(f"{e.source}:spell:{e.id}")
    known = {x.get("name") for x in ((d.get("spellcasting") or {}).get("spells") or [])}
    always1 = set(r1.always_prepared)
    new_levels = [lv for lv in sorted(s1) if lv not in s0]
    for k in ("prepared", "cantrips"):
        a, b = (r0.spellcasting or {}).get(k) or 0, (r1.spellcasting or {}).get(k) or 0
        if b > a:
            g = {"gain": f"{k}:+{b - a}", "what": f"{k} {a} -> {b}"}
            if k == "prepared" and cls is not None:
                # 3c round 2: what the new picks can be: the class's spells of the new slot level(s) (else of
                # every level it has slots for), not already prepared or always prepared
                lvls = new_levels or sorted(s1)
                g["options"] = [{"rules_id": f"{e.source}:spell:{e.id}", "name": e.name,
                                 "level": e.level, "concentration": e.duration.concentration}
                                for e in sorted(rules.all("spell"), key=lambda e: (e.level, e.name))
                                if e.level in lvls and cls.id in (e.classes or []) and e.name not in known
                                and e.id not in always1]
                for o in g["options"]:
                    add_entry(o["rules_id"])
                g["what"] += ("; pick them from `options` (the next_level_plan entry names its picks from them)"
                              if g["options"] else "")
            gains.append(g)
    for ch, n, _ in rep["new_choices"]:
        if ch.answered_by != "spellcasting":
            gains.append({"gain": ch.key, "what": f"new choice: {ch.label} (pick {n})"})
    out = {"level": r.level + 1,
           "hp": {"now": rep["hp"]["old"], "then": rep["hp"]["new"], "method": rep["hp"]["method"]},
           "gains": gains, "entries": entries}
    if len(_NEXT_CACHE) > 16:
        _NEXT_CACHE.clear()
    _NEXT_CACHE[key] = copy.deepcopy(out)
    return out


def party_members(subject: "Subject", camp_data: dict | None, reg) -> list[dict]:
    """The party members a pack may name (3c): the campaign roster after the consent filter (members
    without an `api` consent are already left out of camp_data), less the character itself. Each
    with its roster class and note; a member with a character folder next to this one adds its class
    line and, once approved, its play_intent text."""
    out = []
    if not camp_data:
        return out
    for p in camp_data.get("party") or []:
        name = p.get("character")
        if not name:
            continue
        slug = C.slug_for(name, reg) if reg is not None else None
        if slug == subject.slug or name in (subject.slug,):
            continue
        m = {"name": name, "class": p.get("class") or "", "note": p.get("note") or ""}
        folder = subject.folder.parent / (slug or "") if slug else None
        if folder is not None and (folder / "character.yaml").exists():
            od = load(folder / "character.yaml").data or {}
            if od.get("class_line"):
                m["class"] = od["class_line"]
            pi = od.get("play_intent") or {}
            if pi.get("status") == "approved" and pi.get("text"):
                m["plays"] = pi["text"]
        out.append(m)
    return out


def _titles(subject: Subject, doc: str, skip: str | None = None) -> list[str]:
    """The titles of the document's sections (base layout, then the character's own files), but
    the one the slot is in (`skip`: a base section name or an own file's stem)."""
    from .. import blocks as B
    from ..characters.layouts import BASE, DOC_FILE, doc_paths
    folder = subject.folder / doc
    out = []
    src = folder if (folder / DOC_FILE).exists() else BASE / doc
    d = B.parse_doc(load(src / DOC_FILE).data, B.V2Doc if doc == "v2" else B.GuideDoc, str(src))
    paths = doc_paths(src, d, doc)
    for p in paths:
        if p.name == "_doc.yaml" or (skip and (p.stem == skip or p.stem.split("-", 1)[-1] == skip)):
            continue
        data = load(p).data
        blocks = data.get("blocks") if isinstance(data, dict) else data
        for b in blocks or []:
            if isinstance(b, dict):
                v = b.get("section") or b.get("bar")
                t = v.get("title") if isinstance(v, dict) else v
                if isinstance(t, str):
                    out.append(t)
                    break
    return out


def section_layer(slot: str, spec: dict, focus: list, titles: list) -> str:
    lo, hi = spec["words"]
    lines = [f"Write: {slot}. {spec['purpose']}.", f"Document: {spec['doc']}" +
             (f", section {spec.get('title') or spec.get('section')}" if spec.get("section") else "") + ".",
             f"Length: {lo} to {hi} words.",
             "Focus on these rules entries: " + (", ".join(focus) if focus else "(the whole pack)") + "."]
    if spec.get("parts"):
        from .validators import part_text
        lines.append("Required parts: " + "; ".join(part_text(x) for x in spec["parts"]) + ".")
    if titles:
        lines.append("The document's other sections (don't repeat what they show): " + "; ".join(titles) + ".")
    return "\n".join(lines) + "\n"


def character_pack(subject: Subject, slot: str, consents=None) -> Pack:
    spec = slot_specs()[slot]
    own = spec["task"] == "playbook"
    text2, ids2, holds, names, dropped, withheld, (d, c, rules, r, ch) = character_layer(subject, consents,
                                                                                       with_playbook=not own)
    text1, ids1 = static_layer(rules)
    focus = focus_ids(spec["focus"], r, c, rules)
    skip = Path(subject.swaps[slot]).stem if slot in subject.swaps else spec.get("section")
    text3 = section_layer(slot, spec, focus, [] if own else _titles(subject, spec["doc"], skip))
    ids = sorted(set(ids1) | set(ids2))
    shareable = not holds.real and all(_shippable(rules, x) for x in ids)
    return Pack(f"{subject.slug}:{slot}", spec["task"], slot,
                [Layer("static", text1, True), Layer("subject", text2, True), Layer("task", task_layer(spec["task"]), True),
                 Layer("section", text3, False)],
                holds, ids, focus, shareable, sorted(set(names)), dropped, withheld)


# ---------------------------------------------------------------- layer 2: a card or library guide section
def class_layer(rules, e) -> tuple[str, set]:
    """A card pack's owner layer, shared (and cached) by every card of one owner: the owner entry, its
    features up to CARD_CLASS_LEVELS with their option lists (a species' or background's traits, all
    of them), and the class table."""
    ids = {_rid(e)}
    parts = [f"# The owner entry\n" + dump(_entry_summary(e))]
    feats = list(getattr(e, "features", []) or []) + list(getattr(e, "traits", []) or [])
    levelled = e.kind in ("class", "subclass")
    lists = {}
    for x in feats:
        if levelled and x.level > CARD_CLASS_LEVELS:
            continue
        parts.append(f"# Feature {_rid(e, x.id)}\n" + dump(x.model_dump(by_alias=True, exclude_none=True, mode="json")))
        ids.add(_rid(e, x.id))
        for ch in x.choices:
            ids.update(f"{_rid(e, x.id)}/{op.id}" for op in ch.options)
            if ch.from_options:
                lists[ch.from_options] = x.id
    for op in getattr(e, "options", []) or []:
        if op.list in lists:
            rid = f"{_rid(e, lists[op.list])}/{op.id}"
            parts.append(f"# Option {rid}\n" + dump(op.model_dump(by_alias=True, exclude_none=True, mode="json")))
            ids.add(rid)
    k = e if e.kind == "class" else rules.get("class", e.parent) if e.kind == "subclass" else None
    if k is not None:
        parts.append(f"# {k.name} class table (levels 1-20)\n" + dump(_class_table(k)))
        ids.add(_rid(k))
    head = f"# The {e.name} {e.kind}: its features" + (f" up to level {CARD_CLASS_LEVELS}" if levelled else "")
    return head + "\n\n" + "\n\n".join(parts) + "\n", ids


def entry_pack(rules, rules_id: str, slot: str = "card") -> Pack:
    """A card (a feature or an option) or a library guide section (a class, subclass or species):
    the entry and what it refers to; no character data. A card's pack has four layers: static, the
    owner's class layer (class_layer: one cache per owner), the entry, the section."""
    from ..rules.check import resolve_rules_id, rules_option
    spec = slot_specs()[slot]
    e, f = resolve_rules_id(rules, rules_id)
    o = rules_option(rules, rules_id)
    ids = {rules_id, _rid(e)}
    owner = None
    if f is not None:
        owner, oids = class_layer(rules, e)
        ids |= oids
        parts = []
        fd = f.model_dump(by_alias=True, exclude_none=True, mode="json")
        parts.append(f"# The card's feature ({_rid(e, f.id)})\n" + dump(fd))
        ids.add(_rid(e, f.id))
        if o is not None:
            parts.append(f"# The card's option ({rules_id})\n" + dump(o.model_dump(by_alias=True, exclude_none=True, mode="json")))
    else:
        parts = [f"# The owner entry\n" + dump(_entry_summary(e))]
        for x in list(getattr(e, "features", []) or []) + list(getattr(e, "traits", []) or []):
            parts.append(f"# Feature {_rid(e, x.id)}\n" + dump(x.model_dump(by_alias=True, exclude_none=True, mode="json")))
            ids.add(_rid(e, x.id))
    k = e if e.kind == "class" else rules.get("class", e.parent) if e.kind == "subclass" else None
    if k is not None and owner is None:
        parts.append(f"# {k.name} class table (levels 1-20)\n" + dump(_class_table(k)))
        ids.add(_rid(k))
    refs = set()
    _collect_spells(o or f or e, refs)
    refs |= _named_spells(rules, o or f or e)
    for sid in sorted(refs):
        sp = rules.get("spell", sid)
        if sp is not None:
            parts.append(f"# Spell {_rid(sp)}\n" + dump(sp.model_dump(by_alias=True, exclude_none=True, mode="json")))
            ids.add(_rid(sp))
    if f is None:                          # a library guide section: the languages its entry grants
        for lid in _granted_languages(e):
            x = rules.get("language", lid)
            if x is not None and _rid(x) not in ids:
                parts.append(f"# Granted language {_rid(x)}\n" + dump(x.model_dump(by_alias=True, exclude_none=True,
                                                                                      mode="json")))
                ids.add(_rid(x))
    for rid in referenced(rules, o or f or e, ids):
        kind, eid = rid.split(":")[1:3]
        x = rules.get(kind, eid)
        data = _entry_summary(x) if kind in ("class", "species", "background") else \
            {"rules_id": rid, **x.model_dump(by_alias=True, exclude_none=True, mode="json")}
        parts.append(f"# Named in the entry: {rid}\n" + dump(data))
        ids.add(rid)
    text1, ids1 = static_layer(rules)
    what = f"the {'card' if slot == 'card' else 'library guide section'} for {rules_id}"
    text3 = section_layer(slot, {**spec, "purpose": spec["purpose"] + f": {what}"}, [rules_id], [])
    all_ids = sorted(ids | set(ids1))
    shareable = all(_shippable(rules, x) for x in all_ids)
    layers = [Layer("static", text1, True)] + ([Layer("class", owner, True)] if owner else []) + [
        Layer("subject", "\n\n".join(parts) + "\n", True), Layer("task", task_layer(spec["task"]), True),
        Layer("section", text3, False)]
    return Pack(rules_id, spec["task"], slot, layers, Holds(), all_ids, [rules_id], shareable, [], 0)


ITALIC = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")
REFERENCED_KINDS = ("spell", "feat", "language", "class", "species", "background")


def _granted_languages(e) -> list:
    """Language ids an entry (or its traits / features) grants by name: grants.languages strings."""
    out = []
    for obj in [e, *(getattr(e, "features", []) or []), *(getattr(e, "traits", []) or [])]:
        g = getattr(obj, "grants", None)
        out += [x for x in (getattr(g, "languages", None) or []) if isinstance(x, str)]
    return sorted(set(out))


def referenced(rules, obj, have) -> list:
    """rules_ids of the whole entries (spells, feats, languages, classes, species, backgrounds) the
    entry's text names, by their exact name ("two Druid cantrips", "the Skilled feat", a spell in a
    table), that the pack doesn't hold yet. A name inside a longer Title-Case phrase ("Character
    Creation") isn't one; damage types and other rules vocabulary are no entries."""
    from .validators import CAP_RUN, VOCAB, _apos, _lexicon_re, lexicon
    lex = lexicon(rules)
    lex = {n: {r for r in rids if "/" not in r and r.split(":")[1] in REFERENCED_KINDS} for n, rids in lex.items()}
    lex = {n: r for n, r in lex.items() if r and n not in VOCAB}
    if not lex:
        return []
    pat = _lexicon_re(lex)
    out = set()
    d = obj.model_dump(by_alias=True, exclude_none=True, mode="json") if hasattr(obj, "model_dump") else obj

    def walk(v):
        if isinstance(v, str):
            s = _apos(v.replace("*", " "))
            runs = list(CAP_RUN.finditer(s))
            for m in pat.finditer(s):
                run = next((r for r in runs if r.start() <= m.start() and m.end() <= r.end()), None)
                if run is not None and run.group(0) != m.group(0) and run.group(0) not in lex:
                    continue
                out.update(lex[m.group(0)])
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(d)
    return sorted(out - set(have))


def _named_spells(rules, obj) -> set:
    """Spell ids the entry's text names in italics, the SRD's way of naming a spell ("You always
    have the *Hunter’s Mark* spell prepared"): the rules data has no structured grant for them."""
    out = set()
    d = obj.model_dump(by_alias=True, exclude_none=True, mode="json") if hasattr(obj, "model_dump") else obj

    def walk(v):
        if isinstance(v, str):
            for m in ITALIC.finditer(v):
                sp = rules.by_name("spell", m.group(1).strip()) or rules.by_name("spell", m.group(1).strip().replace("’", "'"))
                if sp is not None:
                    out.add(sp.id)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(d)
    return out


def _collect_spells(obj, out: set):
    """Spell ids an entry grants or always prepares (cantrip grants, always_prepared tables)."""
    d = obj.model_dump(by_alias=True, exclude_none=True, mode="json") if hasattr(obj, "model_dump") else obj
    def walk(v, key=None):
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "always_prepared" and isinstance(x, dict):
                    for ids in x.values():
                        out.update(i for i in ids if isinstance(i, str))
                elif k == "cantrips" and isinstance(x, list):
                    for i in x:
                        if isinstance(i, str):
                            out.add(i)
                        elif isinstance(i, dict):
                            out.update(j for j in i.get("from", []) if isinstance(j, str))
                else:
                    walk(x, k)
        elif isinstance(v, list):
            for x in v:
                walk(x, key)
    walk(d)
