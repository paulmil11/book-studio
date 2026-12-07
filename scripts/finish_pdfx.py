#!/usr/bin/env python3
"""Finish the PDF/X file Ghostscript wrote from the Typst PDF.

Usage: python3 scripts/finish_pdfx.py typst.pdf ghostscript.pdf

Two fixes, then a check. Rewrites the second file in place.

1. Ghostscript keeps every glyph but drops the parts of each font's
   ToUnicode map that turn one glyph into several letters, so the ligatures
   in "coffee" and "first" would copy and search as "coDee" and "Hrst". The
   printed page is not affected. This copies each font's map from the Typst
   PDF (same glyph codes, matched by font name).
2. Ghostscript marks each page with an ArtBox. Printers' preflight checks
   look for a TrimBox, so every page gets TrimBox and BleedBox equal to the
   5 x 8 in page (there is no bleed) instead.

Then it checks that every page's text matches the Typst PDF.
"""
import sys

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, FloatObject, NameObject


def font_dicts(reader):
    for page in reader.pages:
        fonts = page.get('/Resources', {}).get('/Font', {})
        for ref in fonts.values():
            yield ref.get_object()


def base(font):
    return str(font['/BaseFont']).split('+')[-1]


def page_text(path):
    import fitz
    return [p.get_text() for p in fitz.open(path)]


def main(typst_pdf, gs_pdf):
    maps = {}
    for f in font_dicts(PdfReader(typst_pdf)):
        if '/ToUnicode' in f:
            data = f['/ToUnicode'].get_object().get_data()
            if maps.setdefault(base(f), data) != data:
                sys.exit(f'finish_pdfx: two different maps for {base(f)}')

    writer = PdfWriter(clone_from=gs_pdf)
    done = set()
    for f in font_dicts(writer):
        name = base(f)
        if name in maps and '/ToUnicode' in f and id(f) not in done:
            f['/ToUnicode'].get_object().set_data(maps[name])
            done.add(id(f))
    for page in writer.pages:
        box = ArrayObject(FloatObject(x) for x in page.mediabox)
        page[NameObject('/TrimBox')] = box
        page[NameObject('/BleedBox')] = ArrayObject(box)
        if '/ArtBox' in page:
            del page['/ArtBox']
    writer.pdf_header = PdfReader(gs_pdf).pdf_header
    with open(gs_pdf, 'wb') as fh:
        writer.write(fh)

    a, b = page_text(typst_pdf), page_text(gs_pdf)
    bad = [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(a) != len(b) or bad:
        sys.exit(f'finish_pdfx: text differs from the Typst PDF on pages {bad[:10]}')


if __name__ == '__main__':
    main(*sys.argv[1:])
