"""Phase 3c step 5: the two imported characters' exact mixed-edition warnings, and that the resolver shows
0 conflicts and 0 rulings needed (every call the rules data can't make is a recorded ruling). The names
and expectations are private: read at run time from the resources folder; skipped without it."""
from __future__ import annotations

import pytest

from dnd_doc_builder.characters.models import CharacterFile
from dnd_doc_builder.characters.resolve import resolve
from dnd_doc_builder.content_yaml import load
from dnd_doc_builder.paths import resources_dir
from dnd_doc_builder.rules.loader import load_rules

C1B = resources_dir() / "content-1b"
EXPECTED = C1B / "mixed-edition-expected.yaml"
pytestmark = pytest.mark.skipif(not EXPECTED.exists(), reason="private expectations not present")


def _expected() -> dict:
    return load(EXPECTED).data if EXPECTED.exists() else {}


@pytest.mark.parametrize("slug", sorted(_expected()) or ["none"])
def test_the_exact_mixed_edition_warnings(slug):
    want = _expected()[slug]
    folder = C1B / "characters" / slug
    c = CharacterFile.model_validate(load(folder / "character.yaml").data)
    rules = load_rules(private=[resources_dir() / "private" / "rules"], campaign=C1B / "campaigns" / c.campaign,
                       character=folder)
    r = resolve(c, rules)
    assert r.edition_notes == want["edition_notes"]
    assert r.conflicts == [] and r.rulings_needed == []
    assert sorted(x.split(": asked of")[0] for x in r.rulings_pending) == sorted(want["rulings_pending"])
    assert sorted(x.key for x in r.open) == sorted(want["open_choices"])
