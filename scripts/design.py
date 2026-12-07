#!/usr/bin/env python3
"""The book's design, from the `design:` setting in book.yaml.

The ebook, the print book and Book Studio all follow it:

  title-font      a font family in fonts/, for titles, subheads, running
                  heads, page numbers and the names under quotes
  title-case      capitals, small-caps or as-written (titles are typed in
                  Chicago title case; this only changes how they are drawn)
  chapter-number  numeral "1", word "One", chapter-numeral "Chapter 1" or
                  chapter-word "Chapter One"
  first-line      plain, small-caps (the first line of each chapter) or
                  drop-cap (a large first letter)
  scene-break     ornament (the squiggle), asterisks (* * *) or space
  body-font       the print body font (the ebook leaves body text to the
                  reader's own settings)
  trim            the print page size: 5x8, 5.25x8, 5.5x8.5, 6x9

  python3 scripts/design.py css     # the ebook's design CSS (build/design.css)
  python3 scripts/design.py files   # the font files the ebook embeds
  python3 scripts/design.py json    # settings, choices and fonts, as JSON

Standard library only: Book Studio's Python has no font or YAML modules.
Any font family dropped into fonts/ (TrueType or OpenType, one file per
weight and style, under a license that allows embedding in ebooks and PDFs)
becomes a title font; with regular, italic, bold and bold italic files it
can also be the print body font.
"""
import json, os, re, struct, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOK = os.path.join(ROOT, 'book.yaml')
FONTS = os.path.join(ROOT, 'fonts')

KEYS = ['title-font', 'title-case', 'chapter-number', 'first-line', 'scene-break', 'body-font', 'trim']
DEFAULTS = {'title-font': 'Cormorant', 'title-case': 'capitals', 'chapter-number': 'numeral', 'first-line': 'plain',
            'scene-break': 'ornament', 'body-font': 'Newsreader', 'trim': '5x8'}

NEW_EDITION = ("A new paperback edition: KDP won't change the trim size of a published book, "
               "and the cover must be redone.")
OPTIONS = {
    'title-case': [
        {'value': 'capitals', 'label': 'Capitals', 'note': ''},
        {'value': 'small-caps', 'label': 'Small caps', 'note': ''},
        {'value': 'as-written', 'label': 'As written', 'note': 'Titles as typed, in title case.'},
    ],
    'chapter-number': [
        {'value': 'numeral', 'label': '1', 'note': ''},
        {'value': 'word', 'label': 'One', 'note': ''},
        {'value': 'chapter-numeral', 'label': 'Chapter 1', 'note': ''},
        {'value': 'chapter-word', 'label': 'Chapter One', 'note': ''},
    ],
    'first-line': [
        {'value': 'plain', 'label': 'Plain', 'note': ''},
        {'value': 'small-caps', 'label': 'Small caps', 'note': 'The first line of each chapter in small caps.'},
        {'value': 'drop-cap', 'label': 'Large first letter', 'note': 'A first letter three lines tall.'},
    ],
    'scene-break': [
        {'value': 'ornament', 'label': 'Ornament', 'note': ''},
        {'value': 'asterisks', 'label': 'Three asterisks', 'note': ''},
        {'value': 'space', 'label': 'Blank line', 'note': 'Hard to see when it falls at the foot of a page.'},
    ],
    'trim': [
        {'value': '5x8', 'label': '5 × 8 in', 'note': ''},
        {'value': '5.25x8', 'label': '5.25 × 8 in', 'note': NEW_EDITION},
        {'value': '5.5x8.5', 'label': '5.5 × 8.5 in', 'note': NEW_EDITION},
        {'value': '6x9', 'label': '6 × 9 in', 'note': NEW_EDITION},
    ],
}

# Body fonts outside fonts/ that Typst finds on this Mac
# Fonts installed on the computer (not in fonts/) that print may use, as {'family', 'note'}.
# A system font has to be licensed for embedding in a book you sell.
SYSTEM_BODY_FONTS = []
# Too light for running text
NOT_BODY = {'Cormorant'}

# ebook elements drawn in the title font; the names under quotes stay in capitals
TITLES = 'h1, h2, h3, .chapter-subtitle p, .subtitle p, .author p'
DISPLAY = TITLES + ', .attribution p, .drop-cap'


# ---------------------------------------------------------------- fonts

def font_info(path):
    """Family, weight and italic from a font file's name and OS/2 tables."""
    with open(path, 'rb') as f:
        data = f.read()
    n = struct.unpack('>H', data[4:6])[0]
    tables = {data[12 + 16 * i:16 + 16 * i].decode('latin-1'): struct.unpack('>II', data[20 + 16 * i:28 + 16 * i])
              for i in range(n)}
    off, _ = tables['name']
    count, strings = struct.unpack('>HH', data[off + 2:off + 6])
    names = {}
    for i in range(count):
        pid, eid, lang, nid, length, at = struct.unpack('>6H', data[off + 6 + 12 * i:off + 18 + 12 * i])
        raw = data[off + strings + at:off + strings + at + length]
        if pid == 3 and eid in (0, 1) and lang == 0x409:
            names[nid] = raw.decode('utf-16-be')
        elif pid == 1 and eid == 0:
            names.setdefault(nid, raw.decode('mac_roman'))
    os2, _ = tables['OS/2']
    weight = struct.unpack('>H', data[os2 + 4:os2 + 6])[0]
    italic = bool(struct.unpack('>H', data[os2 + 62:os2 + 64])[0] & 1)
    return {'family': names.get(16) or names.get(1), 'weight': weight, 'style': 'italic' if italic else 'normal',
            'file': os.path.basename(path)}


