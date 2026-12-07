"""Book Studio's production tools.

- History: every saved version of the whole book, who made it, which
  chapters it touched, named versions, and restoring a chapter.
- Find and replace across the book, in the text as a reader sees it.
- House style: the October 2026 style rules as checks, with fixes.
- Publish: build every edition, run every check, and record which version
  went to which store (as git tags, so the record travels with the book).

Python standard library only, like the rest of the studio.
"""
import hashlib, json, os, re, subprocess, sys, threading, time

import review
import structure

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MS = os.path.join(ROOT, 'manuscript')
BUILD = os.path.join(ROOT, 'build')
RESULTS = os.path.join(BUILD, 'publish.json')
STYLE_IGNORE = os.path.join(ROOT, 'editorial', 'style-ignore.json')
SOURCES = ['manuscript', 'book.yaml', 'print.yaml']

# The print checks need a Python with PyMuPDF (`pip install pymupdf`); the
# studio itself needs only the standard library. Set BOOK_PYTHON to choose
# one, or the first of these that has PyMuPDF is used for builds and checks.
def _build_python():
    candidates = [os.environ.get('BOOK_PYTHON'), sys.executable, '/opt/homebrew/bin/python3',
                  '/usr/local/bin/python3', '/opt/anaconda3/bin/python3', '/usr/bin/python3']
    for py in filter(None, candidates):
        if os.path.exists(py) and subprocess.run([py, '-c', 'import fitz'], capture_output=True).returncode == 0:
            return py
    return sys.executable


PY = _build_python()
BUILD_ENV = dict(os.environ)
BUILD_ENV['PATH'] = os.path.dirname(PY) + os.pathsep + BUILD_ENV.get('PATH', '')
BUILD_LOCK = threading.Lock()


def git(*args, check=True):
    r = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
    return r.stdout


def run(cmd, timeout=900):
    """Run a build step with the build Python first on PATH."""
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=BUILD_ENV, timeout=timeout)


def chapters():
    return [n for n in structure.order() if os.path.exists(os.path.join(MS, n))]


def title_of(name):
    try:
        info = structure.info(name)
        num = info.get('number')
        return (f'{num}. ' if num and info.get('type') == 'chapter' else '') + (info.get('title') or name)
    except Exception:
        return name


def read(name):
    with open(os.path.join(MS, name), encoding='utf-8') as f:
        return f.read()


def write(name, text):
    with open(os.path.join(MS, name), 'w', encoding='utf-8') as f:
        f.write(text)


def unsaved():
    """Files changed since the last saved version."""
    out = git('status', '--porcelain', '--', *SOURCES)
    return sorted({l[3:].strip().strip('"') for l in out.splitlines() if l.strip()})


# ---------------------------------------------------------------- positions

def replace_spans(text, spans):
    """Apply [(leaf, at, length, replacement)] (reader-text positions) to a
    chapter's Markdown. Returns (new text, applied, skipped). A span that
    crosses formatting or a line break is skipped: those need a hand edit."""
    ls = review.leaves(text)
    lines = review._leaf_lines(text, ls)
    edits, skipped = [], 0
    for li, at, length, new in spans:
        if li >= len(ls):
            skipped += 1; continue
        leaf = ls[li]
        pt, idx = review.plain_map(leaf)
        if at + length > len(pt) or length <= 0:
            skipped += 1; continue
        s0, s1 = idx[at], idx[at + length - 1] + 1
        if leaf[s0:s1] != pt[at:at + length] or '\n' in leaf[s0:s1]:
            skipped += 1; continue
        ln = leaf.count('\n', 0, s0)
        col = s0 - (leaf.rfind('\n', 0, s0) + 1)
        start = lines[li][ln][0] + col
        edits.append((start, start + (s1 - s0), new))
    edits.sort(reverse=True)
    last, applied = None, 0
    for a, b, new in edits:
        if last is not None and b > last:      # overlapping: keep the later one only
            skipped += 1; continue
        text = text[:a] + new + text[b:]
        last, applied = a, applied + 1
    return text, applied, skipped


def context(t, at, length, n=60):
    a = max(0, at - n)
    b = min(len(t), at + length + n)
    return ('…' if a > 0 else '') + t[a:at], t[at:at + length], t[at + length:b] + ('…' if b < len(t) else '')


