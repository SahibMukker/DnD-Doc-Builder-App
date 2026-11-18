"""The four "identical" checks for a rebuilt PDF against an approved one.

Each check returns a list of problems; an empty list means the check passed. Problems name the
first page or field that differs so a failing test says where to look.

Byte-for-byte comparison is deliberately not one of the checks: the approved PDFs embed creation
dates and document IDs.
"""
from __future__ import annotations

import difflib
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageChops
from pypdf import PdfReader

# Fixed render resolution for the pixel check. 100 DPI renders a letter page at 850 x 1100 px:
# enough to catch a moved word or a changed digit, quick enough for ~50 pages.
RENDER_DPI = 100

# Pixel-exact: no tolerance. If one is ever needed it must be set here explicitly, with the reason.
PIXEL_TOLERANCE = 0

MAX_REPORTED = 5


def page_count(path: Path) -> int:
    return len(PdfReader(path).pages)


def page_texts(path: Path) -> list[str]:
    return [p.extract_text() for p in PdfReader(path).pages]


def form_fields(path: Path) -> dict[str, str | None]:
    """Fully qualified field name -> value (/V) as a string, None when unset."""
    fields = PdfReader(path).get_fields() or {}
    return {name: (None if f.get("/V") is None else str(f.get("/V"))) for name, f in fields.items()}


def render_pages(path: Path, dpi: int = RENDER_DPI) -> list[Image.Image]:
    """Render every page, with the form initialised so filled fields are drawn."""
    pdf = pdfium.PdfDocument(str(path))
    try:
        pdf.init_forms()
        out = []
        for i in range(len(pdf)):
            page = pdf[i]
            out.append(page.render(scale=dpi / 72, may_draw_forms=True).to_pil().convert("RGB"))
            page.close()
        return out
    finally:
        pdf.close()


# ---------------------------------------------------------------- the four checks
def check_page_count(built: Path, approved: Path) -> list[str]:
    a, b = page_count(built), page_count(approved)
    return [] if a == b else [f"page count: built {a}, approved {b}"]


def check_text(built: Path, approved: Path) -> list[str]:
    a, b = page_texts(built), page_texts(approved)
    problems = []
    if len(a) != len(b):
        problems.append(f"page count differs ({len(a)} vs {len(b)}); comparing the first {min(len(a), len(b))} pages")
    for i, (ta, tb) in enumerate(zip(a, b), start=1):
        if ta != tb:
            diff = list(difflib.unified_diff(tb.splitlines(), ta.splitlines(), "approved", "built", lineterm="", n=1))
            problems.append(f"page {i} text differs:\n  " + "\n  ".join(diff[:20]))
            if len(problems) >= MAX_REPORTED:
                break
    return problems


def check_fields(built: Path, approved: Path) -> list[str]:
    a, b = form_fields(built), form_fields(approved)
    problems = []
    for name in sorted(set(b) - set(a)):
        problems.append(f"field missing from built: {name!r}")
    for name in sorted(set(a) - set(b)):
        problems.append(f"extra field in built: {name!r}")
    for name in sorted(set(a) & set(b)):
        if a[name] != b[name]:
            problems.append(f"field {name!r}: built {a[name]!r:.120}, approved {b[name]!r:.120}")
    if len(problems) > MAX_REPORTED * 4:
        problems = problems[: MAX_REPORTED * 4] + [f"... and {len(problems) - MAX_REPORTED * 4} more"]
    return problems


def _diff_pixels(a: Image.Image, b: Image.Image) -> int:
    diff = ImageChops.difference(a, b).convert("L")
    if diff.getbbox() is None:
        return 0
    return sum(diff.point(lambda v: 255 if v > 0 else 0).histogram()[255:])


def check_pixels(built: Path, approved: Path, debug_dir: Path | None = None) -> list[str]:
    """Pixel comparison of every page. On a mismatch, saves built / approved / diff PNGs."""
    a, b = render_pages(built), render_pages(approved)
    problems = []
    if len(a) != len(b):
        problems.append(f"page count differs ({len(a)} vs {len(b)}); comparing the first {min(len(a), len(b))} pages")
    for i, (ia, ib) in enumerate(zip(a, b), start=1):
        if ia.size != ib.size:
            problems.append(f"page {i}: size {ia.size} vs {ib.size}")
            continue
        n = _diff_pixels(ia, ib)
        if n > PIXEL_TOLERANCE:
            msg = f"page {i}: {n} pixels differ ({n / (ia.width * ia.height):.4%}), bbox {ImageChops.difference(ia, ib).getbbox()}"
            if debug_dir is not None:
                debug_dir.mkdir(parents=True, exist_ok=True)
                stem = f"{built.stem}_p{i:02d}"
                ia.save(debug_dir / f"{stem}_built.png")
                ib.save(debug_dir / f"{stem}_approved.png")
                ImageChops.invert(ImageChops.difference(ia, ib)).save(debug_dir / f"{stem}_diff.png")
                msg += f" (PNGs in {debug_dir})"
            problems.append(msg)
    return problems


CHECKS = {
    "page_count": check_page_count,
    "text": check_text,
    "fields": check_fields,
    "pixels": check_pixels,
}
