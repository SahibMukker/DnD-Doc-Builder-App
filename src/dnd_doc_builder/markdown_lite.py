"""Markdown-lite: the text format of v2 / guide / library content, turned into ReportLab markup.

Our own small parser, not CommonMark:

  **x**        bold    -> <b>x</b>
  *x*          italic  -> <i>x</i>     (asterisks toggle regardless of spacing)
  newline      line break -> <br/>
  \\*  \\\\      a literal * or \\
  {{ expr }}   a template: opaque to this parser; its RESULT is escaped and never parsed

`&`, `<` and `>` are always escaped. Content has no raw tags and no entities: write · • & directly.
Strict: an unmatched or overlapping * / **, `***`, an unknown backslash escape, an unclosed
`{{`, and anything that looks like a leftover tag (<b>, </i>) or entity (&middot;, &#183;) are
errors (MarkdownError), never silent text.

Two allowlists guard what reaches a ReportLab Paragraph:
  check_content_markup    content after conversion: only <b> <i> <br/> and the subhead font tag
  check_paragraph_markup  every Paragraph the layout kits build (GuardedParagraph): the content
                          tags plus the engine's own <font> tags and a few entities
Anything else (img, a, link, onDraw, seq, ...) raises MarkupError.
"""
import re

from reportlab.platypus import Paragraph


class MarkdownError(ValueError):
    """Text that isn't valid Markdown-lite."""


class MarkupError(ValueError):
    """ReportLab markup outside the allowlist."""


class Markup(str):
    """A template value that is already safe ReportLab markup, made by the engine from escaped
    parts (e.g. common.and_list_bold for `domain_spells_b`). Not escaped again; still checked
    against the allowlist."""


# The one heading font tag a content block may produce (v2 `subhead`).
SUBHEAD_OPEN = "<font face='Head' size='11' color='#2E5A4C'>"
SUBHEAD_CLOSE = "</font>"

_TAG_LIKE = re.compile(r"</?[A-Za-z!?]")
_ENTITY_LIKE = re.compile(r"&(#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")


def escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _err(text, pos, msg):
    line = text.count("\n", 0, pos) + 1
    snippet = text[max(0, pos - 20):pos + 20].replace("\n", "\\n")
    return MarkdownError(f"{msg} (line {line} of the text, near {snippet!r})")


def tokens(text):
    """[("text", s) | ("tpl", expr) | ("b",) | ("i",) | ("br",)], or MarkdownError."""
    if not isinstance(text, str):
        raise MarkdownError(f"expected text, got {type(text).__name__}")
    text = text.replace("\r\n", "\n")
    out, buf = [], []
    i, n = 0, len(text)

    def flush():
        if buf:
            out.append(("text", "".join(buf)))
            buf.clear()

    while i < n:
        c = text[i]
        if c == "\\":
            if i + 1 < n and text[i + 1] in "*\\":
                buf.append(text[i + 1])
                i += 2
                continue
            raise _err(text, i, "unknown escape: only \\* and \\\\ are escapes")
        if text.startswith("{{", i):
            j = text.find("}}", i + 2)
            if j < 0:
                raise _err(text, i, "unclosed {{")
            expr = text[i + 2:j]
            if not expr.strip():
                raise _err(text, i, "empty {{ }}")
            flush()
            out.append(("tpl", expr))
            i = j + 2
            continue
        if text.startswith("}}", i):
            raise _err(text, i, "}} without a matching {{")
        if c == "*":
            j = i
            while j < n and text[j] == "*":
                j += 1
            run = j - i
            if run > 2:
                raise _err(text, i, f"{'*' * run} is ambiguous: use ** for bold, * for italic, \\* for a literal *")
            flush()
            out.append(("b",) if run == 2 else ("i",))
            i = j
            continue
        if c == "\n":
            flush()
            out.append(("br",))
            i += 1
            continue
        if c == "\r":
            raise _err(text, i, "carriage return in text")
        if c == "<" and _TAG_LIKE.match(text, i):
            raise _err(text, i, "looks like a markup tag: content has no tags (use ** and *)")
        if c == "&" and _ENTITY_LIKE.match(text, i):
            raise _err(text, i, "looks like an entity: write the character itself (· • & ...)")
        buf.append(c)
        i += 1
    flush()
    # bold / italic must open and close properly, without overlapping
    stack = []
    for t in out:
        if t[0] in ("b", "i"):
            if stack and stack[-1] == t[0]:
                stack.pop()
            elif t[0] in stack:
                raise MarkdownError(f"overlapping ** and * in {text!r}")
            else:
                stack.append(t[0])
    if stack:
        raise MarkdownError(f"unmatched {'**' if stack[-1] == 'b' else '*'} in {text!r}")
    return out