def families():
    """{family: [{file, weight, style}]} for every font in fonts/."""
    out = {}
    for name in sorted(os.listdir(FONTS)):
        if name.lower().endswith(('.ttf', '.otf')):
            info = font_info(os.path.join(FONTS, name))
            out.setdefault(info.pop('family'), []).append(info)
    return out


def body_fonts():
    """Families that can set the print body: regular, italic, bold, bold italic."""
    out = list(SYSTEM_BODY_FONTS)
    for family, faces in families().items():
        have = {(f['weight'] >= 600, f['style'] == 'italic') for f in faces if f['weight'] in (400, 700)}
        if family not in NOT_BODY and len(have) == 4:
            out.append({'family': family, 'note': ''})
    return out


# ------------------------------------------------------------- settings

def _block(text):
    return re.search(r'^design:[ \t]*\n((?:[ \t]+\S.*\n?)*)', text, re.M)


def _valid(key, value):
    if key == 'title-font':
        return value in families()
    if key == 'body-font':
        return value in [f['family'] for f in body_fonts()]
    return value in [o['value'] for o in OPTIONS[key]]


def settings():
    """The design setting, with defaults for anything missing or unknown."""
    out = dict(DEFAULTS)
    text = open(BOOK, encoding='utf-8').read()
    m = _block(text)
    if m:
        for k, v in re.findall(r'^[ \t]+([\w-]+):[ \t]*([^#\n]*)', m.group(1), re.M):
            if k in out:
                out[k] = v.strip().strip('"\'')
    for k in KEYS:
        if not _valid(k, out[k]):
            out[k] = DEFAULTS[k]
    return out


def save(changes):
    """Write changed values into book.yaml's design block, keeping its comments."""
    for k, v in changes.items():
        if k not in KEYS:
            raise ValueError(f'There is no design setting called {k}.')
        if not isinstance(v, str) or not _valid(k, v):
            raise ValueError(f'{v} is not one of the choices for {k}.')
    text = open(BOOK, encoding='utf-8').read()
    m = _block(text)
    if not m:
        raise ValueError('book.yaml has no design setting.')
    block = m.group(1)
    for k, v in changes.items():
        block, n = re.subn(rf'^([ \t]+{re.escape(k)}:[ \t]*)[^#\n]*?([ \t]*(?:#.*)?)$',
                           lambda mm: mm.group(1) + v + mm.group(2), block, count=1, flags=re.M)
        if not n:
            block += f'  {k}: {v}\n'
    with open(BOOK, 'w', encoding='utf-8') as f:
        f.write(text[:m.start(1)] + block + text[m.end(1):])


def describe():
    return {'settings': settings(), 'options': OPTIONS, 'families': families(), 'bodyFonts': body_fonts()}


# ------------------------------------------------------------ the ebook

def title_faces():
    family = settings()['title-font']
    return family, families()[family]


def css():
    s = settings()
    family, faces = title_faces()
    out = ['/* Made by scripts/design.py from the design setting in book.yaml. Edit that, not this. */']
    for f in faces:
        out.append(f'@font-face {{ font-family: "{family}"; font-weight: {f["weight"]}; font-style: {f["style"]}; '
                   f'src: url("../fonts/{f["file"]}"); }}')
    out.append(f'{DISPLAY} {{ font-family: "{family}", serif; }}')
    if s['title-case'] == 'small-caps':
        out.append(f'{TITLES} {{ text-transform: none; font-variant: small-caps; }}')
    elif s['title-case'] == 'as-written':
        out.append(f'{TITLES} {{ text-transform: none; letter-spacing: 0; }}')
    if s['chapter-number'] != 'numeral':
        # a word or "Chapter 1" reads as a label above the title, not a big figure
        out.append('h1 .num.words, h2 .num.words { font-size: 0.6em; letter-spacing: 0.1em; margin-bottom: 0.6em; }')
    if s['first-line'] == 'small-caps':
        # an ebook has no fixed first line, so the opening words take the small caps
        out.append('.lead-in { font-variant: small-caps; letter-spacing: 0.04em; }')
    elif s['first-line'] == 'drop-cap':
        out.append('.drop-cap { float: left; font-size: 3.4em; line-height: 0.8; font-weight: 600; '
                   'margin: 0.08em 0.08em 0 0; padding: 0; }')
    if s['scene-break'] == 'asterisks':
        out.append('.ornament p { letter-spacing: 0.5em; }')
    return '\n'.join(out) + '\n'


def files():
    return [os.path.join('fonts', f['file']) for f in title_faces()[1]]


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'css'
    if cmd == 'css':
        sys.stdout.write(css())
    elif cmd == 'files':
        print(' '.join(files()))
    elif cmd == 'json':
        print(json.dumps(describe(), indent=1, ensure_ascii=False))
    else:
        sys.exit(__doc__)
