#!/usr/bin/env python3
"""Comments and suggested edits on the manuscript, for Book Studio.

Each chapter's review lives in review/<chapter>.json next to the manuscript,
so it is versioned with the book. Book Studio shows open items as highlights
on the page and in its Review panel, where the author can reply, resolve, and
accept or reject suggestions.

Anchors are quotes of the text as a reader sees it (no Markdown markers, no
note numbers), so they survive edits elsewhere in the chapter.

  python3 studio/review.py list [CHAPTER] [--all]
  python3 studio/review.py comment CHAPTER --quote "words" --text "comment"
  python3 studio/review.py comment CHAPTER --from "start of passage" --to "end of passage" --text "..."
  python3 studio/review.py comment CHAPTER --chapter --text "a note on the whole chapter"
  python3 studio/review.py suggest CHAPTER --quote "old words" --replace "new words" [--text "why"] [--type proofread]
  python3 studio/review.py reply ID --text "..."
  python3 studio/review.py resolve ID
  python3 studio/review.py import items.json   # [{"chapter","quote","prefix?","suffix?","replace?","text","type?"}]

Every item has a type. Proofread: an error with one right answer (a typo,
punctuation, a straight quote). Copy edit: a judgment call about style,
wording, consistency or sources. Comment: a question or a note. Suggestions
are copy edits unless --type proofread is given.

CHAPTER is a manuscript file name or the start of one ("ch05", "introduction").
--replace is Markdown: *italic*, **bold**. Add --prefix/--suffix (a few words
right before/after the quote) when the quote appears more than once.
The author is "Claude" unless --author is given.
"""
import argparse, datetime, json, os, re, secrets, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MS = os.path.join(ROOT, 'manuscript')
REVIEW = os.path.join(ROOT, 'review')
CONTEXT = 40

# ---------- reading the manuscript (mirrors studio/static/markdown.js) ----------
FENCE = re.compile(r'^(:{3,})\s*(.*)$')
HEADING = re.compile(r'^(#{1,6}) (.*?)(\s+\{[^{}]*\})?$')
LIST_ITEM = re.compile(r'^(- |\d+\. )')
NOTE_DEF = re.compile(r'^\[\^([^\]]+)\]: ?(.*)$')


def _starts_block(line):
    f = FENCE.match(line)
    return bool(HEADING.match(line) or (f and f.group(2)) or line.startswith('>') or
                LIST_ITEM.match(line) or NOTE_DEF.match(line) or line == '* * *')


def leaves(text):
    """The editable text runs of a chapter, in file order, as Markdown."""
    out = []

    def walk(lines):
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1; continue
            if line.startswith('<!--'):
                while i < len(lines) and '-->' not in lines[i]:
                    i += 1
                i += 1; continue
            m = HEADING.match(line)
            if m:
                out.append(m.group(2)); i += 1; continue
            f = FENCE.match(line)
            if f and f.group(2):
                depth, j = 1, i + 1
                while j < len(lines):
                    g = FENCE.match(lines[j])
                    if g:
                        depth += 1 if g.group(2) else -1
                        if depth == 0:
                            break
                    j += 1
                walk(lines[i + 1:j]); i = j + 1; continue
            if line.startswith('>'):
                j = i
                while j < len(lines) and lines[j].startswith('>'):
                    j += 1
                walk([re.sub(r'^> ?', '', l) for l in lines[i:j]]); i = j; continue
            if LIST_ITEM.match(line):
                while i < len(lines) and LIST_ITEM.match(lines[i]):
                    out.append(LIST_ITEM.sub('', lines[i])); i += 1
                continue
            m = NOTE_DEF.match(line)
            if m:
                out.append(m.group(2)); i += 1; continue
            if line == '* * *':
                i += 1; continue
            j = i + 1
            while j < len(lines) and lines[j].strip() and not _starts_block(lines[j]):
                j += 1
            para = '\n'.join(lines[i:j])
            if not re.fullmatch(r'!\[[^\]]*\]\([^)]*\)', para):
                out.append(para)
            i = j

    walk(text.rstrip('\n').split('\n'))
    return out


