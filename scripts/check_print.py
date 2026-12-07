#!/usr/bin/env python3
"""Check the print PDFs against KDP and IngramSpark's interior rules, and
compare their words with the EPUB.

Usage: python3 scripts/check_print.py build/book-print-kdp.pdf \
           build/book-print-ingram.pdf --epub build/book.epub

For each PDF it reports: page size and count, PDF/X version and output
intent, fonts (all embedded, none Type 3), pictures (resolution at the
size printed, grayscale), colors used on the pages, annotations, the
closest any ink comes to each edge, and blank-page runs. Then it lists every
place the printed words differ from the EPUB, the same way compare_text.py
does for two EPUBs. Running heads, page numbers, note numbers and the
contents page are left out of the comparison.

Needs PyMuPDF (pip install pymupdf) and pypdf (pip install pypdf).
"""
import argparse, difflib, os, re, subprocess, sys, unicodedata

import fitz  # PyMuPDF
from pypdf import PdfReader

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare_text  # noqa: E402

IN = 72.0
# the trim size from the design setting in book.yaml (5 x 8 in by default)
import design  # noqa: E402
TRIM = tuple(float(x) * IN for x in design.settings()['trim'].split('x'))
# Ink is measured from a 150 dpi rendering. A letter's tail may reach past
# the type block by design (an italic f at the start of a line does, by
# 1.7 pt), so up to 2 pt is allowed.
TOLERANCE = 2.0  # points

# What each printer asks for (interior, black and white, no bleed). See the
# README for sources.
RULES = {
    'kdp': {'name': 'Amazon KDP', 'outside': 0.25, 'top': 0.25, 'bottom': 0.25,
            'gutter': [(150, 0.375), (300, 0.5), (500, 0.625), (700, 0.75), (828, 0.875)]},
    'ingram': {'name': 'IngramSpark', 'outside': 0.5, 'top': 0.5, 'bottom': 0.5,
               'gutter': [(10000, 0.5)]},
}


def target_of(path):
    return 'ingram' if 'ingram' in os.path.basename(path) else 'kdp'


def fonts(path):
    out = subprocess.run(['pdffonts', path], capture_output=True, text=True).stdout.splitlines()[2:]
    rows = []
    for line in out:
        parts = line.split()
        # name, type..., encoding, emb, sub, uni, object, id
        rows.append({'name': parts[0], 'type': ' '.join(parts[1:-6]), 'emb': parts[-5], 'sub': parts[-4]})
    return rows


def ink_box(page, dpi=150):
    """The box around everything that prints on a page, from a rendering,
    in points: (left, top, right, bottom). None for a blank page."""
    import numpy as np
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    rows = np.where((a < 230).any(axis=1))[0]
    cols = np.where((a < 230).any(axis=0))[0]
    if not len(rows):
        return None
    k = IN / dpi
    return (cols[0] * k, rows[0] * k, (cols[-1] + 1) * k, (rows[-1] + 1) * k)


