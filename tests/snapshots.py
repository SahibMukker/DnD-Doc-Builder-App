"""Story snapshots: recorded stories (story.py) saved as JSON, the reference the YAML content is
compared against now that the Python content path is gone.

Elias's snapshots hold his private text, so they live in the resources folder
(content-1b/snapshots/), never in the repo. The fixture character's snapshot (tests/fixtures/)
is invented and committed.

    python -m pytest --update-snapshots     rewrite every snapshot from the current build

A snapshot file: {"v2": {...}, "guide": {...}} as recorded, plus "spans" (block spans, for
locating a difference). Only the documents are compared.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import story

DOCS = ("v2", "guide")


def payload(rec) -> dict:
    out = {d: rec[d] for d in DOCS if d in rec}
    spans = getattr(rec, "spans", None)
    if spans:
        out["spans"] = spans
    return out


def write(path: Path, rec) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(story.dumps(payload(rec)) + "\n", encoding="utf-8", newline="\n")


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def digest(rec) -> str:
    """sha256 of the recorded documents (no spans), for snapshots too many to keep whole."""
    return hashlib.sha256(story.dumps({d: rec[d] for d in DOCS if d in rec}).encode("utf-8")).hexdigest()


def compare(path: Path, rec, update: bool) -> list[str]:
    """Differences between a recording and its snapshot, located by block; [] when equal.
    update=True writes the snapshot instead."""
    if update:
        write(path, rec)
        return []
    if not path.exists():
        return [f"{path} is missing (run: python -m pytest --update-snapshots)"]
    snap = read(path)
    out = []
    for d in DOCS:
        if d not in rec and d not in snap:
            continue
        if (d in rec) != (d in snap):
            out.append(f"{d}: in {'the build' if d in rec else 'the snapshot'} only")
            continue
        spans = getattr(rec, "spans", {}).get(d)
        for line in story.diff(snap[d], rec[d]):
            path_, _, rest = line.partition(": ")
            out.append(f"{d}: {story.locate(path_, spans)}: {rest}")
    return out
