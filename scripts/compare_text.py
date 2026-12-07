#!/usr/bin/env python3
"""Compare the reading text of two EPUBs word by word.

Usage: python3 scripts/compare_text.py reference.epub build/book.epub

Prints every place the words differ, with a little context. Cover, contents
and navigation pages are skipped, and whitespace and invisible characters are
ignored. Use it to confirm a rebuild matches the published book, or to review
exactly what an edit changed.
"""
import html, re, sys, zipfile, difflib

SKIP = re.compile(r'(cover|nav|toc|contents)\.x?html$', re.I)

def spine_text(path):
    z = zipfile.ZipFile(path)
    opf_path = re.search(r'full-path="([^"]+)"', z.read('META-INF/container.xml').decode()).group(1)
    opf = z.read(opf_path).decode('utf-8')
    base = opf_path.rsplit('/', 1)[0] + '/' if '/' in opf_path else ''
    items = {m.group(1): m.group(2) for m in re.finditer(r'<item\b[^>]*?id="([^"]+)"[^>]*?href="([^"]+)"', opf)}
    items.update({m.group(2): m.group(1) for m in re.finditer(r'<item\b[^>]*?href="([^"]+)"[^>]*?id="([^"]+)"', opf)})
    words = []
    for idref in re.findall(r'<itemref\b[^>]*idref="([^"]+)"', opf):
        href = items.get(idref)
        if not href or SKIP.search(href):
            continue
        doc = z.read(base + href).decode('utf-8')
        body = re.search(r'<body[^>]*>(.*)</body>', doc, re.S)
        body = body.group(1) if body else doc
        body = re.sub(r'<wbr\s*/?>', '', body)
        body = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', body, flags=re.S)
        body = re.sub(r'<(h[1-6])[^>]*class="[^"]*hidden-title[^"]*"[^>]*>.*?</\1>', ' ', body, flags=re.S)
        body = re.sub(r'<a[^>]*class="[^"]*backlink[^"]*"[^>]*>.*?</a>', ' ', body, flags=re.S)
        body = re.sub(r'<p class="ornamental-break-as-text">.*?</p>', ' ', body, flags=re.S)
        body = re.sub(r'<[^>]*\bhidden\b(?!-)[^>]*>.*?</span>', ' ', body, flags=re.S)  # Vellum's hidden note markers
        body = re.sub(r'<sup[^>]*>.*?</sup>', ' ', body, flags=re.S)  # note numbers
        body = re.sub(r'<[^>]+>', ' ', body)
        text = html.unescape(body)
        text = re.sub('[​⁠﻿]', '', text).replace(' ', ' ')
        words += text.split()
    return words

def norm(w):
    return w.upper()

def main(ref, new):
    a, b = spine_text(ref), spine_text(new)
    sm = difflib.SequenceMatcher(None, [norm(w) for w in a], [norm(w) for w in b], autojunk=False)
    diffs = [op for op in sm.get_opcodes() if op[0] != 'equal']
    print(f'reference: {len(a)} words   build: {len(b)} words   differences: {len(diffs)}')
    for tag, i1, i2, j1, j2 in diffs:
        ctx = ' '.join(a[max(0, i1 - 6):i1])
        print(f'\n[{tag}] …{ctx}')
        if i2 > i1: print('  - ' + ' '.join(a[i1:i2])[:400])
        if j2 > j1: print('  + ' + ' '.join(b[j1:j2])[:400])

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