# ---------------------------------------------------------------- find and replace

def _pattern(q, case, words):
    p = re.escape(q)
    if words:
        p = r'(?<!\w)' + p + r'(?!\w)'
    return re.compile(p, 0 if case else re.I)


def search(q, case=False, words=False, files=None, limit=500):
    if not q:
        return {'hits': [], 'total': 0}
    pat = _pattern(q, case, words)
    hits = []
    for name in files or chapters():
        texts = [review.plain(l) for l in review.leaves(read(name))]
        for li, t in enumerate(texts):
            for m in pat.finditer(t):
                before, match, after = context(t, m.start(), m.end() - m.start())
                hits.append({'id': f'{name}:{li}:{m.start()}', 'file': name, 'title': title_of(name), 'leaf': li,
                             'at': m.start(), 'len': m.end() - m.start(), 'before': before, 'match': match, 'after': after})
    return {'hits': hits[:limit], 'total': len(hits)}


def replace(q, replacement, case=False, words=False, files=None, ids=None):
    found = search(q, case, words, files, limit=10 ** 6)['hits']
    want = set(ids) if ids is not None else None
    by_file = {}
    for h in found:
        if want is None or h['id'] in want:
            by_file.setdefault(h['file'], []).append((h['leaf'], h['at'], h['len'], replacement))
    changed, skipped = {}, 0
    for name, spans in by_file.items():
        text, n, s = replace_spans(read(name), spans)
        skipped += s
        if n:
            write(name, text)
            changed[name] = n
    return {'changed': changed, 'replaced': sum(changed.values()), 'skipped': skipped}


# ---------------------------------------------------------------- house style

ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen ' \
       'seventeen eighteen nineteen'.split()
TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
MONTHS = r'(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)'
ELISIONS = ('em', 'til', 'cause', 'tis', 'twas', 'n')


def number_words(n):
    if n < 20:
        return ONES[n]
    t, o = divmod(n, 10)
    return TENS[t - 2] + ('' if o == 0 else '-' + ONES[o])


def _curly_double(t, i):
    prev = t[i - 1] if i else ' '
    return '“' if prev.isspace() or prev in '([{—–-/‘' else '”'


def _curly_single(t, i):
    prev = t[i - 1] if i else ' '
    nxt = t[i + 1:i + 6]
    if (prev.isspace() or prev in '([{—–-/“') and nxt[:1].isalpha():
        word = re.match(r'[a-zA-Z]+', nxt)
        if word and word.group(0).lower() in ELISIONS:
            return '’'
        return '‘'
    return '’'


# (rule, label, severity, pattern, replacement: str or function(text, match) -> str)
# "fix": one right answer, fixed in bulk; "look": usually right, but the author decides.
RULES = [
    ('straight-double', 'Straight quote mark', 'fix', re.compile(r'"'), lambda t, m: _curly_double(t, m.start())),
    ('straight-single', 'Straight apostrophe or quote mark', 'fix', re.compile(r"'"), lambda t, m: _curly_single(t, m.start())),
    ('ellipsis', 'Three dots (house style is the … character)', 'fix', re.compile(r'(?<!\.)\.\.\.(?!\.)'), '…'),
    ('spaced-hyphen', 'Hyphen used as a dash (house style is a spaced en dash)', 'fix', re.compile(r'(?<=\w) - (?=\w)'), ' – '),
    ('double-dash', 'Two hyphens (house style is a spaced en dash)', 'fix', re.compile(r' ?--+ ?'), ' – '),
    ('double-space', 'Two spaces between words', 'fix', re.compile(r'(?<=\S)  +(?=\S)'), ' '),
    ('seven-eleven', '7-Eleven is spelled “7-Eleven”', 'fix', re.compile(r'\b7-11\b'), '7-Eleven'),
    ('us', 'U.S. takes periods', 'look', re.compile(r'\bUS\b(?!-)|\bU\.S(?!\.)\b|\bU\. S\.'), 'U.S.'),
    ('em-dash', 'Em dash (house style is a spaced en dash, unless it is inside someone else’s quote)', 'look',
     re.compile(r' ?— ?'), ' – '),
    ('couple', '“A couple” takes “of” before a noun', 'look', re.compile(r'\b([Aa]) couple (?!of\b|who\b|that\b|and\b|in\b|on\b|at\b)(?=[a-z])'),
     lambda t, m: m.group(1) + ' couple of '),
    ('number', 'Number under one hundred (spelled out, unless it is money, a percentage, an age or a date)', 'look',
     re.compile(r'(?<![\w$#£€.,:/–-])([1-9]\d?)(?![\w%:/]|[.,]\d|-\w|\s?(?:%|percent|am\b|pm\b|a\.m|p\.m))'),
     lambda t, m: number_words(int(m.group(1)))),
]


