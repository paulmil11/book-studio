"""The book's structure for Book Studio: section types, order, numbering.

Each manuscript file is one section. Its type comes from the attributes on
its heading line, the way Vellum has element types:

  ## Title {.chapter number="3"}                     chapter
  # Title {.part number="I" label="Part One"}         part
  ## Part One Quotes {.hidden-title .unlisted .epigraph-page}   part quotes page
  # Foreword {epub:type=foreword}                      front or back matter

normalize() runs after every structural change. It numbers chapters 1, 2, 3
and parts I, II, III in reading order, sets heading levels (chapters inside a
part are ##), and renames "Part X Quotes" pages to match their part. Only
heading lines change. The rest of each file is left byte for byte.
"""
import os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MS = os.path.join(ROOT, 'manuscript')
ORDER = os.path.join(MS, 'order.txt')
HEADING = re.compile(r'^(#{1,6}) (.*?)(?:\s+\{([^{}]*)\})?$')
ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII']
WORDS = ['One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve']

# type -> (label in the Add menu, group, default title, heading attrs, starter body)
EPIGRAPH = '::: epigraph\n> “The quote.”\n>\n> ::: attribution\n> AUTHOR NAME\n> :::\n:::\n'
TYPES = {
    'title-page': ('Title page', 'front', 'Book Title', '.title-page .unlisted epub:type=titlepage', None),
    'copyright': ('Copyright', 'front', 'Copyright', '.hidden-title .unlisted epub:type=copyright-page',
                  '::: copyright\nCopyright © 2026 by the Author\n\nAll rights reserved.\n:::\n'),
    'dedication': ('Dedication', 'front', 'Dedication', '.hidden-title .unlisted epub:type=dedication', '::: dedication\nTo …\n:::\n'),
    'epigraph': ('Epigraph', 'front', 'Epigraph', '.hidden-title .unlisted epub:type=epigraph', EPIGRAPH),
    'contents': ('Contents', 'front', 'Contents', '.unlisted .contents', '<!-- The build fills in the contents from the chapter headings. -->\n'),
    'foreword': ('Foreword', 'front', 'Foreword', 'epub:type=foreword', 'Start writing here.\n'),
    'preface': ('Preface', 'front', 'Preface', 'epub:type=preface', 'Start writing here.\n'),
    'introduction': ('Introduction', 'front', 'Introduction', 'epub:type=introduction', 'Start writing here.\n'),
    'prologue': ('Prologue', 'front', 'Prologue', 'epub:type=prologue', 'Start writing here.\n'),
    'part': ('Part', 'body', 'New Part', '.part', None),
    'part-epigraph': ('Part quotes page', 'body', 'Part Quotes', '.hidden-title .unlisted .epigraph-page', EPIGRAPH),
    'chapter': ('Chapter', 'body', 'New Chapter', '.chapter', 'Start writing here.\n'),
    'section': ('Section (no number)', 'body', 'New Section', '', 'Start writing here.\n'),
    'epilogue': ('Epilogue', 'back', 'Epilogue', 'epub:type=epilogue', 'Start writing here.\n'),
    'afterword': ('Afterword', 'back', 'Afterword', 'epub:type=afterword', 'Start writing here.\n'),
    'acknowledgments': ('Acknowledgments', 'back', 'Acknowledgments', 'epub:type=acknowledgments', 'Start writing here.\n'),
    'appendix': ('Appendix', 'back', 'Appendix', 'epub:type=appendix', 'Start writing here.\n'),
    'about-author': ('About the Author', 'back', 'About the Author', '', 'Start writing here.\n'),
    'also-by': ('Also By', 'back', 'Also by the Author', '', 'Start writing here.\n'),
    'notes': ('Notes', 'back', 'Notes', '#notes .notes epub:type=endnotes',
              '<!-- The notes are written next to the text in each chapter as footnotes. The build collects them here. -->\n'),
}
BACK = {k for k, v in TYPES.items() if v[1] == 'back'}
FRONT = {k for k, v in TYPES.items() if v[1] == 'front'}


# ---------- heading attributes ----------
def parse_attrs(s):
    """'{#id .a .b key="v" k2=v2}' contents -> ordered list of (kind, name, value)."""
    out = []
    for m in re.finditer(r'#([\w-]+)|\.([\w-]+)|([\w:-]+)=(?:"([^"]*)"|(\S+))', s or ''):
        if m.group(1):
            out.append(('id', m.group(1), None))
        elif m.group(2):
            out.append(('class', m.group(2), None))
        else:
            out.append(('kv', m.group(3), m.group(4) if m.group(4) is not None else m.group(5)))
    return out