def plain(md):
    """What a reader sees: no markers, no note numbers, no images."""
    md = re.sub(r'\[\^[^\]]+\]', '', md)
    md = re.sub(r'!\[(?:\\.|[^\]])*\]\([^)]*\)', '', md)
    md = re.sub(r'(?<!\\)\^(?:\\.|[^^])*\^', '', md)
    md = re.sub(r'(?<!\\)\[((?:\\.|[^\]])*)\]\([^)]*\)', r'\1', md)
    out, i = [], 0
    while i < len(md):
        c = md[i]
        if c == '\\' and i + 1 < len(md):
            out.append(md[i + 1]); i += 2; continue
        if c == '*':
            i += 1; continue
        out.append(c); i += 1
    return ''.join(out)


def chapter_texts(name):
    with open(os.path.join(MS, name), encoding='utf-8') as f:
        return [plain(l) for l in leaves(f.read())]


def find_quote(texts, quote, prefix='', suffix=''):
    """Every (leaf, offset) where quote appears, narrowed by prefix/suffix."""
    hits = []
    for li, t in enumerate(texts):
        start = t.find(quote)
        while start >= 0:
            before, after = t[:start], t[start + len(quote):]
            if (not prefix or before.endswith(prefix)) and (not suffix or after.startswith(suffix)):
                hits.append((li, start))
            start = t.find(quote, start + 1)
    return hits


def make_anchor(texts, quote, prefix='', suffix=''):
    quote = quote.strip()
    if not quote:
        raise SystemExit('The quote is empty.')
    hits = find_quote(texts, quote, prefix, suffix)
    if not hits:
        raise SystemExit(f'Not found in the chapter as a reader sees it (no Markdown, no note numbers): "{quote}"')
    if len(hits) > 1:
        raise SystemExit(f'"{quote}" appears {len(hits)} times. Add --prefix or --suffix with the words around the one you mean.')
    li, at = hits[0]
    t = texts[li]
    return {'quote': quote, 'prefix': t[max(0, at - CONTEXT):at], 'suffix': t[at + len(quote):at + len(quote) + CONTEXT]}


def plain_map(md):
    """plain(md), plus the index in md of each of its characters."""
    out, idx, i, n = [], [], 0, len(md)
    while i < n:
        c = md[i]
        if c == '\\' and i + 1 < n:
            out.append(md[i + 1]); idx.append(i + 1); i += 2; continue
        if md.startswith('[^', i):
            j = md.find(']', i)
            if j > 0:
                i = j + 1; continue
        if md.startswith('![', i):
            m = re.match(r'!\[(?:\\.|[^\]])*\]\([^)]*\)', md[i:])
            if m:
                i += m.end(); continue
        if c == '^':
            m = re.match(r'\^(?:\\.|[^^])*\^', md[i:])
            if m:
                i += m.end(); continue
        if c == '[':
            m = re.match(r'\[((?:\\.|[^\]])*)\]\([^)]*\)', md[i:])
            if m:
                t, ti = plain_map(m.group(1))
                out.append(t); idx.extend(i + 1 + k for k in ti)
                i += m.end(); continue
        if c == '*':
            i += 1; continue
        out.append(c); idx.append(i); i += 1
    return ''.join(out), idx


def _leaf_lines(text, ls):
    """For each leaf, the (start, end) in text of each of its lines."""
    pos, out = 0, []
    for leaf in ls:
        spans = []
        for ln in leaf.split('\n'):
            k = text.find(ln, pos)
            if k < 0:
                raise ValueError('Could not find a paragraph in the file.')
            spans.append((k, k + len(ln))); pos = k + len(ln)
        out.append(spans)
    return out


def locate(texts, anchor):
    """(leaf, offset) of an anchor, or None. Falls back to the quote alone,
    nearest where it was made, when edits nearby changed its context."""
    q = anchor['quote']
    hits = find_quote(texts, q, anchor.get('prefix', ''), anchor.get('suffix', ''))
    if len(hits) == 1:
        return hits[0]
    hits = hits or find_quote(texts, q)
    if not hits:
        return None
    h = anchor.get('hint')
    if h:
        same = [x for x in hits if x[0] == h['leaf']] or hits
        return min(same, key=lambda x: (abs(x[0] - h['leaf']), abs(x[1] - h['at'])))
    return hits[0] if len(hits) == 1 else None