def check_pdf(path):
    target = target_of(path)
    rules = RULES[target]
    doc = fitz.open(path)
    reader = PdfReader(path)
    problems = []
    n = len(doc)
    print(f'\n== {path}  ({rules["name"]})')

    # size
    sizes = {(round(p.rect.width, 2), round(p.rect.height, 2)) for p in doc}
    trims = {tuple(round(x, 2) for x in p.trimbox) for p in doc}
    has_trim = all('/TrimBox' in p for p in reader.pages)
    print(f'pages: {n}   page size: {", ".join(f"{w/IN:g} x {h/IN:g} in" for w, h in sizes)}'
          f'   trim box: {", ".join(f"{(b[2]-b[0])/IN:g} x {(b[3]-b[1])/IN:g} in" for b in trims)}'
          f'{" on every page" if has_trim else " (missing on some pages)"}')
    if sizes != {TRIM}:
        problems.append(f'page size is not {TRIM[0] / IN:g} x {TRIM[1] / IN:g} in on every page')
    if not has_trim:
        problems.append('a page has no TrimBox')
    if n % 2:
        problems.append('odd page count')

    # PDF/X
    info = reader.trailer['/Info']
    root = reader.trailer['/Root']
    version = open(path, 'rb').read(8).decode('latin1')
    pdfx = info.get('/GTS_PDFXVersion')
    intents = [oi.get_object() for oi in root.get('/OutputIntents', [])]
    print(f'format: {version}, {pdfx or "not PDF/X"}', end='')
    if intents:
        oi = intents[0]
        print(f', output intent {oi.get("/OutputConditionIdentifier")} ({oi.get("/Info")})', end='')
    print(f', title "{info.get("/Title")}", trapped {info.get("/Trapped")}')
    if not pdfx:
        problems.append('not PDF/X')

    # fonts
    fl = fonts(path)
    names = sorted({re.sub(r'^[A-Z]{6}\+', '', f['name']) for f in fl})
    print(f'fonts: {", ".join(names)}')
    for f in fl:
        if f['emb'] != 'yes':
            problems.append(f'font not embedded: {f["name"]}')
        if 'Type 3' in f['type']:
            problems.append(f'Type 3 font: {f["name"]}')
    print(f'  all embedded: {"yes" if all(f["emb"] == "yes" for f in fl) else "NO"};'
          f' types: {", ".join(sorted({f["type"] for f in fl}))}')

    # pictures
    pics = []
    for i, page in enumerate(doc):
        for img in page.get_images(full=True):
            xref = img[0]
            for r in page.get_image_rects(xref):
                ppi = img[2] / (r.width / IN)
                pics.append((i + 1, img[2], img[3], ppi, img[5]))
    if pics:
        lo = min(p[3] for p in pics)
        hi = max(p[3] for p in pics)
        spaces = sorted({p[4] for p in pics})
        print(f'pictures: {len(pics)}, {lo:.0f}–{hi:.0f} ppi as printed, color space {", ".join(spaces)}')
        for p in pics:
            print(f'  page {p[0]:3}: {p[1]}x{p[2]} px at {p[3]:.0f} ppi')
        if lo < 300 - 1:
            problems.append(f'a picture prints below 300 ppi ({lo:.0f})')
        if any(s not in ('DeviceGray', 'Gray') for s in spaces):
            problems.append('a picture is not grayscale')

    # colors and transparency on the pages
    ops = set()
    for page in reader.pages:
        data = page.get_contents().get_data() if page.get_contents() else b''
        for op in (b' rg', b' RG', b' k', b' K', b' sc', b' scn', b' SC', b' SCN', b' cs', b' CS'):
            if op + b'\n' in data or op + b' ' in data:
                ops.add(op.decode().strip())
    annots = sum(1 for p in reader.pages if '/Annots' in p)
    print(f'colors: {"gray only (g/G operators)" if not ops else "also " + ", ".join(sorted(ops))};'
          f' annotations: {annots}')
    if ops:
        problems.append('color operators other than gray: ' + ', '.join(sorted(ops)))
    if annots:
        problems.append(f'{annots} pages have annotations')

    # margins: the closest ink to each edge, over the whole book
    gutter_rule = next(g for limit, g in rules['gutter'] if n <= limit)
    close = {'inside': 1e9, 'outside': 1e9, 'top': 1e9, 'bottom': 1e9}
    where = {}
    blank_runs, run = [], 0
    for i, page in enumerate(doc):
        box = ink_box(page)
        if not box:
            run += 1
            continue
        if run:
            blank_runs.append((i + 1 - run, run))
        run = 0
        recto = (i + 1) % 2 == 1
        W, H = page.rect.width, page.rect.height
        x0, y0, x1, y1 = box
        d = {'inside': x0 if recto else W - x1, 'outside': W - x1 if recto else x0,
             'top': y0, 'bottom': H - y1}
        for k, v in d.items():
            if v < close[k]:
                close[k] = v
                where[k] = i + 1
    if run:
        blank_runs.append((n + 1 - run, run))
    need = {'inside': gutter_rule, 'outside': rules['outside'], 'top': rules['top'], 'bottom': rules['bottom']}
    print('closest ink to each edge (inches), against the minimum:')
    for k in ('inside', 'outside', 'top', 'bottom'):
        ok = close[k] + TOLERANCE >= need[k] * IN
        print(f'  {k:8} {close[k]/IN:.3f}  (page {where[k]})   minimum {need[k]:.3f}  {"ok" if ok else "TOO CLOSE"}')
        if not ok:
            problems.append(f'{k} margin {close[k]/IN:.3f} in is under {need[k]} in (page {where[k]})')
    longest = max((r for _, r in blank_runs), default=0)
    print(f'blank pages: {sum(r for _, r in blank_runs)} in total, longest run {longest}'
          f'{", last page blank" if blank_runs and blank_runs[-1][0] + blank_runs[-1][1] - 1 == n else ""}')
    if longest > 4:
        problems.append(f'{longest} blank pages in a row')

    print('result: ' + ('meets every check' if not problems else 'PROBLEMS:'))
    for p in problems:
        print('  - ' + p)
    return doc


# ---------------------------------------------------------------- words

