#!/usr/bin/env python3
"""Book Studio: a local visual editor for the manuscript.

    python3 studio/server.py [--port 8795]

Then open http://127.0.0.1:8795. It reads and writes the Markdown in
manuscript/, makes git commits when you save a version, and runs the ebook
build. Python standard library only. Listens on this Mac only.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'studio'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import review  # noqa: E402
import structure  # noqa: E402
import production  # noqa: E402
import design as design_settings  # noqa: E402  (scripts/design.py)
MS = os.path.join(ROOT, 'manuscript')
STATIC = os.path.join(ROOT, 'studio', 'static')
NAME = re.compile(r'^[a-z0-9][a-z0-9-]*\.md$')
REV = re.compile(r'^[0-9a-f]{7,40}$')
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
         '.jpg': 'image/jpeg', '.png': 'image/png', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.otf': 'font/otf', '.epub': 'application/epub+zip',
         '.xhtml': 'application/xhtml+xml; charset=utf-8', '.pdf': 'application/pdf', '.jpeg': 'image/jpeg'}


def git(*args, check=True):
    r = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
    return r.stdout


def digest(text):
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


def order():
    with open(os.path.join(MS, 'order.txt'), encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip() and not l.startswith('#')]


def book_title():
    try:
        m = re.search(r'^title:\s*(.+)$', open(os.path.join(ROOT, 'book.yaml'), encoding='utf-8').read(), re.M)
        return m.group(1).strip().strip('"') if m else ''
    except OSError:
        return ''


PREVIEW = os.path.join(ROOT, 'build', 'preview')
EPUB_OUT = os.path.join(ROOT, 'build', 'book.epub')


def unpack_preview():
    if os.path.isdir(PREVIEW):
        shutil.rmtree(PREVIEW)
    with zipfile.ZipFile(EPUB_OUT) as z:
        z.extractall(PREVIEW)


def preview_info():
    if not os.path.exists(EPUB_OUT):
        return {'built': False}
    if not os.path.isdir(PREVIEW) or os.path.getmtime(PREVIEW) < os.path.getmtime(EPUB_OUT):
        unpack_preview()
    newest = max([os.path.getmtime(os.path.join(MS, f)) for f in os.listdir(MS)] + [os.path.getmtime(os.path.join(ROOT, 'book.yaml'))])
    opf_rel = re.search(r'full-path="([^"]+)"', open(os.path.join(PREVIEW, 'META-INF', 'container.xml')).read()).group(1)
    base = os.path.dirname(opf_rel)
    opf = open(os.path.join(PREVIEW, opf_rel), encoding='utf-8').read()
    items = {}
    for m in re.finditer(r'<item\b([^>]*)/?>', opf):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        items[a.get('id')] = a.get('href')
    spine = []
    for idref in re.findall(r'<itemref\b[^>]*idref="([^"]+)"', opf):
        href = items.get(idref, '')
        if not href.endswith('.xhtml') or 'cover' in href or 'nav' in href:
            continue
        x = open(os.path.join(PREVIEW, base, href), encoding='utf-8').read()
        h = re.search(r'<h[12][^>]*>(.*?)</h[12]>', x, re.S)
        spine.append({'href': f'{base}/{href}' if base else href, 'title': re.sub(r'<[^>]+>|\s+', ' ', h.group(1)).strip() if h else ''})
    files = order()
    mapping = {f: spine[i]['href'] for i, f in enumerate(files) if i < len(spine)} if len(files) == len(spine) else {}
    return {'built': True, 'stale': newest > os.path.getmtime(EPUB_OUT), 'spine': spine, 'map': mapping}


PAGES = os.path.join(ROOT, 'build', 'print-pages')
PRINT_PDF = os.path.join(ROOT, 'build', 'book-print-kdp.pdf')


def print_pages():
    """Render the paperback PDF to one image per page (cached until the PDF changes)."""
    if not os.path.exists(PRINT_PDF):
        return {'count': 0}
    stamp = os.path.join(PAGES, '.source-mtime')
    mtime = str(os.path.getmtime(PRINT_PDF))
    if not (os.path.exists(stamp) and open(stamp).read() == mtime):
        if os.path.isdir(PAGES):
            shutil.rmtree(PAGES)
        os.makedirs(PAGES)
        subprocess.run(['gs', '-q', '-dNOPAUSE', '-dBATCH', '-sDEVICE=pnggray', '-r120', '-dTextAlphaBits=4',
                        '-dGraphicsAlphaBits=4', f'-sOutputFile={PAGES}/page-%03d.png', PRINT_PDF], check=True)
        with open(stamp, 'w') as f:
            f.write(mtime)
    count = len([f for f in os.listdir(PAGES) if f.endswith('.png')])
    return {'count': count, 'version': mtime}


def has_print_target():
    try:
        return re.search(r'^pdf:', open(os.path.join(ROOT, 'Makefile'), encoding='utf-8').read(), re.M) is not None
    except OSError:
        return False


def changed_files():
    out = git('status', '--porcelain', '--', 'manuscript')
    return sorted({os.path.basename(l[3:].strip().strip('"')) for l in out.splitlines() if l.strip()})


def heading_of(text):
    for line in text.splitlines():
        m = re.match(r'^(#{1,6}) (.*?)(\s+\{([^{}]*)\})?$', line)
        if m:
            attrs = m.group(4) or ''
            num = re.search(r'number="([^"]*)"', attrs)
            return {'level': len(m.group(1)), 'title': m.group(2),
                    'number': num.group(1) if num else None,
                    'part': '.part' in attrs, 'hidden': '.hidden-title' in attrs}
    return {'level': 1, 'title': '', 'number': None, 'part': False, 'hidden': False}


def words(text):
    """Words a reader reads: no notes, attributes, pictures or comments."""
    text = re.sub(r'^\[\^[^\]]+\]:.*$', ' ', text, flags=re.M)       # notes don't count
    text = re.sub(r'<!--.*?-->', ' ', text, flags=re.S)
    # a fence line (::: name) is markup, but only that line: what's inside the box counts
    text = re.sub(r'\{[^{}]*\}|\[\^[^\]]+\]|!\[[^\]]*\]\([^)]*\)|\]\([^)]*\)|:::[^\n]*', ' ', text)
    return len(re.findall(r'[\w’\']+', text))


def review_pile():
    """Every comment and suggestion in book order, each with the paragraph
    it is anchored in, for going through them one at a time."""
    out = []
    for name in order():
        items = review.load(name)['items']
        if not items or not os.path.exists(os.path.join(MS, name)):
            continue
        info = structure.info(name)
        texts = review.chapter_texts(name)
        rows = []
        for it in items:
            a, context, pos = it.get('anchor') or {}, None, (-1, 0)
            if a.get('image'):
                context = {'text': a['quote'], 'start': 0, 'end': len(a['quote']), 'picture': True}
            elif a.get('quote') and not a.get('chapter'):
                hit = review.locate(texts, a)
                if hit:
                    li, at = hit
                    end = at + len(a['quote'])
                    if a.get('end'):
                        e = texts[li].find(a['end'], end)
                        end = e + len(a['end']) if e >= 0 else end
                    context = {'text': texts[li], 'start': at, 'end': end}
                    pos = (li, at)
            rows.append((pos, {'file': name, 'title': info['title'], 'number': info['number'], 'type': info['type'],
                               'itemType': review.item_type(it), 'item': it, 'context': context}))
        # in reading order: notes on the whole chapter first, then by place in the text
        out.extend(r for _, r in sorted(rows, key=lambda r: r[0]))
    return out


def open_types(name):
    """Open items waiting on the author in a chapter, by type."""
    out = {t: 0 for t in review.TYPES}
    for it in review.load(name)['items']:
        if review.needs_author(it):
            out[review.item_type(it)] += 1
    return out


def accept_all(names, typ):
    """Accept every open suggestion of one type in these chapters. Each
    chapter's are applied from the end backwards, so the ones before them
    keep their places."""
    accepted, failed = 0, []
    for name in names:
        texts = review.chapter_texts(name)
        todo = []
        for it in review.load(name)['items']:
            if it.get('kind') == 'suggestion' and review.needs_author(it) and review.item_type(it) == typ:
                hit = None if it['anchor'].get('image') else review.locate(texts, it['anchor'])
                todo.append((hit or (-1, 0), it['id']))
        for _, iid in sorted(todo, reverse=True):
            try:
                review.update(name, 'accept', id=iid)
                accepted += 1
            except ValueError as e:
                failed.append({'file': name, 'id': iid, 'error': str(e)})
    return accepted, failed


def yaml_block(path, key, indent):
    """The `key:` mapping at `indent` spaces in a simple YAML file, as
    {name: {field: value}} or {name: value}. Enough for book.yaml and
    print.yaml, which stay in this plain shape."""
    out, inside, name = {}, False, None
    with open(path, encoding='utf-8') as f:
        for raw in f:
            line = raw.split(' #')[0].rstrip() if not raw.lstrip().startswith('#') else ''
            if not line.strip():
                continue
            pad = len(line) - len(line.lstrip())
            if not inside:
                inside = pad == indent and line.strip() == key + ':'
                continue
            if pad <= indent:
                break
            k, _, v = line.strip().partition(':')
            v = v.strip().strip('"\'')
            if pad == indent + 2:
                name = k
                out[name] = v if v else {}
            elif name and isinstance(out[name], dict):
                out[name][k] = v
    return out


def design():
    """The design settings in book.yaml and the choices for each."""
    return design_settings.describe()


def pictures():
    """How each picture appears in the ebook and in print."""
    ebook = yaml_block(os.path.join(ROOT, 'book.yaml'), 'ebook-images', 0)
    prn = yaml_block(os.path.join(ROOT, 'print.yaml'), 'images', 2)
    names = set(ebook) | set(prn)
    return {n: {'ebook': ebook.get(n) or '100%', 'print': prn.get(n) or {}} for n in sorted(names)}


class Handler(BaseHTTPRequestHandler):
    server_version = 'BookStudio/1'

    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (self.command, self.path))

    # ---- helpers ----
    def send(self, code, body, ctype='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n) or b'{}')

    def file_path(self, name):
        if not name or not NAME.match(name):
            raise ValueError('bad file name')
        return os.path.join(MS, name)

    def serve_file(self, base, rel):
        path = os.path.realpath(os.path.join(base, rel))
        if not path.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(path):
            return self.send(404, {'error': 'not found'})
        with open(path, 'rb') as f:
            self.send(200, f.read(), TYPES.get(os.path.splitext(path)[1], 'application/octet-stream'))

    # ---- routes ----
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ('/', '/index.html'):
                return self.serve_file(STATIC, 'index.html')
            for prefix, base in (('/static/', STATIC), ('/preview/', PREVIEW), ('/build/', os.path.join(ROOT, 'build')),
                                 ('/images/', os.path.join(ROOT, 'images')),
                                 ('/fonts/', os.path.join(ROOT, 'fonts')), ('/styles/', os.path.join(ROOT, 'styles'))):
                if u.path.startswith(prefix):
                    return self.serve_file(base, u.path[len(prefix):])
            if u.path == '/api/book':
                changed = set(changed_files())
                items = []
                for name in order():
                    p = os.path.join(MS, name)
                    if not os.path.exists(p):
                        continue
                    text = open(p, encoding='utf-8').read()
                    items.append({**structure.info(name), 'words': words(text), 'changed': name in changed,
                                  'open': sum(review.needs_author(it) for it in review.load(name)['items']),
                                  'openTypes': open_types(name)})
                return self.send(200, {'title': book_title(), 'branch': git('rev-parse', '--abbrev-ref', 'HEAD', check=False).strip(),
                                       'last': git('log', '-1', '--format=%h %ad %s', '--date=short', check=False).strip(),
                                       'chapters': items, 'changed': sorted(changed)})
            if u.path == '/api/review-pile':
                return self.send(200, {'items': review_pile()})
            if u.path == '/api/design':
                return self.send(200, design())
            if u.path == '/api/timeline':
                return self.send(200, production.timeline())
            if u.path == '/api/search':
                scope = q.get('scope') or 'book'
                files = None if scope == 'book' else [os.path.basename(self.file_path(scope))]
                return self.send(200, production.search(q.get('q', ''), q.get('case') == '1', q.get('words') == '1', files))
            if u.path == '/api/style':
                if q.get('name'):
                    return self.send(200, {'flags': production.lint(os.path.basename(self.file_path(q['name'])))})
                return self.send(200, production.style_summary())
            if u.path == '/api/publish':
                return self.send(200, production.status())
            if u.path == '/api/pictures':
                return self.send(200, {'pictures': pictures()})
            if u.path == '/api/types':
                return self.send(200, {'types': [{'type': k, 'label': v[0], 'group': v[1], 'title': v[2]}
                                                 for k, v in structure.TYPES.items()]})
            if u.path == '/api/file':
                p = self.file_path(q.get('name'))
                text = open(p, encoding='utf-8').read()
                return self.send(200, {'name': q['name'], 'text': text, 'hash': digest(text)})
            if u.path == '/api/review':
                name = os.path.basename(self.file_path(q.get('name')))
                return self.send(200, review.load(name))
            if u.path == '/api/print-pages':
                return self.send(200, print_pages())
            if u.path == '/api/preview':
                info = preview_info()
                pdfs = sorted(f for f in os.listdir(os.path.join(ROOT, 'build')) if f.startswith('book-print') and f.endswith('.pdf')) if os.path.isdir(os.path.join(ROOT, 'build')) else []
                return self.send(200, {**info, 'print': has_print_target(), 'pdfs': pdfs})
            if u.path == '/api/plain':
                name = os.path.basename(self.file_path(q.get('name')))
                return self.send(200, {'texts': review.chapter_texts(name)})
            if u.path == '/api/history':
                rel = 'manuscript/' + os.path.basename(self.file_path(q.get('name')))
                out = git('log', '--format=%h%x09%ad%x09%s', '--date=short', '--', rel)
                rows = [dict(zip(('rev', 'date', 'subject'), l.split('\t', 2))) for l in out.splitlines() if l]
                return self.send(200, {'versions': rows})
            if u.path == '/api/diff':
                rel = 'manuscript/' + os.path.basename(self.file_path(q.get('name')))
                rev = q.get('rev', '')
                if not REV.match(rev):
                    raise ValueError('bad version')
                if q.get('mode') == 'since':
                    args = [rev, '--', rel]                       # that version -> the file now
                else:
                    parent = git('rev-parse', '--verify', '--quiet', rev + '^', check=False).strip()
                    args = [parent or '4b825dc642cb6eb9a060e54bf8d69288fbee4904', rev, '--', rel]
                out = git('diff', '--word-diff=porcelain', '--word-diff-regex=[^[:space:]]+', '-U2', *args)
                return self.send(200, {'diff': out})
            return self.send(404, {'error': 'not found'})
        except (ValueError, FileNotFoundError, RuntimeError) as e:
            return self.send(400, {'error': str(e)})

    def do_PUT(self):
        u = urlparse(self.path)
        try:
            if u.path == '/api/file':
                b = self.body()
                p = self.file_path(b.get('name'))
                current = open(p, encoding='utf-8').read()
                if b.get('base') != digest(current):
                    return self.send(409, {'error': 'This chapter changed on disk since you opened it.',
                                           'text': current, 'hash': digest(current)})
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(b['text'])
                return self.send(200, {'hash': digest(b['text'])})
            return self.send(404, {'error': 'not found'})
        except (ValueError, FileNotFoundError) as e:
            return self.send(400, {'error': str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            b = self.body()
            if u.path == '/api/design':
                design_settings.save(b.get('changes') or {})
                return self.send(200, design())
            if u.path == '/api/timeline':
                op = b.get('op')
                if op == 'name':
                    production.name_version(b.get('rev'), b.get('name'))
                elif op == 'unname':
                    production.remove_name(b.get('tag'))
                elif op == 'restore':
                    production.restore(b.get('rev'), os.path.basename(self.file_path(b.get('file'))))
                elif op == 'backup':
                    production.backup()
                else:
                    raise ValueError('unknown history action')
                return self.send(200, production.timeline())
            if u.path == '/api/replace':
                scope = b.get('scope') or 'book'
                files = None if scope == 'book' else [os.path.basename(self.file_path(scope))]
                return self.send(200, production.replace(b.get('q', ''), b.get('replacement', ''), bool(b.get('case')),
                                                         bool(b.get('words')), files, b.get('ids')))
            if u.path == '/api/style':
                op = b.get('op')
                if op == 'fix':
                    names = [os.path.basename(self.file_path(b['name']))] if b.get('name') else None
                    return self.send(200, production.style_fix(names, ids=b.get('ids'), severity=b.get('severity')))
                if op in ('ignore', 'unignore'):
                    production.style_ignore(b.get('id'), op == 'ignore')
                    return self.send(200, {'ok': True})
                raise ValueError('unknown house style action')
            if u.path == '/api/publish':
                op = b.get('op')
                if op == 'build-ebook':
                    r = production.build_ebook()
                    if r.get('ok'):
                        unpack_preview()
                    return self.send(200, r)
                if op == 'build-print':
                    return self.send(200, production.build_print())
                if op == 'layout':
                    return self.send(200, production.layout_op(b.get('action'), b.get('id')))
                if op == 'layout-page':
                    return self.send(200, production.layout_page(b.get('page'), b.get('id')))
                if op == 'layout-refresh':
                    return self.send(200, {'layout': production.layout_refresh()})
                if op == 'sent':
                    return self.send(200, production.mark_sent(b.get('store'), b.get('note', '')))
                if op == 'reveal':
                    production.reveal(b.get('file'))
                    return self.send(200, {'ok': True})
                raise ValueError('unknown publish action')
            if u.path == '/api/commit':
                msg = (b.get('message') or '').strip()
                if not msg:
                    raise ValueError('Write a short note about what changed.')
                paths = ['manuscript', 'book.yaml'] + (['review'] if os.path.isdir(os.path.join(ROOT, 'review')) else [])
                if not git('status', '--porcelain', '--', *paths).strip():
                    raise ValueError('There are no changes to save.')
                git('add', '-A', '--', *paths)
                git('commit', '-q', '-m', msg)
                return self.send(200, {'last': git('log', '-1', '--format=%h %ad %s', '--date=short', check=False).strip()})
            if u.path == '/api/review':
                name = os.path.basename(self.file_path(b.get('name')))
                op = b.get('op')
                if op == 'add':
                    kind = 'suggestion' if b.get('replacement') is not None else 'comment'
                    item = review.new_item(kind, b['anchor'], b.get('text', ''), b.get('author') or 'Author', b.get('replacement'))
                    review.add(name, item)
                    return self.send(200, review.load(name))
                if op == 'accept-all':
                    typ = b.get('type')
                    if typ not in review.TYPES:
                        raise ValueError('unknown review type')
                    names = [n for n in order() if os.path.exists(review.review_path(n))] if b.get('scope') == 'book' else [name]
                    accepted, failed = accept_all(names, typ)
                    return self.send(200, {**review.load(name), 'accepted': accepted, 'failed': failed})
                if op in ('reply', 'status', 'delete', 'accept'):
                    return self.send(200, review.update(name, op, **{k: v for k, v in b.items() if k not in ('name', 'op')}))
                raise ValueError('unknown review action')
            if u.path == '/api/build':
                r = subprocess.run(['make', 'epub'], cwd=ROOT, capture_output=True, text=True)
                if r.returncode != 0:
                    return self.send(200, {'ok': False, 'log': (r.stdout + r.stderr)[-3000:]})
                unpack_preview()
                kobo = subprocess.run(['make', 'kobo'], cwd=ROOT, capture_output=True, text=True) \
                    if re.search(r'^kobo:', open(os.path.join(ROOT, 'Makefile'), encoding='utf-8').read(), re.M) else None
                ref = production.reference_epub()
                chk = subprocess.run([sys.executable, '-I', 'scripts/compare_text.py', ref, 'build/book.epub'],
                                     cwd=ROOT, capture_output=True, text=True) if ref else None
                v = subprocess.run(['epubcheck', 'build/book.epub'], cwd=ROOT, capture_output=True, text=True)
                messages = next((l for l in (v.stdout + v.stderr).splitlines() if l.startswith('Messages')), 'epubcheck not run')
                files = ['build/book.epub'] + (['build/book.kepub.epub (Kobo)'] if kobo and kobo.returncode == 0 else [])
                return self.send(200, {'ok': True, 'check': (chk.stdout.splitlines() or [''])[0] if chk else '', 'epubcheck': messages,
                                       'files': files})
            if u.path == '/api/build-print':
                if not has_print_target():
                    raise ValueError('The print build is not set up in this branch yet.')
                r = subprocess.run(['make', 'pdf'], cwd=ROOT, capture_output=True, text=True)
                pdfs = sorted(f for f in os.listdir(os.path.join(ROOT, 'build')) if f.startswith('book-print') and f.endswith('.pdf'))
                return self.send(200, {'ok': r.returncode == 0, 'log': (r.stdout + r.stderr)[-3000:], 'pdfs': pdfs})
            if u.path == '/api/open-pdf':
                production.open_path(os.path.join(ROOT, 'build', 'book-print-kdp.pdf'))
                return self.send(200, {'ok': True})
            if u.path == '/api/open-epub':
                production.open_path(os.path.join(ROOT, 'build', 'book.epub'))
                return self.send(200, {'ok': True})
            if u.path == '/api/structure/order':
                return self.send(200, {'changed': structure.set_order(b.get('order') or [])})
            if u.path == '/api/structure/new':
                name = structure.new_section(b.get('type'), b.get('title'), b.get('after'), b.get('inPart'))
                return self.send(200, {'file': name})
            if u.path == '/api/structure/settings':
                name = os.path.basename(self.file_path(b.get('file')))
                structure.update_settings(name, title=b.get('title'), sub=b.get('subtitle'), hidden=b.get('hidden'),
                                          listed=b.get('listed'), numbered=b.get('numbered'), in_part=b.get('inPart'),
                                          kind=b.get('type'), editions=b.get('editions'))
                return self.send(200, {'ok': True})
            if u.path == '/api/structure/delete':
                name = os.path.basename(self.file_path(b.get('file')))
                structure.delete_section(name)
                return self.send(200, {'ok': True})
            return self.send(404, {'error': 'not found'})
        except (ValueError, RuntimeError) as e:
            return self.send(400, {'error': str(e)})


def already_running(url):
    import urllib.request
    try:
        with urllib.request.urlopen(url + '/api/book', timeout=2) as r:
            return 'chapters' in json.loads(r.read())
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8795)
    ap.add_argument('--open', action='store_true', help='open the studio in the browser')
    args = ap.parse_args()
    url = f'http://127.0.0.1:{args.port}'
    try:
        srv = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    except OSError:
        if already_running(url):
            print(f'Book Studio is already running: {url}', flush=True)
            if args.open:
                production.open_path(url)
            return
        sys.exit(f'Port {args.port} is in use by another program. Try: python3 studio/server.py --port {args.port + 1}')
    print(f'Book Studio: {url}  (Ctrl+C to stop)', flush=True)
    if args.open:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')


if __name__ == '__main__':
    main()
