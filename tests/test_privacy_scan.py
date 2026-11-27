"""Phase 3b step 14: the privacy scan of every committed file (`git ls-files`).

- The API key: no committed file holds it (from ANTHROPIC_API_KEY or .env, never printed), nor anything
  shaped like an Anthropic key.
- The real people and the campaign: the other party characters' names and slugs, the players' and the
  DM's names, the campaign's party roster, its terms and its homebrew rules' names, all read at run
  time from the resources folder (the consent register and the campaign layer), never written here.
  The owner's own character and the registry key ("Sallow", `homebrew-sallow`) are exempt.
- Private rules_ids (`phb-2014`, `phb-2024`, `vrgr`, `ftod`, `xge`, `homebrew-sallow`): only in the files on
  ALLOWLIST, at most as many as there: the files that held them before 3b, and one 3b test (below).
Skips without the resources folder or git.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from dnd_doc_builder.content_yaml import load
from dnd_doc_builder.paths import REPO_DIR, resources_dir

PRIVATE_ID = re.compile(r"\b(?:phb-2014|phb-2024|vrgr|ftod|xge|homebrew-sallow):[a-z]+:")     # xge: 3c step 4
ALLOWLIST = {                       # file: how many private rules_ids it may hold
    # before 3b (Phase 2 / 3a): examples in the docs and models, tests that skip without the private layer
    "docs/DATA_FORMAT.md": 5, "docs/character.schema.json": 6, "src/dnd_doc_builder/characters/check.py": 1,
    "src/dnd_doc_builder/characters/models.py": 6, "tests/test_characters.py": 4, "tests/test_resolve.py": 24,
    "tests/test_rules_format.py": 1, "tests/test_validate.py": 2,
    # 3b: an invented feat filed under a private source key, to test that a private card pack isn't shareable
    "tests/test_generation_pack.py": 2,
}
OWNER_SLUG = "elias-lumeri"
EXEMPT = {"sallow", "homebrew-sallow"}


def committed() -> list[Path]:
    if shutil.which("git") is None:
        pytest.skip("no git")
    out = subprocess.run(["git", "ls-files"], cwd=REPO_DIR, capture_output=True, text=True, check=True).stdout
    return [REPO_DIR / f for f in out.split("\n") if f]


def texts():
    for p in committed():
        try:
            yield p, p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):        # binaries (PDFs, fonts, PNGs)
            continue


def _forms(value: str) -> set[str]:
    """A name or term and its parts (invented examples): "Rivermouth (north shore, Fenmark region)" gives
    Rivermouth and Fenmark; "the grey (the 'ash cough')" gives "the grey" and "ash cough"; "Pat (DM)"
    gives Pat."""
    out = set()
    head = value.split(" (", 1)[0].strip()
    if head:
        out.add(head)
    inner = value[len(head):]
    out |= {q for q in re.findall(r"'([^']+)'", inner)}
    out |= {w for w in re.findall(r"\b[A-Z][a-z]{3,}\b", inner)}
    return {x for x in out if x.lower() not in EXEMPT and len(x) >= 3}


def private_terms() -> set[str]:
    res = resources_dir()
    reg_p, camp_p = res / "private" / "consents.yaml", res / "content-1b" / "campaigns" / "sallow" / "campaign.yaml"
    if not reg_p.exists() or not camp_p.exists():
        pytest.skip("no resources folder (the consent register and the campaign layer)")
    reg = load(reg_p).data
    owner = reg["characters"].get(OWNER_SLUG, {})
    terms, mine = set(), set(owner.get("names") or []) | _forms(owner.get("by") or "")
    for slug, c in reg["characters"].items():
        if slug != OWNER_SLUG:
            terms |= {slug} | set(c.get("names") or []) | _forms(c.get("by") or "")
    for c in reg.get("campaigns", {}).values():
        terms |= _forms(c.get("by") or "")
    camp = load(camp_p).data
    for p in camp.get("party") or []:
        for k in ("character", "player"):
            if p.get(k):
                terms |= _forms(p[k])
    for v in (camp.get("terms") or {}).values() if isinstance(camp.get("terms"), dict) else []:
        terms |= _forms(str(v))
    for f in (camp_p.parent / "rules").rglob("*.yaml"):
        d = load(f).data
        for e in d if isinstance(d, list) else [d]:
            if isinstance(e, dict) and e.get("name"):
                terms |= _forms(e["name"])
    return {t for t in terms if t not in mine and t.split()[0] not in mine}


def test_no_committed_file_names_the_other_players_or_the_campaign():
    terms = private_terms()
    assert terms, "the scan found nothing to look for"
    pat = re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + r")(?![\w-])",
                     re.IGNORECASE)
    hits = [f"{p.relative_to(REPO_DIR)}:{i}" for p, t in texts() for i, line in enumerate(t.splitlines(), 1)
            if pat.search(line)]
    assert hits == [], f"{len(hits)} committed line(s) hold a private name or campaign term: {hits[:10]}"


def test_no_committed_file_holds_the_key():
    from dnd_doc_builder.generation.secrets import NoKeyError, api_key
    shape = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")
    try:
        key = api_key()
    except NoKeyError:
        key = None
    for p, t in texts():
        found = [m.group(0) for m in shape.finditer(t) if "PLANTEDtestKEYnotREAL" not in m.group(0)]   # step 1's fake
        assert not found, f"{p.relative_to(REPO_DIR)} holds something shaped like an API key"
        if key:
            assert key not in t and key[:16] not in t, f"{p.relative_to(REPO_DIR)} holds the API key"


def test_private_rules_ids_only_where_they_were_before_3b():
    counts = {str(p.relative_to(REPO_DIR)).replace(os.sep, "/"): len(PRIVATE_ID.findall(t)) for p, t in texts()}
    over = {f: n for f, n in counts.items() if n and n > ALLOWLIST.get(f, 0)}
    assert over == {}, f"private rules_ids outside the allowlist (or more than it allows): {over}"