def md_to_rl(text, fill=None):
    """Markdown-lite -> ReportLab markup. fill(expr) gives a template's value; its result is
    escaped (unless it is Markup). With fill=None templates are kept as `{{expr}}` text.
    The result passes check_content_markup."""
    out, open_ = [], set()
    for t in tokens(text):
        kind = t[0]
        if kind == "text":
            out.append(escape(t[1]))
        elif kind == "tpl":
            if fill is None:
                out.append(escape("{{" + t[1] + "}}"))
            else:
                v = fill(t[1])
                out.append(v if isinstance(v, Markup) else escape(str(v)))
        elif kind == "br":
            out.append("<br/>")
        else:
            tag = kind
            out.append(f"</{tag}>" if tag in open_ else f"<{tag}>")
            open_ ^= {tag}
    rl = "".join(out)
    check_content_markup(rl)
    return rl


def plain(text, fill=None):
    """A plain-text field (drawn with drawString, or PDF metadata): templates filled, nothing else
    parsed. Leftover tags or entities are errors, as in Markdown-lite."""
    if not isinstance(text, str):
        raise MarkdownError(f"expected text, got {type(text).__name__}")
    pos = 0
    out = []
    while True:
        j = text.find("{{", pos)
        chunk = text[pos:] if j < 0 else text[pos:j]
        m = _TAG_LIKE.search(chunk) or _ENTITY_LIKE.search(chunk)
        if m:
            raise _err(text, pos + m.start(), "looks like markup in a plain-text field")
        if "}}" in chunk:
            raise _err(text, pos + chunk.index("}}"), "}} without a matching {{")
        out.append(chunk)
        if j < 0:
            break
        k = text.find("}}", j + 2)
        if k < 0:
            raise _err(text, j, "unclosed {{")
        expr = text[j + 2:k]
        if not expr.strip():
            raise _err(text, j, "empty {{ }}")
        out.append("{{" + expr + "}}" if fill is None else str(fill(expr)))
        pos = k + 2
    return "".join(out)


# ---------------------------------------------------------------- allowlists
_MARKUP_TOKEN = re.compile(r"<[^<>]*>|&[^&;\s<>]*;")
_CONTENT_TAGS = {"<b>", "</b>", "<i>", "</i>", "<br/>"}
_CONTENT_ENTITIES = {"&amp;", "&lt;", "&gt;"}


def _scan(rl, ok, where):
    for m in _MARKUP_TOKEN.finditer(rl):
        if not ok(m.group(0)):
            raise MarkupError(f"{where + ': ' if where else ''}{m.group(0)!r} is not allowed in paragraph text")
    stripped = _MARKUP_TOKEN.sub("", rl)
    if "<" in stripped or ">" in stripped:
        raise MarkupError(f"{where + ': ' if where else ''}stray < or > in paragraph markup: {rl[:80]!r}")


def check_content_markup(rl, where=None):
    """Content after Markdown-lite conversion: only <b>, <i>, <br/>, the subhead font tag, and
    the escapes &amp; &lt; &gt;."""
    _scan(rl, lambda tok: tok in _CONTENT_TAGS or tok in _CONTENT_ENTITIES or tok in (SUBHEAD_OPEN, SUBHEAD_CLOSE), where)
    return rl


_FONT_ATTR = re.compile(r"""\s+(face|name|size|color)=(['"])([A-Za-z0-9#._-]+)\2""")
_FONT_FACES = {"Head", "Head-R", "Body", "Body-B", "Body-I", "Body-BI"}
_ENGINE_ENTITIES = _CONTENT_ENTITIES | {"&middot;", "&bull;", "&quot;", "&apos;", "&nbsp;", "&times;", "&rarr;",
                                        "&mdash;", "&ndash;"}


def _font_ok(tok):
    if not tok.startswith("<font") or not tok.endswith(">"):
        return False
    body = tok[len("<font"):-1]
    pos, seen = 0, set()
    for m in _FONT_ATTR.finditer(body):
        if m.start() != pos:
            return False
        key, val = m.group(1), m.group(3)
        if key in seen:
            return False
        seen.add(key)
        if key in ("face", "name") and val not in _FONT_FACES:
            return False
        if key == "size" and not re.fullmatch(r"\d+(\.\d+)?", val):
            return False
        if key == "color" and not re.fullmatch(r"#[0-9A-Fa-f]{6}|[a-z]+", val):
            return False
        pos = m.end()
    return body[pos:].strip() == "" and bool(seen)


def _engine_ok(tok):
    if tok in _CONTENT_TAGS or tok in _ENGINE_ENTITIES or tok in ("<br>", "</font>"):
        return True
    if re.fullmatch(r"&#[0-9]{1,6};", tok):
        return True
    return _font_ok(tok)


def check_paragraph_markup(rl, where=None):
    """Any Paragraph text the layout kits build: the content tags, the engine's own <font> tags
    (face / name / size / color only, with simple values) and a few entities."""
    _scan(rl, _engine_ok, where)
    return rl


class GuardedParagraph(Paragraph):
    """reportlab Paragraph that refuses markup outside check_paragraph_markup, before parsing it.
    The layout kits (v2_lib, guide_lib) build every paragraph with this class."""

    def __init__(self, text, style=None, bulletText=None, **kw):
        check_paragraph_markup(text if isinstance(text, str) else str(text))
        if bulletText is not None:
            check_paragraph_markup(bulletText)
        super().__init__(text, style, bulletText=bulletText, **kw)