def _ignored():
    try:
        with open(STYLE_IGNORE, encoding='utf-8') as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def _save_ignored(ids):
    os.makedirs(os.path.dirname(STYLE_IGNORE), exist_ok=True)
    with open(STYLE_IGNORE, 'w', encoding='utf-8') as f:
        json.dump(sorted(ids), f, indent=1)
        f.write('\n')


def _skip_number(t, m):
    before = t[max(0, m.start() - 12):m.start()]
    if re.search(r'(?:Chapter|Part|Step|No\.|page|pages|p\.|#|Psalm|ages?|aged|turned|age of)\s*$', before, re.I):
        return True
    if re.match(r'(?:\s|-)(?:years?|year-old|years-old)(?:\s|-)old\b|-year-old', t[m.end():m.end() + 14]):
        return True                                        # ages: "33 years old", "a 5-year-old"
    if re.search(r'\bages?\s+\d+\s*(?:to|and|–|-)\s*$', t[max(0, m.start() - 20):m.start()]):
        return True                                        # the second number in "ages 22 to 65"
    if re.search(MONTHS + r'\s*$', before):
        return True
    return False


def lint_text(name, text, ignored=None):
    ignored = _ignored() if ignored is None else ignored
    heads = {m.group(1).strip() for m in re.finditer(r'^#{1,6} (.*?)(?:\s+\{[^{}]*\})?\s*$', text, re.M)}
    notes = {m.group(1) for m in re.finditer(r'^\[\^[^\]]+\]:\s*(.*)$', text, re.M)}
    flags = []
    for li, leaf in enumerate(review.leaves(text)):
        t = review.plain(leaf)
        is_note = leaf in notes
        urls = [(u.start(), u.end()) for u in re.finditer(r'https?://\S+|www\.\S+', t)]
        for rule, label, sev, pat, rep in RULES:
            if is_note and rule in ('number', 'couple', 'us', 'em-dash'):
                continue
            if leaf.strip() in heads and rule == 'number':
                continue
            for m in pat.finditer(t):
                if any(a <= m.start() < b for a, b in urls):
                    continue
                if rule == 'number' and _skip_number(t, m):
                    continue
                new = rep(t, m) if callable(rep) else rep
                if new == m.group(0):
                    continue
                prefix, suffix = t[max(0, m.start() - 40):m.start()], t[m.end():m.end() + 40]
                fid = hashlib.sha1(f'{name}|{rule}|{prefix[-24:]}|{m.group(0)}|{suffix[:24]}'.encode()).hexdigest()[:12]
                if fid in ignored:
                    continue
                flags.append({'id': fid, 'file': name, 'rule': rule, 'label': label, 'severity': sev,
                              'quote': m.group(0), 'prefix': prefix, 'suffix': suffix, 'replacement': new,
                              'hint': {'leaf': li, 'at': m.start()}, 'leaf': li, 'at': m.start()})
    return flags


def lint(name):
    return lint_text(name, read(name))


def lint_book():
    ignored = _ignored()
    out = []
    for name in chapters():
        out.extend(lint_text(name, read(name), ignored))
    return out


def style_summary():
    flags = lint_book()
    by_file = {}
    for f in flags:
        d = by_file.setdefault(f['file'], {'fix': 0, 'look': 0})
        d[f['severity']] += 1
    return {'fix': sum(1 for f in flags if f['severity'] == 'fix'), 'look': sum(1 for f in flags if f['severity'] == 'look'),
            'byFile': by_file, 'flags': flags}


