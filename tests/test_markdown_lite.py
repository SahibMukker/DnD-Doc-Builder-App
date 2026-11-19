"""Markdown-lite (markdown_lite.md_to_rl / plain) and the two markup allowlists."""
import pytest
from reportlab.platypus import Paragraph

import story
from dnd_doc_builder import v2_lib
from dnd_doc_builder.markdown_lite import (SUBHEAD_CLOSE, SUBHEAD_OPEN, GuardedParagraph, Markup, MarkdownError,
                                           MarkupError, check_content_markup, check_paragraph_markup, md_to_rl, plain)


# ---------------------------------------------------------------- each rule
@pytest.mark.parametrize("md, rl", [
    ("plain text", "plain text"),
    ("**bold** text", "<b>bold</b> text"),
    ("*italic* text", "<i>italic</i> text"),
    ("** spaced **", "<b> spaced </b>"),                 # asterisks toggle regardless of spacing
    ("a*b*c", "a<i>b</i>c"),
    ("**bold *and italic* inside**", "<b>bold <i>and italic</i> inside</b>"),
    ("*italic **and bold** inside*", "<i>italic <b>and bold</b> inside</i>"),
    ("line one\nline two", "line one<br/>line two"),
    ("windows\r\nnewline", "windows<br/>newline"),
    (r"a \* literal", "a * literal"),
    (r"a \\ backslash", "a \\ backslash"),
    ("D&D, a < b, c > d", "D&amp;D, a &lt; b, c &gt; d"),
    ("· • × → & directly", "· • × → &amp; directly"),
    ("& alone; and &", "&amp; alone; and &amp;"),
    ("", ""),
])
def test_rules(md, rl):
    assert md_to_rl(md) == rl


def test_templates_are_opaque_and_results_escaped():
    vals = {"5 * level": 20, "name": "<b>Ann & *Bo*</b>", "x": "**y**"}
    assert md_to_rl("{{5 * level}} HP", fill=vals.get) == "20 HP"
    assert md_to_rl("**{{name}}**", fill=vals.get) == "<b>&lt;b&gt;Ann &amp; *Bo*&lt;/b&gt;</b>"
    assert md_to_rl("{{x}}", fill=vals.get) == "**y**"          # results are never parsed
    assert md_to_rl("{{5 * level}}") == "{{5 * level}}"          # no fill: kept as text


def test_markup_values_are_inserted_as_is():
    assert md_to_rl("{{d}} rest", fill=lambda e: Markup("<b>A</b> and <b>B</b>")) == "<b>A</b> and <b>B</b> rest"
    with pytest.raises(MarkupError):
        md_to_rl("{{d}}", fill=lambda e: Markup("<img src='x'/>"))


# ---------------------------------------------------------------- strict errors
@pytest.mark.parametrize("md, problem", [
    ("**unclosed", "unmatched **"),
    ("*unclosed", "unmatched *"),
    ("***x***", "ambiguous"),
    ("****", "ambiguous"),
    ("**a *b** c*", "overlapping"),
    ("<b>old</b>", "looks like a markup tag"),
    ("</i>", "looks like a markup tag"),
    ("x<br/>y", "looks like a markup tag"),
    ("<font color='red'>x</font>", "looks like a markup tag"),
    ("<img src='x'/>", "looks like a markup tag"),
    ("a &middot; b", "looks like an entity"),
    ("&amp;", "looks like an entity"),
    ("&#183;", "looks like an entity"),
    ("&#xB7;", "looks like an entity"),
    (r"bad \n escape", "unknown escape"),
    ("trailing \\", "unknown escape"),
    ("{{unclosed", "unclosed {{"),
    ("{{ }}", "empty {{ }}"),
    ("stray }}", "without a matching {{"),
])
def test_strict_errors(md, problem):
    with pytest.raises(MarkdownError) as e:
        md_to_rl(md)
    assert problem in str(e.value)


