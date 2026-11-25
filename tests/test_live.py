"""Live tests (D8): real API calls, skipped unless `pytest -m live`. They write nothing in the library
or the fixtures (no --write) and cost a few cents. The ledger is the real one (spend is spend).

- one SRD card;
- one Wren section, which also checks the prompt cache: its V6 claim check sends the same system
  layers right after the section's call, so it must read them from the cache."""
from __future__ import annotations

import os

import pytest

from dnd_doc_builder.cli import main
from dnd_doc_builder.generation import ledger as L

pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def live_mode(monkeypatch):
    monkeypatch.setenv("DND_GEN_MODE", "live")
    monkeypatch.delenv("DND_GEN_LEDGER", raising=False)
    monkeypatch.setenv("DND_GEN_STEP", os.environ.get("DND_GEN_STEP") or "live-tests")


def _new_lines(before):
    return L.read()[before:]


def test_one_live_card():
    before = len(L.read())
    assert main(["claude", "card", "srd-5.2.1:class:ranger/extra-attack", "--mode", "live"]) == 0
    lines = _new_lines(before)
    assert lines and lines[-1]["outcome"] == "ok" and lines[-1]["task"] == "card"


def test_one_live_wren_section_reads_the_cache():
    before = len(L.read())
    assert main(["claude", "guide", "wren-example", "--section", "v2.concentration", "--mode", "live"]) == 0
    lines = _new_lines(before)
    checks = [x for x in lines if x["task"] == "claim-check"]
    assert checks and all(x["cache_read_input_tokens"] > 0 for x in checks), lines