def style_fix(names=None, ids=None, severity=None):
    """Apply flagged fixes: given ids, or every flag of a severity."""
    want = set(ids or [])
    fixed = skipped = 0
    for name in names or chapters():
        text = read(name)
        flags = [f for f in lint_text(name, text) if (f['id'] in want) or (severity and f['severity'] == severity)]
        if not flags:
            continue
        new, n, s = replace_spans(text, [(f['leaf'], f['at'], len(f['quote']), f['replacement']) for f in flags])
        fixed += n; skipped += s
        if n:
            write(name, new)
    return {'fixed': fixed, 'skipped': skipped}


def style_ignore(fid, on=True):
    ids = _ignored()
    (ids.add if on else ids.discard)(fid)
    _save_ignored(ids)


# ---------------------------------------------------------------- history

WHO_CLAUDE = re.compile(r'Co-Authored-By: Claude', re.I)


def tags():
    """{commit: [{tag, name, kind, store, date}]} for named and sent versions."""
    out = {}
    fmt = '%(refname:short)%1f%(*objectname)%1f%(objectname)%1f%(contents:subject)%1f%(taggerdate:short)'
    for line in git('for-each-ref', 'refs/tags', '--format=' + fmt).splitlines():
        ref, peeled, obj, subject, date = (line.split('\x1f') + [''] * 5)[:5]
        commit = peeled or obj
        if ref.startswith('named/'):
            kind, store = 'name', None
        elif ref.startswith('sent/'):
            kind, store = 'sent', ref.split('/')[1]
        else:
            continue
        out.setdefault(commit, []).append({'tag': ref, 'name': subject or ref, 'kind': kind, 'store': store, 'date': date})
    return out


def timeline(limit=600):
    raw = git('log', f'-n{limit}', '--format=%x1e%H%x1f%h%x1f%ad%x1f%s%x1f%b%x1f', '--date=short', '--numstat', '--', *SOURCES, check=False)
    marks = tags()
    titles = {}
    versions = []
    for chunk in raw.split('\x1e')[1:]:
        head, _, stats = chunk.rpartition('\x1f')
        rev, short, date, subject, body = (head.split('\x1f') + [''] * 5)[:5]
        who = 'Vellum' if subject.startswith('Vellum export') else 'Claude' if WHO_CLAUDE.search(body) else 'Author'
        files, settings = [], []
        for line in stats.strip().splitlines():
            parts = line.split('\t')
            if len(parts) != 3:
                continue
            add, dele, path = parts
            if path.startswith('manuscript/') and path.endswith('.md'):
                name = path.split('/', 1)[1]
                if name not in titles:
                    titles[name] = title_of(name) if os.path.exists(os.path.join(MS, name)) else name[:-3].replace('-', ' ')
                files.append({'file': name, 'title': titles[name], 'added': int(add) if add != '-' else 0,
                              'deleted': int(dele) if dele != '-' else 0})
            elif path in ('book.yaml', 'print.yaml'):
                settings.append(path)
        versions.append({'rev': rev, 'short': short, 'date': date, 'subject': subject, 'who': who,
                         'files': files, 'settings': settings, 'marks': marks.get(rev, [])})
    return {'versions': versions, 'unsaved': unsaved(), 'head': versions[0]['rev'] if versions else None}


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:48] or 'version'


def name_version(rev, name):
    name = (name or '').strip()
    if not name:
        raise ValueError('Give the version a name.')
    if not re.fullmatch(r'[0-9a-f]{7,40}', rev or ''):
        raise ValueError('Unknown version.')
    tag = 'named/' + _slug(name)
    if git('tag', '-l', tag).strip():
        tag += '-' + rev[:7]
    git('tag', '-a', tag, '-m', name, rev)
    return tag


def remove_name(tag):
    if not (tag or '').startswith(('named/', 'sent/')):
        raise ValueError('Only named and sent versions can be removed.')
    git('tag', '-d', tag)