def attrs_str(attrs):
    parts = []
    for kind, name, val in attrs:
        if kind == 'id':
            parts.append('#' + name)
        elif kind == 'class':
            parts.append('.' + name)
        else:
            parts.append(f'{name}="{val}"' if (' ' in val or name in ('number', 'label', 'editions')) else f'{name}={val}')
    return ' '.join(parts)


def has_class(attrs, c):
    return any(k == 'class' and n == c for k, n, _ in attrs)


def get_kv(attrs, key):
    return next((v for k, n, v in attrs if k == 'kv' and n == key), None)


def set_kv(attrs, key, val):
    attrs[:] = [a for a in attrs if not (a[0] == 'kv' and a[1] == key)]
    if val is not None:
        attrs.append(('kv', key, val))


def set_class(attrs, c, on):
    attrs[:] = [a for a in attrs if not (a[0] == 'class' and a[1] == c)]
    if on:
        # keep classes before key=value pairs
        idx = next((i for i, a in enumerate(attrs) if a[0] == 'kv'), len(attrs))
        attrs.insert(idx, ('class', c, None))


# ---------- reading sections ----------
def order():
    with open(ORDER, encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip() and not l.startswith('#')]


def write_order(files):
    with open(ORDER, encoding='utf-8') as f:
        head = [l.rstrip('\n') for l in f if l.startswith('#')]
    with open(ORDER, 'w', encoding='utf-8') as f:
        f.write('\n'.join(head + files) + '\n')


def read(name):
    with open(os.path.join(MS, name), encoding='utf-8') as f:
        return f.read()


def heading(text):
    """(line index, level, title, attrs) of the first heading."""
    for i, line in enumerate(text.split('\n')):
        m = HEADING.match(line)
        if m:
            return i, len(m.group(1)), m.group(2), parse_attrs(m.group(3))
    return None, 1, '', []


def section_type(title, attrs):
    if has_class(attrs, 'title-page'): return 'title-page'
    if has_class(attrs, 'part'): return 'part'
    if has_class(attrs, 'epigraph-page'): return 'part-epigraph'
    if has_class(attrs, 'chapter'): return 'chapter'
    if has_class(attrs, 'contents'): return 'contents'
    if has_class(attrs, 'notes'): return 'notes'
    et = get_kv(attrs, 'epub:type')
    mapping = {'copyright-page': 'copyright', 'dedication': 'dedication', 'epigraph': 'epigraph',
               'foreword': 'foreword', 'preface': 'preface', 'introduction': 'introduction', 'prologue': 'prologue',
               'epilogue': 'epilogue', 'afterword': 'afterword', 'acknowledgments': 'acknowledgments', 'appendix': 'appendix'}
    if et in mapping: return mapping[et]
    t = title.lower()
    if t.startswith('about the author'): return 'about-author'
    if t.startswith('also by'): return 'also-by'
    return 'section'


def subtitle(text):
    m = re.search(r'^::: chapter-subtitle\n(.*?)\n:::$', text, re.M | re.S)
    return m.group(1).strip() if m else ''


def info(name):
    text = read(name)
    _, level, title, attrs = heading(text)
    t = section_type(title, attrs)
    return {'file': name, 'type': t, 'typeLabel': TYPES.get(t, ('Section',))[0], 'level': level, 'title': title,
            'subtitle': subtitle(text), 'number': get_kv(attrs, 'number'), 'label': get_kv(attrs, 'label'),
            'hidden': has_class(attrs, 'hidden-title'), 'listed': not has_class(attrs, 'unlisted'),
            'numbered': t == 'chapter' and get_kv(attrs, 'number') is not None,
            'editions': get_kv(attrs, 'editions') or 'both',
            'part': t == 'part'}


def write_heading(name, level, title, attrs):
    text = read(name)
    i, _, _, _ = heading(text)
    lines = text.split('\n')
    a = attrs_str(attrs)
    new = '#' * level + ' ' + title + (' {' + a + '}' if a else '')
    if i is None:
        lines.insert(0, new); lines.insert(1, '')
    elif lines[i] == new:
        return False
    else:
        lines[i] = new
    with open(os.path.join(MS, name), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return True


# ---------- normalizing after a change ----------
def normalize():
    """Number chapters and parts in order and set heading levels. Returns files changed."""
    changed = []
    in_part = False
    chapter_n = 0
    part_n = 0
    current_part = None
    for name in order():
        path = os.path.join(MS, name)
        if not os.path.exists(path):
            continue
        text = read(name)
        _, level, title, attrs = heading(text)
        t = section_type(title, attrs)
        new_level, new_title = level, title
        if t == 'part':
            part_n += 1
            current_part = part_n
            in_part = True
            set_kv(attrs, 'number', ROMAN[part_n - 1] if part_n <= len(ROMAN) else str(part_n))
            set_kv(attrs, 'label', 'Part ' + (WORDS[part_n - 1] if part_n <= len(WORDS) else str(part_n)))
            new_level = 1
        elif t == 'part-epigraph':
            new_level = 2 if in_part else 1
            if current_part and re.fullmatch(r'Part \w+ Quotes', title):
                new_title = f'Part {WORDS[current_part - 1]} Quotes'
        elif t == 'chapter':
            if get_kv(attrs, 'number') is not None:
                chapter_n += 1
                set_kv(attrs, 'number', str(chapter_n))
            new_level = 2 if in_part else 1
        elif t == 'section':
            if level >= 2 and not in_part:
                new_level = 1
        else:  # front and back matter close any open part
            new_level = 1
            if t in BACK or t in FRONT:
                in_part = False
        if t == 'section' and new_level == 1:
            in_part = False
        if write_heading(name, new_level, new_title, attrs):
            changed.append(name)
    return changed


# ---------- operations used by the studio ----------
def slugify(title):
    return re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:50] or 'section'


