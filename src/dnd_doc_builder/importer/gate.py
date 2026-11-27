"""D17, the page gate: what of a player's PDF may go to the Claude API, and how.

Before any call, every page of a `--from` file is split out (pypdf) and judged, fail-closed:

  pdf                     selected; no withheld name in its text or in any widget / annotation value on it;
                          no filled widgets; no raster image: its text layer is its content. Sent as a
                          one-page PDF (a `document` block), with a receipt (below)
  text-only               selected, but a withheld name, filled widgets or an image: sent as its text
                          layer and widget values, every line naming a withheld name removed
  not sent: empty text    no text layer and no values (a scan): never sent
  not sent: form          a page of a form the form readers read (their values are the source)
  not sent: secret        a page the plan marks secret (F14)
  not sent: not selected  a page no import area uses

A file under the private books folder, or with the PHB's sha256, is refused outright.

The receipt (F15): the consent scan reads only a request's text, and a page image can't be scanned or
scrubbed. So the gate records the sha256 of every one-page PDF it passed, and the client refuses any
`document` block whose bytes have no receipt (`check_documents`, called from Client._guard, replays
included).
"""
from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path

from ..generation.consent import ConsentError, name_pattern
from ..paths import resources_dir

RECEIPTS: set[str] = set()          # sha256 of every one-page PDF the gate passed in this process


@dataclass
class Page:
    file: str                       # the file's name (as the review sheet shows it)
    page: int                       # 1-based
    result: str                     # pdf | text-only | not sent: <why>
    text: str = ""                  # what is sent as text (text-only), or the page's text layer (pdf)
    lines_removed: int = 0
    sha256: str = ""                # of the one-page PDF (pdf)
    pdf: bytes | None = field(default=None, repr=False)
    widgets: int = 0                # filled widgets on the page
    image: bool = False

    @property
    def sent(self) -> bool:
        return self.result in ("pdf", "text-only")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _phb_sha() -> set[str]:
    from ..content_yaml import load
    out = set()
    for p in (resources_dir() / "private" / "rules").glob("*/_dataset.yaml"):
        data = load(p).data or {}
        for k in ("pdf_sha256", "sha256", "book_sha256"):
            if data.get(k):
                out.add(str(data[k]))
    return out


def refuse_books(path: Path):
    """A file under private/books/, or one with the sha256 of a book the private layer was built from,
    never goes near the API."""
    path = Path(path).resolve()
    books = (resources_dir() / "private" / "books").resolve()
    if books in path.parents:
        raise ConsentError(f"{path.name}: a file under private/books/ is never sent (D17)")
    if sha256(path.read_bytes()) in _phb_sha():
        raise ConsentError(f"{path.name}: this is a private book (its sha256 matches): never sent (D17)")


def _has_image(xobjects, depth=0) -> bool:
    for _, v in (xobjects or {}).items():
        o = v.get_object()
        if o.get("/Subtype") == "/Image":
            return True
        if o.get("/Subtype") == "/Form" and depth < 4:
            if _has_image((o.get("/Resources") or {}).get("/XObject"), depth + 1):
                return True
    return False


def widget_values(page) -> list[tuple[str, str]]:
    """(field name, value) of every widget or annotation on a page that holds text: its /V (or its
    parent's), or an annotation's /Contents."""
    out = []
    for a in page.get("/Annots") or []:
        a = a.get_object()
        t, v = a.get("/T"), a.get("/V")
        par = a.get("/Parent")
        if par is not None:
            par = par.get_object()
            t = t if t is not None else par.get("/T")
            v = v if v is not None else par.get("/V")
        if v not in (None, "", "/Off"):
            out.append((str(t or ""), str(v)))
        elif a.get("/Contents"):
            out.append((str(t or a.get("/Subtype") or ""), str(a.get("/Contents"))))
    return out


def gate_file(path, withheld, select=None, secret=(), form=False) -> list[Page]:
    """Every page of `path`, judged. select: the 1-based pages an area uses (None: all); secret: pages
    never sent; form: the file is read by a form reader (its pages are never sent)."""
    from pypdf import PdfReader, PdfWriter
    path = Path(path)
    refuse_books(path)
    pat = name_pattern(withheld)
    r = PdfReader(str(path))
    out = []
    for i, p in enumerate(r.pages, 1):
        text = p.extract_text() or ""
        vals = widget_values(p)
        image = _has_image((p.get("/Resources") or {}).get("/XObject"))
        filled = sum(1 for _, v in vals if v and v != "/Off")
        pg = Page(path.name, i, "", widgets=filled, image=image)
        if form:
            pg.result = "not sent: form"
        elif i in set(secret):
            pg.result = "not sent: secret"
        elif select is not None and i not in set(select):
            pg.result = "not sent: not selected"
        elif not text.strip() and not vals:
            pg.result = "not sent: empty text"
        else:
            lines = text.splitlines() + [f"{n}: {v}" for n, v in vals]
            hit = pat is not None and any(pat.search(x) for x in lines)
            if not hit and not filled and not image:
                w = PdfWriter()
                w.add_page(p)
                buf = io.BytesIO()
                w.write(buf)
                pg.pdf = buf.getvalue()
                pg.sha256 = sha256(pg.pdf)
                pg.text = text
                pg.result = "pdf"
                RECEIPTS.add(pg.sha256)
            else:
                kept = [x for x in lines if pat is None or not pat.search(x)]
                pg.lines_removed = len(lines) - len(kept)
                pg.text = "\n".join(kept)
                pg.result = "text-only"
        out.append(pg)
    return out


def scrub_text(text: str, withheld) -> tuple[str, int]:
    """A form field's text with every line naming a withheld name removed: (text, lines removed)."""
    pat = name_pattern(withheld)
    lines = str(text).splitlines()
    kept = [x for x in lines if pat is None or not pat.search(x)]
    return "\n".join(kept), len(lines) - len(kept)


def document_block(pg: Page) -> dict:
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                           "data": base64.b64encode(pg.pdf).decode("ascii")}}


def check_documents(request: dict):
    """Raise ConsentError for any `document` block in the request whose bytes the gate didn't pass."""
    for m in request.get("messages") or []:
        c = m.get("content")
        for b in c if isinstance(c, list) else []:
            if isinstance(b, dict) and b.get("type") == "document":
                src = b.get("source") or {}
                data = src.get("data")
                if src.get("type") != "base64" or not data:
                    raise ConsentError("a document block that isn't a gated base64 PDF page: refused (D17)")
                if sha256(base64.b64decode(data)) not in RECEIPTS:
                    raise ConsentError("a document block without a gate receipt: refused (D17; nothing was sent)")