def restore(rev, name):
    """Put a chapter back the way it was in a saved version. It shows up as
    a change to save, so nothing is lost: the current text stays in history."""
    if not re.fullmatch(r'[0-9a-f]{7,40}', rev or '') or not re.fullmatch(r'[a-z0-9][a-z0-9-]*\.md', name or ''):
        raise ValueError('Unknown version or chapter.')
    r = subprocess.run(['git', 'show', f'{rev}:manuscript/{name}'], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError('That chapter did not exist in that version.')
    write(name, r.stdout)


def backup():
    """Send saved versions and their names to GitHub."""
    branch = git('rev-parse', '--abbrev-ref', 'HEAD').strip()
    git('push', '-q', 'origin', branch)
    git('push', '-q', 'origin', '--tags')
    return {'branch': branch}


def backup_state():
    try:
        branch = git('rev-parse', '--abbrev-ref', 'HEAD').strip()
        ahead = int(git('rev-list', '--count', f'origin/{branch}..HEAD', check=False).strip() or 0)
        return {'branch': branch, 'ahead': ahead}
    except (RuntimeError, ValueError):
        return {'branch': None, 'ahead': None}


# ---------------------------------------------------------------- publish

STORES = [
    {'id': 'kdp-ebook', 'name': 'Amazon Kindle', 'where': 'KDP', 'file': 'build/book.epub', 'edition': 'ebook'},
    {'id': 'kdp-paperback', 'name': 'Amazon paperback', 'where': 'KDP', 'file': 'build/book-print-kdp.pdf', 'edition': 'print'},
    {'id': 'ingram', 'name': 'IngramSpark paperback', 'where': 'IngramSpark', 'file': 'build/book-print-ingram.pdf', 'edition': 'print'},
    {'id': 'apple', 'name': 'Apple Books', 'where': 'Apple Books for Authors', 'file': 'build/book.epub', 'edition': 'ebook'},
    {'id': 'kobo', 'name': 'Kobo', 'where': 'Kobo Writing Life', 'file': 'build/book.kepub.epub', 'edition': 'ebook'},
    {'id': 'google', 'name': 'Google Play Books', 'where': 'Google Play Partner Center', 'file': 'build/book.epub', 'edition': 'ebook'},
    {'id': 'bn', 'name': 'Barnes & Noble', 'where': 'B&N Press', 'file': 'build/book.epub', 'edition': 'ebook'},
]
EBOOK_INPUTS = ['manuscript', 'book.yaml', 'styles/epub.css', 'filters/book.lua', 'fonts', 'images', 'scripts/design.py']
PRINT_INPUTS = ['manuscript', 'book.yaml', 'print.yaml', 'styles/print.typ', 'styles/print-pandoc.typ', 'filters',
                'fonts', 'images/print', 'scripts/design.py']


def _newest(paths):
    newest = 0
    for p in paths:
        full = os.path.join(ROOT, p)
        if os.path.isfile(full):
            newest = max(newest, os.path.getmtime(full))
        elif os.path.isdir(full):
            for d, _, fs in os.walk(full):
                for f in fs:
                    newest = max(newest, os.path.getmtime(os.path.join(d, f)))
    return newest


def _mtime(rel):
    p = os.path.join(ROOT, rel)
    return os.path.getmtime(p) if os.path.exists(p) else None


def _iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(t)) if t else None