def test_not_text():
    with pytest.raises(MarkdownError):
        md_to_rl(4)


# ---------------------------------------------------------------- plain fields
def test_plain():
    assert plain("DC {{dc}} | a & b", fill={"dc": 15}.get) == "DC 15 | a & b"
    for bad in ("<b>x</b>", "a &middot; b", "{{x", "x }}"):
        with pytest.raises(MarkdownError):
            plain(bad, fill=str)


# ---------------------------------------------------------------- converter equivalence
@pytest.mark.parametrize("rl, md", [
    ("Longsword &middot; Toll the Dead &middot; Bless", "Longsword · Toll the Dead · Bless"),
    ("&bull; <b>Focus:</b> your charm", "• **Focus:** your charm"),
    ("D&amp;D 2024 rules", "D&D 2024 rules"),
    ("<b>Core</b> = always.<br/><b>(D)</b> = domain.", "**Core** = always.\n**(D)** = domain."),
    ("<i>why</i>, not <i>what</i>", "*why*, not *what*"),
])
def test_same_fragments_as_the_original(rl, md):
    """md_to_rl(new) parses to the same ReportLab fragments as the original markup."""
    a = story.frags(Paragraph(rl, v2_lib.body))
    b = story.frags(Paragraph(md_to_rl(md), v2_lib.body))
    assert a == b


# ---------------------------------------------------------------- allowlists
FORBIDDEN = [
    "<img src='a.png'/>", "<a href='http://x'>x</a>", "<link href='x'>x</link>", "<onDraw name='f'/>",
    "<seq id='x'/>", "<seqreset/>", "<span style='x'>x</span>", "<para>x</para>", "<strike>x</strike>",
    "<u>x</u>", "<super>x</super>", "<sub>x</sub>", "<greek>x</greek>", "<unichar name='x'/>",
    "<index item='x'/>", "<br clear='all'/>", "<font href='x'>x</font>", "<font face='Evil'>x</font>",
    "<font color='red' onDraw='f'>x</font>", "<font size='9; x'>x</font>", "<b onclick='x'>x</b>",
    "<font>x</font>", "a < b", "&nbsp2;",
]


@pytest.mark.parametrize("bad", FORBIDDEN)
def test_content_allowlist_rejects(bad):
    with pytest.raises(MarkupError):
        check_content_markup(bad)


@pytest.mark.parametrize("bad", FORBIDDEN)
def test_paragraph_allowlist_rejects(bad):
    with pytest.raises(MarkupError):
        check_paragraph_markup(bad)
    with pytest.raises(MarkupError):
        GuardedParagraph(bad, v2_lib.body)


def test_content_allowlist_accepts():
    check_content_markup("<b>a</b> <i>b</i><br/>&amp; &lt; &gt;")
    check_content_markup(f"{SUBHEAD_OPEN}Elias in one sentence{SUBHEAD_CLOSE}")
    for engine_only in ("<font color='#2E5A4C'>x</font>", "&middot;", "&bull;"):
        with pytest.raises(MarkupError):
            check_content_markup(engine_only)


def test_paragraph_allowlist_accepts_engine_markup():
    for ok in ("<font color='#2E5A4C'><b>Proficient</b></font>", "<font face='Head' size='10.5'>Bless</font>",
               "<font name='Head' size='12.5' color='#7A3E5E'>x</font>", "a &middot; b &bull; &amp;", "x<br/>y"):
        check_paragraph_markup(ok)


def test_guarded_paragraph_checks_bullet_text():
    with pytest.raises(MarkupError):
        GuardedParagraph("x", v2_lib.bullet, bulletText="<img src='x'/>")


def test_layout_kits_use_the_guard():
    from dnd_doc_builder import guide_lib
    assert v2_lib.Paragraph is GuardedParagraph and guide_lib.Paragraph is GuardedParagraph
    with pytest.raises(MarkupError):
        v2_lib.P("<img src='x'/>")