def pdf_words(doc):
    """The reading text of the printed book, in order."""
    lines = []
    in_contents = False
    for page in doc:
        d = page.get_text('dict')
        spans = [s for b in d['blocks'] if b['type'] == 0 for l in b['lines'] for s in l['spans']]
        if any(s['text'].strip() == 'CONTENTS' and s['size'] > 13 for s in spans):
            in_contents = True
            continue
        if in_contents:
            # the contents runs on while a page has no text in body size
            if spans and all(x['size'] < 11.4 for x in spans):
                continue
            in_contents = False
        left = min((s['bbox'][0] for s in spans if s['size'] > 9), default=0)
        right = max((s['bbox'][2] for s in spans if s['size'] > 9 and 50 < s['origin'][1] < 532), default=0)
        for b in d['blocks']:
            if b['type'] != 0:
                continue
            for l in b['lines']:
                words = []
                for s in l['spans']:
                    y = s['origin'][1]
                    if y < 50 or y > 532:          # running heads, page numbers
                        continue
                    if s['size'] < 8.6:            # note numbers, asterisks
                        continue
                    if s['size'] > 40 or s['text'].strip() == '•':
                        continue                   # the big quote mark, list bullets
                    t = s['text']
                    if abs(s['size'] - 10.12) < 0.1 and t.startswith('— '):
                        t = t[2:]                  # the dash print adds before a quote's author
                    if (abs(s['size'] - 9.2) < 0.1 and re.fullmatch(r'\s*\d+\.\s*', t)
                            and s['bbox'][0] < left + 20):
                        continue                   # endnote numbers
                    words.append(t)
                text = ''.join(words).strip()
                if text:
                    lines.append((text, l['bbox'][2], right, round(l['spans'][0]['size'], 1)))
    # Rejoin words the layout broke across lines. Typst marks the hyphens it
    # adds as soft hyphens (U+00AD); a real hyphen at a line end ("long-"
    # "term") stays. Web addresses and em dashes break with no hyphen at all.
    url = re.compile(r'(https?:|www\.|\.(com|org|net|jp|rs)\b)')
    # Only a line that ran (nearly) to the right edge can continue on the
    # next one, in the same type size.
    out = []
    full, last_size = False, None
    for text, x1, right, size in lines:
        ws = text.split()
        if out and ws:
            prev = out[-1]
            if prev.endswith('\u00ad'):
                out[-1] = prev[:-1] + ws.pop(0)
            elif (full and size == last_size and
                  ((prev.endswith('-') and len(prev) > 1) or prev.endswith('—') or url.search(prev))):
                out[-1] = prev + ws.pop(0)
        out.extend(ws)
        full, last_size = x1 > right - 20, size
    return out


INLINE = r'(?:em|strong|i|b|span|a|sup|sub|small|code)'


def epub_words(path):
    """compare_text.spine_text, but inline tags don't split words
    ("<em>Tomorrow</em>,"), and the contents page is left out."""
    import html, zipfile
    z = zipfile.ZipFile(path)
    opf_path = re.search(r'full-path="([^"]+)"', z.read('META-INF/container.xml').decode()).group(1)
    opf = z.read(opf_path).decode('utf-8')
    base = opf_path.rsplit('/', 1)[0] + '/' if '/' in opf_path else ''
    items = {m.group(1): m.group(2) for m in re.finditer(r'<item\b[^>]*?id="([^"]+)"[^>]*?href="([^"]+)"', opf)}
    words = []
    for idref in re.findall(r'<itemref\b[^>]*idref="([^"]+)"', opf):
        href = items.get(idref)
        if not href or compare_text.SKIP.search(href):
            continue
        doc = z.read(base + href).decode('utf-8')
        body = re.search(r'<body[^>]*>(.*)</body>', doc, re.S)
        body = body.group(1) if body else doc
        if re.search(r'<h[12][^>]*class="[^"]*\bcontents\b', body):
            continue
        body = re.sub(r'<(h[1-6])[^>]*class="[^"]*hidden-title[^"]*"[^>]*>.*?</\1>', ' ', body, flags=re.S)
        body = re.sub(r'<a[^>]*class="[^"]*backlink[^"]*"[^>]*>.*?</a>', ' ', body, flags=re.S)
        body = re.sub(r'<sup[^>]*>.*?</sup>', '', body, flags=re.S)
        body = re.sub(r'</?' + INLINE + r'\b[^>]*>', '', body)
        body = re.sub(r'<[^>]+>', ' ', body)
        text = html.unescape(body)
        words += text.split()
    return words


def clean(w):
    w = unicodedata.normalize('NFKC', w)
    return re.sub('[​⁠﻿️]', '', w)


def compare(doc, epub):
    a = [clean(w) for w in epub_words(epub)]
    a = [w for w in a if w]
    b = [clean(w) for w in pdf_words(doc)]
    b = [w for w in b if w]
    sm = difflib.SequenceMatcher(None, [w.upper() for w in a], [w.upper() for w in b], autojunk=False)
    diffs = [op for op in sm.get_opcodes() if op[0] != 'equal']
    print(f'\nwords: EPUB {len(a)}   PDF {len(b)}   differences: {len(diffs)}')
    for tag, i1, i2, j1, j2 in diffs:
        ctx = ' '.join(a[max(0, i1 - 6):i1])
        print(f'\n[{tag}] …{ctx}')
        if i2 > i1: print('  - EPUB: ' + ' '.join(a[i1:i2])[:300])
        if j2 > j1: print('  + PDF:  ' + ' '.join(b[j1:j2])[:300])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pdfs', nargs='+')
    ap.add_argument('--epub')
    args = ap.parse_args()
    for path in args.pdfs:
        check_pdf(path)
    if args.epub:
        for path in args.pdfs:
            print(f'\n== words in {path} against {args.epub}')
            compare(fitz.open(path), args.epub)


if __name__ == '__main__':
    main()