def new_section(kind, title, after=None, in_part=None):
    if kind not in TYPES:
        raise ValueError('Unknown section type.')
    label, group, default, attrs_s, body = TYPES[kind]
    title = (title or default).strip()
    files = order()
    prefix = {'chapter': 'ch-', 'part': 'part-', 'part-epigraph': 'part-quotes-'}.get(kind, '')
    name, k = f'{prefix}{slugify(title)}.md', 2
    while os.path.exists(os.path.join(MS, name)):
        name, k = f'{prefix}{slugify(title)}-{k}.md', k + 1
    attrs = parse_attrs(attrs_s)
    if kind == 'chapter':
        set_kv(attrs, 'number', '0')      # normalize() sets the real number
    level = 2 if kind in ('chapter', 'part-epigraph') or (kind == 'section' and in_part) else 1
    a = attrs_str(attrs)
    head = '#' * level + ' ' + title + (' {' + a + '}' if a else '')
    with open(os.path.join(MS, name), 'w', encoding='utf-8') as f:
        f.write(head + '\n' + ('\n' + body if body else ''))
    at = files.index(after) + 1 if after in files else len(files)
    files.insert(at, name)
    write_order(files)
    normalize()
    return name


def set_order(files):
    current = order()
    if sorted(files) != sorted(current):
        raise ValueError('The new order must contain the same sections.')
    write_order(files)
    return normalize()


def update_settings(name, title=None, sub=None, hidden=None, listed=None, numbered=None, in_part=None, kind=None, editions=None):
    text = read(name)
    i, level, old_title, attrs = heading(text)
    t = section_type(old_title, attrs)
    if kind and kind != t and kind in TYPES:
        # swap the type-defining attributes, keep the rest
        for c in ('chapter', 'part', 'epigraph-page', 'title-page', 'contents', 'notes'):
            set_class(attrs, c, False)
        set_kv(attrs, 'epub:type', None)
        set_kv(attrs, 'number', None)
        set_kv(attrs, 'label', None)
        for k, n, v in parse_attrs(TYPES[kind][3]):
            if k == 'class':
                set_class(attrs, n, True)
            elif k == 'kv':
                set_kv(attrs, n, v)
        if kind == 'chapter':
            set_kv(attrs, 'number', '0')
        t = kind
    if hidden is not None:
        set_class(attrs, 'hidden-title', hidden)
    if listed is not None:
        set_class(attrs, 'unlisted', not listed)
    if numbered is not None and t == 'chapter':
        set_kv(attrs, 'number', '0' if numbered else None)
    if editions is not None:
        set_kv(attrs, 'editions', editions if editions in ('ebook', 'print') else None)
    if in_part is not None and t == 'section':
        level = 2 if in_part else 1
    write_heading(name, level, (title or old_title).strip(), attrs)
    if sub is not None:
        text = read(name)
        sub = sub.strip()
        block = f'::: chapter-subtitle\n{sub}\n:::'
        if re.search(r'^::: chapter-subtitle\n.*?\n:::$', text, re.M | re.S):
            text = re.sub(r'^::: chapter-subtitle\n.*?\n:::\n?\n?', (block + '\n\n') if sub else '', text, count=1, flags=re.M | re.S)
        elif sub:
            lines = text.split('\n')
            hi, _, _, _ = heading(text)
            lines[hi + 1:hi + 1] = ['', block]
            text = '\n'.join(lines)
        with open(os.path.join(MS, name), 'w', encoding='utf-8') as f:
            f.write(text)
    normalize()


def delete_section(name):
    files = order()
    if name not in files:
        raise ValueError('That section is not in the book.')
    files.remove(name)
    write_order(files)
    os.remove(os.path.join(MS, name))   # still in git history until a version is saved
    normalize()
