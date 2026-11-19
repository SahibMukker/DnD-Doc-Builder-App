"""The one-off Phase 1b converter's pure parts (tools/convert_1b): symbolic templates and
markup -> Markdown-lite. No character text here."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.convert_1b.sym import Dim, Sym, SymCharacter, sgn  # noqa: E402
from tools.convert_1b.text import ConvertError, rl_to_md  # noqa: E402


def test_symbolic_numbers_become_templates():
    ch = SymCharacter(None)
    w = ch.mod.wis
    assert f"DC {ch.dc}" == "DC {{dc}}"
    assert f"{9 + w + 3}" == "{{9 + mod.wis + 3}}"
    assert f"{4.5 + w:g}" == "{{num(4.5 + mod.wis)}}"
    assert f"{2.5 * ch.pb:g}" == "{{num(2.5 * pb)}}"
    assert f"{5 * ch.level}" == "{{5 * level}}"
    assert f"{ch.score.str * 15}" == "{{score.str * 15}}"
    assert f"{sgn(ch.atk)}" == "{{sgn(atk)}}"
    assert f"{ch.spellcasting['slots'][1]}" == "{{slots[1]}}"
    assert f"{ch.spellcasting['prepared_count']}" == "{{prepared}}"
    assert f"{(ch.pb + 1) * 2}" == "{{(pb + 1) * 2}}"
    assert f"{10 - (ch.pb - 1)}" == "{{10 - (pb - 1)}}"
    assert sgn(3) == "+3"
    with pytest.raises(AttributeError):
        ch.hp_max
    with pytest.raises(TypeError):
        bool(ch.dc)


def test_dims():
    CW, inch = Dim("CW"), Dim("inch")
    assert (0.55 * CW).length() == "0.55cw" and (3.2 * inch).length() == "3.2in" and (3 * inch).length() == "3in"


@pytest.mark.parametrize("rl, md", [
    ("<b>Focus:</b> a &middot; b &bull; c &amp; d", "**Focus:** a · b • c & d"),
    ("x<br/>y", "x\ny"),
    ("<i>why</i>", "*why*"),
    ("2 * 3 \\ 4", "2 \\* 3 \\\\ 4"),
    ("{{5 * level}} HP", "{{5 * level}} HP"),
    ("<b>a</b><b>b</b>", "**ab**"),
])
def test_rl_to_md(rl, md):
    assert rl_to_md(rl) == md


def test_rl_to_md_refuses_other_markup():
    with pytest.raises(ConvertError):
        rl_to_md("<font color='red'>x</font>")