def results():
    try:
        with open(RESULTS, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_results(**kw):
    r = results()
    r.update(kw)
    os.makedirs(BUILD, exist_ok=True)
    with open(RESULTS, 'w', encoding='utf-8') as f:
        json.dump(r, f, indent=1)


def reference_epub():
    """An earlier edition to compare the build with: the first EPUB in reference/."""
    d = os.path.join(ROOT, 'reference')
    found = sorted(f for f in os.listdir(d) if f.endswith('.epub')) if os.path.isdir(d) else []
    return os.path.join('reference', found[0]) if found else None


def build_ebook():
    with BUILD_LOCK:
        r = run(['make', 'epub'])
        if r.returncode != 0:
            out = {'ok': False, 'log': (r.stdout + r.stderr)[-3000:], 'at': _iso(time.time())}
            _save_results(ebook=out)
            return out
        kobo = run(['make', 'kobo'])
        ref = reference_epub()
        chk = run([PY, '-I', 'scripts/compare_text.py', ref, 'build/book.epub']) if ref else None
        v = run(['epubcheck', 'build/book.epub'])
        text = v.stdout + v.stderr
        m = re.search(r'Messages: (\d+) fatals? / (\d+) errors? / (\d+) warnings?', text)
        problems = [l for l in text.splitlines() if l.startswith(('ERROR', 'FATAL', 'WARNING'))][:20]
        out = {'ok': True, 'at': _iso(time.time()), 'kobo': kobo.returncode == 0,
               'epubcheck': {'fatal': int(m.group(1)) if m else None, 'errors': int(m.group(2)) if m else None,
                             'warnings': int(m.group(3)) if m else None, 'problems': problems},
               'compare': (chk.stdout.splitlines() or [''])[0] if chk else ''}
        _save_results(ebook=out)
        return out


def build_print():
    with BUILD_LOCK:
        r = run(['make', 'pdf'])
        if r.returncode != 0:
            out = {'ok': False, 'log': (r.stdout + r.stderr)[-3000:], 'at': _iso(time.time())}
            _save_results(print=out)
            return out
        c = run(['make', 'check-pdf'])
        text = c.stdout + c.stderr
        files = []
        for m in re.finditer(r'^== (?:checks? (?:for|of) )?(build/\S+\.pdf)(.*?)(?=^== |\Z)', text, re.M | re.S):
            body = m.group(2)
            res = re.search(r'^result:\s*(.*)$', body, re.M)
            if res:
                pages = re.search(r'^pages:\s*(\d+)', body, re.M)
                problems = [l.strip().lstrip('- ') for l in body.splitlines() if l.strip().startswith('- ')][:20]
                files.append({'file': m.group(1), 'printer': m.group(2).strip().split('\n')[0].strip(' ()'),
                              'result': res.group(1).strip().rstrip(':').replace('PROBLEMS', 'problems to fix'), 'pages': int(pages.group(1)) if pages else None,
                              'problems': problems})
        words = [int(x) for x in re.findall(r'^words: .*differences: (\d+)', text, re.M)]
        out = {'ok': True, 'at': _iso(time.time()), 'checks': files, 'wordDifferences': words,
               'checkLog': text[-4000:] if not files else ''}
        _save_results(print=out)
        return out


def layout():
    """The production check's findings for the print PDF (build/layout.json)."""
    p = os.path.join(BUILD, 'layout.json')
    if not os.path.exists(p):
        return None
    with open(p, encoding='utf-8') as f:
        data = json.load(f)
    pdf = _mtime('build/book-print-kdp.pdf')
    data['stale'] = bool(pdf and os.path.getmtime(p) < pdf)
    return data


def layout_op(op, issue_id):
    if op not in ('fix', 'ignore', 'unignore') or not re.fullmatch(r'[\w-]{4,64}', issue_id or ''):
        raise ValueError('Unknown layout action.')
    if not os.path.exists(os.path.join(ROOT, 'scripts', 'check_layout.py')):
        raise ValueError('The production check is not set up yet.')
    with BUILD_LOCK:
        r = run([PY, '-I', 'scripts/check_layout.py', op, issue_id])
    out = {'ok': r.returncode == 0, 'message': (r.stdout.strip().splitlines() or [''])[-1] if r.returncode == 0
           else (r.stderr or r.stdout).strip()[-600:]}
    if op == 'fix' and r.returncode == 0:
        _save_results(print=dict(results().get('print') or {}, at=_iso(time.time())))
    out['layout'] = layout()
    return out


def layout_page(n, issue_id=None):
    """A print page as an image, with the problem boxed in red when an id is given."""
    n = int(n)
    args = [PY, '-I', 'scripts/check_layout.py', 'page', str(n)] + ([issue_id] if issue_id else [])
    if issue_id and not re.fullmatch(r'[\w-]{4,64}', issue_id):
        raise ValueError('Unknown layout problem.')
    r = run(args, timeout=120)
    path = (r.stdout.strip().splitlines() or [''])[-1]
    if r.returncode != 0 or not os.path.exists(path):
        raise ValueError('Could not draw that page.')
    rel = os.path.relpath(path, BUILD)
    return {'src': f'/build/{rel}?t={int(os.path.getmtime(path))}'}


def layout_refresh():
    with BUILD_LOCK:
        run([PY, '-I', 'scripts/check_layout.py', '--json'])
    return layout()


def sent_versions():
    """{store: {tag, date, rev, since}} for the last version sent to each store."""
    out = {}
    fmt = '%(refname:short)%1f%(*objectname)%1f%(objectname)%1f%(taggerdate:short)'
    for line in git('for-each-ref', 'refs/tags/sent', '--sort=taggerdate', '--format=' + fmt).splitlines():
        ref, peeled, obj, date = (line.split('\x1f') + [''] * 4)[:4]
        parts = ref.split('/')
        if len(parts) < 3:
            continue
        rev = peeled or obj
        since = git('rev-list', '--count', f'{rev}..HEAD', '--', 'manuscript', check=False).strip()
        out[parts[1]] = {'tag': ref, 'date': date, 'rev': rev[:7], 'since': int(since or 0)}
    return out


def status():
    head_time = float(git('log', '-1', '--format=%ct', check=False).strip() or 0)
    last = git('log', '-1', '--format=%h|%ad|%s', '--date=short', check=False).strip().split('|', 2)
    open_items = {'proofread': 0, 'copyedit': 0, 'comment': 0}
    for name in chapters():
        for it in review.load(name)['items']:
            if review.needs_author(it):
                t = review.item_type(it) if hasattr(review, 'item_type') else it.get('type') or 'comment'
                open_items[t] = open_items.get(t, 0) + 1
    style = style_summary()
    res = results()
    epub_t, pdf_t = _mtime('build/book.epub'), _mtime('build/book-print-kdp.pdf')
    sent = sent_versions()
    stores = []
    for s in STORES:
        built = _mtime(s['file'])
        stores.append({**s, 'built': _iso(built), 'ready': bool(built and built >= head_time), 'sent': sent.get(s['id'])})
    return {
        'head': {'short': last[0], 'date': last[1] if len(last) > 1 else '', 'subject': last[2] if len(last) > 2 else ''},
        'unsaved': unsaved(),
        'review': open_items,
        'style': {'fix': style['fix'], 'look': style['look'], 'byFile': style['byFile']},
        'ebook': {'built': _iso(epub_t), 'stale': bool(not epub_t or _newest(EBOOK_INPUTS) > epub_t),
                  'kobo': _iso(_mtime('build/book.kepub.epub')), 'result': res.get('ebook')},
        'print': {'built': _iso(pdf_t), 'stale': bool(not pdf_t or _newest(PRINT_INPUTS) > pdf_t), 'result': res.get('print'),
                  'layout': layout()},
        'stores': stores,
        'backup': backup_state(),
    }


def mark_sent(store_id, note=''):
    store = next((s for s in STORES if s['id'] == store_id), None)
    if not store:
        raise ValueError('Unknown store.')
    if unsaved():
        raise ValueError('Save a version first, so the record points at exactly what you sent.')
    built = _mtime(store['file'])
    head_time = float(git('log', '-1', '--format=%ct', check=False).strip() or 0)
    if not built or built < head_time:
        raise ValueError(f'Build the {store["edition"]} again first: the file is older than the last saved version.')
    day = time.strftime('%Y-%m-%d')
    tag = f'sent/{store_id}/{day}'
    k = 2
    while git('tag', '-l', tag).strip():
        tag = f'sent/{store_id}/{day}-{k}'; k += 1
    msg = f'Sent to {store["name"]}' + (f': {note.strip()}' if note and note.strip() else '')
    git('tag', '-a', tag, '-m', msg, 'HEAD')
    return {'tag': tag}


def open_path(path, reveal=False):
    """Open a file or address with the computer's own app (or show it in the file browser)."""
    if sys.platform == 'darwin':
        subprocess.run(['open', '-R', path] if reveal else ['open', path], check=False)
    elif os.name == 'nt':
        subprocess.run(['explorer', '/select,', path] if reveal else ['explorer', path], check=False)
    else:
        subprocess.run(['xdg-open', os.path.dirname(path) if reveal else path], check=False)


def reveal(rel):
    allowed = {s['file'] for s in STORES}
    if rel not in allowed:
        raise ValueError('Unknown file.')
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        raise ValueError('Build it first.')
    open_path(p, reveal=True)
