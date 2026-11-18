"""fill-official --diff: lists every field where the player's sheet differs from the data.

Elias's edited_sheet.pdf is his level 3 sheet, so it already differs from the level 4 data in
many fields. Changing one more field in a temp copy must add exactly that field to the diff.
"""
import shutil

from pypdf import PdfReader, PdfWriter

from conftest import EDITED_SHEET, LIVE_DATA
from dnd_doc_builder.cli import main
from dnd_doc_builder.common import Character
from dnd_doc_builder.fill_official import diff_official

FIELD, TYPED = "CharacterName", "Elias Lumary"


def set_field(src, dst, name, value):
    w = PdfWriter(clone_from=PdfReader(src))
    for page in w.pages:
        if any(a.get_object().get("/T") == name for a in page.get("/Annots", [])):
            w.update_page_form_field_values(page, {name: value}, auto_regenerate=False)
    with open(dst, "wb") as f:
        w.write(f)
    assert PdfReader(dst).get_fields()[name].get("/V") == value
    return dst


def test_diff_reports_exactly_the_changed_field(resources, skill_workdir, tmp_path):
    ch = Character(resources / LIVE_DATA, library_dirs=[skill_workdir / "library"],
                   campaign_dirs=[skill_workdir / "campaigns"])
    original = shutil.copy2(resources / EDITED_SHEET, tmp_path / "edited_sheet.pdf")
    _, before = diff_official(ch, template=original)
    assert not any(d.startswith(f"--- {FIELD!r}") for d in before), "pick a field the sheet and data agree on"

    changed = set_field(original, tmp_path / "edited_sheet_changed.pdf", FIELD, TYPED)
    _, after = diff_official(ch, template=changed)
    added = [d for d in after if d not in before]
    assert added == [f"--- {FIELD!r}\n  sheet: {TYPED}\n  data:  Elias Lumeri"]
    assert [d for d in before if d not in after] == []


def test_cli_diff(resources, skill_workdir, tmp_path, capsys):
    changed = set_field(resources / EDITED_SHEET, tmp_path / "edited_sheet.pdf", FIELD, TYPED)
    ch = Character(resources / LIVE_DATA)
    _, expected = diff_official(ch, template=changed)
    main(["fill-official", str(resources / LIVE_DATA), "--diff", "--template", str(changed),
          "--library", str(skill_workdir / "library"), "--campaigns", str(skill_workdir / "campaigns")])
    out = capsys.readouterr().out
    assert f"--- {FIELD!r}\n  sheet: {TYPED}" in out
    assert out.rstrip().endswith(f"{len(expected)} differences (template: edited_sheet.pdf)")
    assert not list(tmp_path.glob("*Character_Sheet*.pdf")), "--diff must not write a sheet"