def apply_suggestion(name, it):
    """Make a suggested change in the manuscript file."""
    path = os.path.join(MS, name)
    with open(path, encoding='utf-8') as f:
        text = f.read()
    a = it['anchor']
    if a.get('image'):   # a picture's description (its alt text)
        old = f'![{a["quote"]}]({a["image"]})'
        if text.count(old) != 1:
            raise ValueError('That picture description has changed. Edit it by hand.')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace(old, f'![{it.get("replacement", "")}]({a["image"]})'))
        return
    ls = leaves(text)
    texts = [plain(l) for l in ls]
    hit = locate(texts, a)
    if not hit:
        raise ValueError('That text has changed, so this suggestion no longer fits. Edit it by hand.')
    li, at = hit
    leaf = ls[li]
    pt, idx = plain_map(leaf)
    if pt != texts[li]:
        raise ValueError('Could not map this paragraph. Edit it by hand.')
    s0, s1 = idx[at], idx[at + len(a['quote']) - 1] + 1
    old = it.get('md_old')
    if old:   # the exact Markdown the suggestion was made from, nearest the quote
        cands = [m.start() for m in re.finditer(re.escape(old), leaf)]
        if cands:
            k = min(cands, key=lambda c: abs(c - s0))
            s0, s1 = k, k + len(old)
    new = it.get('replacement', '')
    if '\n' in leaf[s0:s1] or '\n' in new:
        raise ValueError('This suggestion spans lines. Edit it by hand.')
    line = leaf.count('\n', 0, s0)
    col = s0 - (leaf.rfind('\n', 0, s0) + 1)
    start = _leaf_lines(text, ls)[li][line][0] + col
    text = text[:start] + new + text[start + (s1 - s0):]
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


# ---------- review files ----------
def resolve_chapter(arg):
    names = [l.strip() for l in open(os.path.join(MS, 'order.txt'), encoding='utf-8') if l.strip() and not l.startswith('#')]
    if arg in names:
        return arg
    matches = [n for n in names if n.startswith(arg)]
    if len(matches) == 1:
        return matches[0]
    raise SystemExit(f'No single chapter matches "{arg}". Options: {", ".join(matches or names)}')


def review_path(name):
    return os.path.join(REVIEW, name[:-3] + '.json')


def load(name):
    p = review_path(name)
    if not os.path.exists(p):
        return {'chapter': name, 'items': []}
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def save(name, data):
    os.makedirs(REVIEW, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=REVIEW, suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write('\n')
    os.replace(tmp, review_path(name))


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


# What kind of review an item belongs to. Proofread: errors with one right
# answer (typos, punctuation, curly quotes). Copy edit: judgment calls about
# style, wording, consistency and sources. Comment: questions and notes.
TYPES = ('proofread', 'copyedit', 'comment')


def item_type(it):
    return it.get('type') or ('copyedit' if it.get('kind') == 'suggestion' else 'comment')


def new_item(kind, anchor, text, author, replacement=None, type=None):
    item = {'id': f'{kind[0]}-{secrets.token_hex(3)}', 'kind': kind, 'type': type or ('copyedit' if kind == 'suggestion' else 'comment'),
            'author': author, 'created': now(), 'anchor': anchor, 'text': text or '', 'status': 'open', 'replies': []}
    if replacement is not None:
        item['replacement'] = replacement
    return item


def add(name, item):
    data = load(name)
    data['items'].append(item)
    save(name, data)
    return item


def all_chapters():
    if not os.path.isdir(REVIEW):
        return []
    return sorted(f[:-5] + '.md' for f in os.listdir(REVIEW) if f.endswith('.json'))


def find_item(item_id):
    for name in all_chapters():
        data = load(name)
        for it in data['items']:
            if it['id'] == item_id:
                return name, data, it
    raise SystemExit(f'No item with id {item_id}')


def update(name, op, **kw):
    """Used by the studio server: reply, status, delete, edit."""
    data = load(name)
    for it in data['items']:
        if it['id'] == kw['id']:
            if op == 'reply':
                it['replies'].append({'author': kw.get('author') or 'Author', 'created': now(), 'text': kw['text']})
            elif op == 'accept':
                if it.get('kind') != 'suggestion':
                    raise ValueError('Only suggestions can be accepted.')
                apply_suggestion(name, it)
                it['status'] = 'accepted'
                it['decided'] = now()
            elif op == 'status':
                it['status'] = kw['status']
                it['decided'] = now()
            elif op == 'delete':
                data['items'].remove(it)
            save(name, data)
            return data
    raise ValueError('That comment no longer exists.')


def needs_author(it):
    """Open and waiting on the author (not yet answered)."""
    return it['status'] == 'open' and not awaiting_claude(it)


def awaiting_claude(it):
    """Open, and the author has answered: Claude should make the change."""
    r = it.get('replies') or []
    return it['status'] == 'open' and bool(r) and r[-1].get('author') == 'Author'


# ---------- command line ----------
def describe(name, it):
    a = it['anchor']
    where = 'whole chapter' if a.get('chapter') else (f'“{a["quote"]}” … “{a["end"]}”' if a.get('end') else f'“{a["quote"]}”')
    line = f'{it["id"]}  [{it["status"]}] {it["author"]} on {name} at {where}'
    if it['kind'] == 'suggestion':
        line += f'\n    suggest: “{it["replacement"]}”'
    if it['text']:
        line += f'\n    {it["text"]}'
    for r in it['replies']:
        line += f'\n    ↳ {r["author"]}: {r["text"]}'
    return line


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('list'); p.add_argument('chapter', nargs='?'); p.add_argument('--all', action='store_true')
    p.add_argument('--answered', action='store_true', help='only open items whose last reply is from the author')
    for cmd in ('comment', 'suggest'):
        p = sub.add_parser(cmd)
        p.add_argument('chapter')
        p.add_argument('--quote'); p.add_argument('--prefix', default=''); p.add_argument('--suffix', default='')
        p.add_argument('--text', default='')
        p.add_argument('--author', default='Claude')
        if cmd == 'comment':
            p.add_argument('--from', dest='start'); p.add_argument('--to', dest='end')
            p.add_argument('--chapter', dest='whole', action='store_true')
        else:
            p.add_argument('--replace', required=True)
            p.add_argument('--type', choices=('proofread', 'copyedit'), default='copyedit',
                           help='proofread: an error with one right answer; copyedit: a judgment call')
    p = sub.add_parser('reply'); p.add_argument('id'); p.add_argument('--text', required=True); p.add_argument('--author', default='Claude')
    p = sub.add_parser('resolve'); p.add_argument('id')
    p = sub.add_parser('import'); p.add_argument('file')
    a = ap.parse_args()

    if a.cmd == 'list':
        names = [resolve_chapter(a.chapter)] if a.chapter else all_chapters()
        n = 0
        for name in names:
            for it in load(name)['items']:
                if a.answered and not awaiting_claude(it):
                    continue
                if a.all or it['status'] == 'open':
                    print(describe(name, it)); n += 1
        print(f'{n} item(s)')
        return

    if a.cmd in ('comment', 'suggest'):
        name = resolve_chapter(a.chapter)
        texts = chapter_texts(name)
        if a.cmd == 'comment' and a.whole:
            anchor = {'chapter': True}
        elif a.cmd == 'comment' and a.start:
            if not a.end:
                raise SystemExit('Use --to with --from.')
            anchor = make_anchor(texts, a.start)
            end = make_anchor(texts, a.end)
            anchor.update({'end': end['quote'], 'end_prefix': end['prefix'], 'end_suffix': end['suffix']})
        else:
            if not a.quote:
                raise SystemExit('Give --quote (or --from/--to, or --chapter).')
            anchor = make_anchor(texts, a.quote, a.prefix, a.suffix)
        if a.cmd == 'suggest':
            item = new_item('suggestion', anchor, a.text, a.author, a.replace, a.type)
        else:
            if not a.text:
                raise SystemExit('Give --text for the comment.')
            item = new_item('comment', anchor, a.text, a.author)
        add(name, item)
        print('added', item['id'], 'on', name)
        return

    if a.cmd == 'reply':
        name, data, it = find_item(a.id)
        update(name, 'reply', id=a.id, text=a.text, author=a.author)
        print('replied on', a.id)
        return

    if a.cmd == 'resolve':
        name, data, it = find_item(a.id)
        update(name, 'status', id=a.id, status='resolved')
        print('resolved', a.id)
        return

    if a.cmd == 'import':
        rows = json.load(open(a.file, encoding='utf-8'))
        ok = bad = 0
        for r in rows:
            try:
                name = resolve_chapter(r['chapter'])
                texts = chapter_texts(name)
                anchor = {'chapter': True} if r.get('whole') else make_anchor(texts, r['quote'], r.get('prefix', ''), r.get('suffix', ''))
                kind = 'suggestion' if 'replace' in r else 'comment'
                add(name, new_item(kind, anchor, r.get('text', ''), r.get('author', 'Claude'), r.get('replace'), r.get('type')))
                ok += 1
            except SystemExit as e:
                bad += 1
                print('skipped:', r.get('chapter'), '-', e, file=sys.stderr)
        print(f'imported {ok}, skipped {bad}')


if __name__ == '__main__':
    main()
