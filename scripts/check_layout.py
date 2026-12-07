#!/usr/bin/env python3
"""Production check of the print interior: the layout problems a printer's
proofreader marks on page proofs.

  python3 scripts/check_layout.py [PDF] [--json]   check (default: the latest print build)
  python3 scripts/check_layout.py fix ID           set paragraphs a hair tighter or looser until it goes
  python3 scripts/check_layout.py ignore ID        mark a problem fine as it is
  python3 scripts/check_layout.py unignore ID
  python3 scripts/check_layout.py page N [ID]      draw page N to build/print-pages/layout-N.png,
                                                   with problem ID boxed

What it looks for (severity "fix" first):
  short-page       a section's last page holding only one to three lines
  widow            a paragraph's last line alone at the top of a page
  orphan           a paragraph's first line alone at the foot of a page
  split-turn       a word broken across a page turn (the foot of a right-hand page)
  stranded         a subhead or scene break with fewer than two lines after it on its page
  split-spread     a word broken between two facing pages
  runt             a paragraph's last line holding one short word
  ladder           three or more lines in a row ending in a hyphen
  loose            a justified line with word gaps far wider than the book's norm
  stacked          the same word starting or ending three or more lines in a row

Fixes never change words. `fix` adds an entry to `adjust` in print.yaml:
the paragraph, found by its opening words, set a hair tighter or looser
(styles/print.typ, adjusted()) so a line moves. It keeps the entry only if
the problem goes and nothing worse appears. `ignore` lists problems the author has
looked at and marked fine; they stay out of the report.

The report goes to build/layout.json for Book Studio:
  {"pdf", "built", "pages", "issues": [{"id", "kind", "label", "severity", "page",
   "file", "quote", "paragraph", "box", "fixed"}], "ignored": [ids], "counts": {kind: n}}
`box` is the line's rectangle on its page, in points from the top left.

Needs PyMuPDF; it restarts itself under a Python that has it if this one
doesn't.
"""
import collections, datetime, hashlib, json, os, re, statistics, subprocess, sys

try:
    import fitz  # PyMuPDF
except ImportError:
    for py in ('/opt/anaconda3/bin/python3', '/opt/homebrew/bin/python3', '/usr/local/bin/python3'):
        if (os.path.exists(py) and os.path.realpath(py) != os.path.realpath(sys.executable)
                and subprocess.run([py, '-c', 'import fitz'], capture_output=True).returncode == 0):
            os.execv(py, [py, os.path.abspath(__file__)] + sys.argv[1:])
    sys.exit('check_layout.py needs PyMuPDF (pip install pymupdf).')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'studio'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import design  # noqa: E402
import review  # noqa: E402
import structure  # noqa: E402

PRINT_YAML = os.path.join(ROOT, 'print.yaml')
TYP = os.path.join(ROOT, 'build', 'print', 'book.typ')
TYPST_PDF = os.path.join(ROOT, 'build', 'print', 'typst-kdp.pdf')
FINAL_PDF = os.path.join(ROOT, 'build', 'book-print-kdp.pdf')
REPORT = os.path.join(ROOT, 'build', 'layout.json')
PAGES = os.path.join(ROOT, 'build', 'print-pages')
ENV = dict(os.environ, PATH='/opt/homebrew/bin:/usr/local/bin:' + os.environ.get('PATH', '/usr/bin:/bin'))

BODY = 11.5      # body type size, pt
PITCH = 16.5     # baseline to baseline
INDENT = 1.5 * BODY

KINDS = {
    'short-page': ('fix', 'Only a line or two on the last page'),
    'widow': ('fix', "A paragraph's last line alone at the top of a page"),
    'orphan': ('fix', "A paragraph's first line alone at the foot of a page"),
    'split-turn': ('fix', 'A word split across a page turn'),
    'stranded': ('fix', 'A subhead or scene break left at the foot of a page'),
    'split-spread': ('look', 'A word split between facing pages'),
    'runt': ('look', "One short word alone on a paragraph's last line"),
    'ladder': ('look', 'Three or more lines in a row end in a hyphen'),
    'loose': ('look', 'Wide gaps between words'),
    'stacked': ('look', 'The same word starts or ends three lines in a row'),
}
HYPHEN = ('­', '-')


# ------------------------------------------------------------ print.yaml

MARKER = '  # Production check (scripts/check_layout.py).'


def read_lists():
    """(adjust entries [{paragraph, set}], ignored ids [str]) from print.yaml."""
    text = open(PRINT_YAML, encoding='utf-8').read()
    adjust = [{'paragraph': re.sub(r'\\(.)', r'\1', p), 'set': s}
              for p, s in re.findall(r'^\s+- \{paragraph: "((?:[^"\\]|\\.)*)", set: (\w+)\}', text, re.M)]
    m = re.search(r'^  ignore:[ \t]*\n((?:    - .*\n?)*)', text, re.M)
    ignored = re.findall(r'^    - ([0-9a-f]+)', m.group(1), re.M) if m else []
    notes = dict(re.findall(r'^    - ([0-9a-f]+)[ \t]*#[ \t]*(.*)$', m.group(1), re.M)) if m else {}
    return adjust, ignored, notes


def write_lists(adjust, ignored, notes=None):
    notes = notes or {}
    text = open(PRINT_YAML, encoding='utf-8').read()
    i = text.find(MARKER)
    if i >= 0:
        text = text[:i]
    text = text.rstrip('\n') + '\n\n'
    out = [MARKER,
           '  # `adjust` sets a paragraph, found by its opening words, a hair tighter',
           '  # or looser (tighten, tighter, loosen, looser) so a line moves.',
           '  # `ignore` lists problems marked fine as they are. `check_layout.py fix`',
           '  # and `ignore` write both; this part of the file is theirs.']
    if adjust:
        out.append('  adjust:')
        for a in adjust:
            p = a['paragraph'].replace('\\', '\\\\').replace('"', '\\"')
            out.append(f'    - {{paragraph: "{p}", set: {a["set"]}}}')
    else:
        out.append('  adjust: []')
    if ignored:
        out.append('  ignore:')
        for i_ in ignored:
            note = notes.get(i_, '').replace('\n', ' ')
            out.append(f'    - {i_}' + (f'   # {note}' if note else ''))
    else:
        out.append('  ignore: []')
    with open(PRINT_YAML, 'w', encoding='utf-8') as f:
        f.write(text + '\n'.join(out) + '\n')


# --------------------------------------------------------------- sections

def print_files():
    out = []
    for name in structure.order():
        _, _, _, attrs = structure.heading(structure.read(name))
        if structure.get_kv(attrs, 'editions') in (None, '', 'print'):
            out.append(name)
    return out


def section_starts():
    """[(first page, manuscript file)] in reading order, from the Typst build."""
    args = ['--root', ROOT, '--font-path', os.path.join(ROOT, 'fonts'), '--input', 'target=kdp']
    r = subprocess.run(['typst', 'eval', 'query(<gw-page>).map(it => it.value)', '--in', TYP] + args,
                       capture_output=True, text=True, cwd=ROOT, env=ENV)
    if r.returncode != 0:
        r = subprocess.run(['typst', 'query', TYP, '<gw-page>', '--field', 'value'] + args,
                           capture_output=True, text=True, cwd=ROOT, env=ENV)
    marks = json.loads(r.stdout)
    files = print_files()
    if len(marks) != len(files):
        raise SystemExit(f'check_layout.py: {len(marks)} sections in the print build but {len(files)} files')
    return [(m['page'], f) for m, f in zip(marks, files)]


# ---------------------------------------------------------- the page lines

def norm(s):
    s = s.replace('­', '').replace('ﬁ', 'fi').replace('ﬂ', 'fl').replace('ﬀ', 'ff')
    return re.sub(r'\s+', ' ', s).strip().casefold()


class Row:
    def __init__(self, page, spans):
        spans.sort(key=lambda s: s['bbox'][0])
        self.page = page
        self.y = spans[0]['origin'][1]
        self.x0 = min(s['bbox'][0] for s in spans)
        self.x1 = max(s['bbox'][2] for s in spans)
        self.top = min(s['bbox'][1] for s in spans)
        self.bottom = max(s['bbox'][3] for s in spans)
        text = ''
        for a, b in zip([None] + spans[:-1], spans):
            if a and not text.endswith(' ') and not b['text'].startswith(' ') and b['bbox'][0] - a['bbox'][2] > 1.0:
                text += ' '
            text += b['text']
        self.text = text.strip()
        self.body = any(abs(s['size'] - BODY) < 0.15 for s in spans)
        self.size = max(s['size'] for s in spans)
        self.fonts = {s['font'].split('+')[-1] for s in spans}
        self.words = []

    @property
    def box(self):
        return [round(self.x0, 1), round(self.top, 1), round(self.x1, 1), round(self.bottom, 1)]


def page_rows(page, pno):
    """Rows of text on a page by baseline, plus where scene-break ornaments sit."""
    rows = collections.defaultdict(list)
    breaks = []
    d = page.get_text('dict')
    for b in d['blocks']:
        if b['type'] == 1:
            w = b['bbox'][2] - b['bbox'][0]
            if 95 < w < 110 and b['bbox'][3] - b['bbox'][1] < 30:   # the ornament, 1.43 in wide
                breaks.append(b['bbox'][1])
            continue
        for l in b['lines']:
            for s in l['spans']:
                if s['text'].strip():
                    rows[round(s['origin'][1] * 2) / 2].append(s)
    out = [Row(pno, rows[y]) for y in sorted(rows)]
    words = collections.defaultdict(list)
    for w in page.get_text('words'):
        words[round(w[3])].append(w)
    for r in out:
        r.words = sorted([w for k in (round(r.bottom) - 1, round(r.bottom), round(r.bottom) + 1) for w in words.get(k, [])
                          if r.x0 - 1 <= w[0] and w[2] <= r.x1 + 1 and abs(w[3] - r.bottom) < 1.5], key=lambda w: w[0])
    return out, breaks


def edges(pages):
    """The text block's left and right edges on right- and left-hand pages."""
    out = {}
    for parity in (1, 0):
        x0 = collections.Counter(round(r.x0) for p, rows in pages.items() if p % 2 == parity for r in rows if r.body)
        x1 = collections.Counter(round(r.x1) for p, rows in pages.items() if p % 2 == parity for r in rows if r.body)
        out[parity] = (x0.most_common(1)[0][0], x1.most_common(1)[0][0])
    return out


# ------------------------------------------------------------------ check

def pick_pdf(arg=None):
    if arg:
        return arg
    if os.path.exists(TYPST_PDF) and (not os.path.exists(FINAL_PDF) or os.path.getmtime(TYPST_PDF) >= os.path.getmtime(FINAL_PDF)):
        return TYPST_PDF
    return FINAL_PDF


def paragraphs_of(name, cache={}):
    if name not in cache:
        md = structure.read(name)
        md = re.sub(r'^\[\^[^\]]+\]:.*$', '', md, flags=re.M)
        paras = []
        for leaf in review.leaves(md):
            t = re.sub(r'\s+', ' ', review.plain(leaf)).strip()
            if t:
                paras.append(t)
        cache[name] = paras
    return cache[name]


def find_paragraph(name, line):
    """The paragraph of `name` that holds this printed line, as plain text."""
    if not name:
        return ''
    paras = paragraphs_of(name)
    key = norm(line).rstrip('-')
    for k in (key, key[:40], key[-40:], key[:20]):
        if len(k) < 6:
            continue
        for p in paras:
            if k in norm(p):
                return p
    return ''


def opening(p, n=8):
    words = p.split()
    return ' '.join(words[:n]) + ('…' if len(words) > n else '')


def check(pdf=None):
    pdf = pick_pdf(pdf)
    doc = fitz.open(pdf)
    starts = section_starts()
    start_pages = {p for p, _ in starts}

    def file_of(page):
        name = None
        for p, f in starts:
            if p <= page:
                name = f
        return name

    pages, breaks = {}, {}
    for i, page in enumerate(doc):
        pages[i + 1], breaks[i + 1] = page_rows(page, i + 1)
    edge = edges(pages)
    display = design.settings()['title-font'].replace(' ', '')
    adjust, ignored, _ = read_lists()
    adjusted = [a['paragraph'].rstrip('…') for a in adjust]

    issues = []

    def add(kind, row, quote=None, para=None):
        name = file_of(row.page)
        para = para if para is not None else find_paragraph(name, row.text)
        quote = (quote or row.text).replace('­', '-')
        op = opening(para) if para else ''
        h = hashlib.sha1(f'{kind}|{norm(op)}|{norm(quote)}'.encode()).hexdigest()[:10]
        sev, label = KINDS[kind]
        issues.append({'id': h, 'kind': kind, 'label': label, 'severity': sev, 'page': row.page, 'file': name,
                       'quote': quote, 'paragraph': op, 'box': row.box,
                       'fixed': bool(para) and any(para.startswith(a) for a in adjusted)})

    def body_rows(p):
        return [r for r in pages.get(p, []) if r.body]

    # per-row facts
    for p, rows in pages.items():
        left, right = edge[p % 2]
        for r in rows:
            r.full = r.x1 >= right - 2.5
            r.indent = 14 <= r.x0 - left <= 21
            r.inset = r.x0 - left >= 12 and r.x1 <= right - 12
            r.bullet = r.text.startswith('•')

    def gap_before(rows, i):
        return i == 0 or rows[i].y - rows[i - 1].y > PITCH * 1.3

    all_body = [(p, r) for p in sorted(pages) for r in body_rows(p)]

    # word gaps in justified lines, against the book's norm
    gaps = []
    for p, r in all_body:
        if r.full and not r.inset and len(r.words) >= 4:
            g = [b[0] - a[2] for a, b in zip(r.words, r.words[1:])]
            r.gap = sum(g) / len(g)
            gaps.append(r.gap)
    med = statistics.median(gaps) if gaps else 0
    mad = statistics.median([abs(g - med) for g in gaps]) if gaps else 0
    loose_at = med + max(6 * mad, 1.8)

    section_last = {}
    for k, (p, f) in enumerate(starts):
        end = (starts[k + 1][0] - 1) if k + 1 < len(starts) else len(doc)
        while end > p and not body_rows(end):
            end -= 1
        section_last[f] = (p, end)

    for p in sorted(pages):
        rows = body_rows(p)
        if not rows:
            continue
        name = file_of(p)
        first, last = rows[0], rows[-1]
        prev_rows, next_rows = body_rows(p - 1), body_rows(p + 1)
        same_next = (p + 1) not in start_pages and next_rows
        same_prev = p not in start_pages and prev_rows

        is_last = bool(name) and section_last.get(name, (0, 0))[1] == p and section_last[name][0] != p
        # widow: the page opens on a paragraph's last line (a short last
        # page is reported as that instead)
        if (same_prev and not (is_last and len(rows) <= 3) and not first.full and not first.indent and not first.inset and prev_rows[-1].full
                and not prev_rows[-1].inset and (len(rows) == 1 or rows[1].indent or gap_before(rows, 1))):
            add('widow', first)
        # orphan: the page ends on a paragraph's first line
        if (same_next and (last.indent or gap_before(rows, len(rows) - 1)) and last.full and not last.bullet
                and not last.inset and not next_rows[0].indent and not next_rows[0].inset):
            add('orphan', last)
        # a word split at the foot of the page
        if same_next and last.full and last.text.endswith(HYPHEN):
            add('split-turn' if p % 2 else 'split-spread', last)
        # the section's last page holds only a line or two
        if name and section_last.get(name, (0, 0))[1] == p and section_last[name][0] != p:
            content = [r for r in pages[p] if r.body or 11 < r.size < 13]
            if 1 <= len(content) <= 3:
                add('short-page', last, quote=last.text)

        for i, r in enumerate(rows):
            # runt: a paragraph's last line is one short word
            cont = (i > 0 and rows[i - 1].full and not gap_before(rows, i)) or (i == 0 and same_prev and prev_rows[-1].full)
            if not r.full and cont and not r.indent and not r.inset and r.x0 <= edge[p % 2][0] + 1:
                words = r.text.split()
                if len(words) == 1 and len(r.text) <= 12 or len(r.text) <= 6:
                    add('runt', r)
            # loose line
            if getattr(r, 'gap', 0) > loose_at:
                add('loose', r)
        # ladders and stacks within the page
        run = 0
        for i, r in enumerate(rows):
            run = run + 1 if r.text.endswith(HYPHEN) and (run == 0 or not gap_before(rows, i)) else 0
            if run == 3:
                add('ladder', r)
        for pos in (0, -1):
            run, prev = 0, None
            for i, r in enumerate(rows):
                w = re.sub(r'[^\w’\']', '', (r.text.split() or [''])[pos]).casefold()
                run = run + 1 if w and w == prev and not gap_before(rows, i) else 1
                prev = w
                if run == 3 and len(w) > 1:
                    add('stacked', r)
        # stranded subheads and scene breaks
        marks = [(r.y, r) for r in pages[p] if not r.body and 11.9 <= r.size <= 12.6
                 and all(f.startswith(display) for f in r.fonts)]
        marks += [(y, None) for y in breaks[p]]
        marks += [(r.y, r) for r in pages[p] if re.fullmatch(r'\*(\s+\*){2}', r.text)]
        for y, r in marks:
            after = [x for x in rows if x.y > y + 2]
            if len(after) < 2 and (p + 1) not in start_pages and p != len(doc):
                row = r or (after[0] if after else last)
                add('stranded', row, quote=(r.text if r else '(scene break)'))

    report_issues = [i for i in issues if i['id'] not in ignored]
    seen, unique = set(), []
    for i in report_issues:
        if i['id'] not in seen:
            seen.add(i['id'])
            unique.append(i)
    order = list(KINDS)
    unique.sort(key=lambda i: (KINDS[i['kind']][0] != 'fix', i['page'], order.index(i['kind'])))
    report = {
        'pdf': os.path.relpath(pdf, ROOT),
        'built': datetime.datetime.fromtimestamp(os.path.getmtime(pdf)).astimezone().isoformat(timespec='seconds'),
        'pages': len(doc),
        'issues': unique,
        'ignored': ignored,
        'counts': dict(collections.Counter(i['kind'] for i in unique)),
        'looseGap': round(loose_at, 2),
    }
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    return report


def summary(report):
    out = [f'{report["pdf"]}: {report["pages"]} pages']
    fix = [i for i in report['issues'] if i['severity'] == 'fix']
    look = [i for i in report['issues'] if i['severity'] == 'look']
    out.append(f'{len(fix)} to fix, {len(look)} to look at, {len(report["ignored"])} marked fine')
    for i in report['issues']:
        out.append(f'  {i["severity"]:4}  p.{i["page"]:<4} {i["kind"]:12} {i["id"]}  {i["quote"][:60]}'
                   f'{"   (" + i["file"] + ")" if i["file"] else ""}')
    return '\n'.join(out)


# -------------------------------------------------------------------- fix

def build():
    r = subprocess.run(['make', 'build/print/typst-kdp.pdf'], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit('The print build failed:\n' + (r.stderr or r.stdout)[-2000:])


def counts(report):
    c = collections.Counter(i['severity'] for i in report['issues'])
    return c['fix'], c['look']


def fix(issue_id, progress=None):
    """Try spacing changes on the paragraphs around a problem, one at a time
    and then together, keeping the first that clears it and makes the book
    better overall. Each try rebuilds the print layout (a few seconds)."""
    before = check()
    issue = next((i for i in before['issues'] if i['id'] == issue_id), None)
    if not issue:
        return {'ok': False, 'message': 'That problem is not in the latest check. Run the check again.'}
    para = find_paragraph(issue['file'], issue['quote']) if issue['file'] else ''
    if not para:
        return {'ok': False, 'message': "Couldn't find the paragraph for that line. Fix it by editing the text."}
    paras = paragraphs_of(issue['file'])
    k = paras.index(para)
    pull = issue['kind'] in ('short-page', 'widow', 'stranded')   # pull lines back first
    if issue['kind'] in ('runt', 'loose', 'ladder', 'stacked'):
        near = [para]
    else:
        near = [p for p in paras[max(0, k - 6):k + 1][::-1] if not re.match(r'[*—]\s', p)][:5]
    keys = [opening(p, 10).rstrip('…') for p in near]
    directions = [('tighten', 'tighter'), ('loosen', 'looser')]
    if not pull:
        directions.reverse()
    trials = []
    for small, big in directions:
        trials += [{keys[0]: small}, {keys[0]: big}]
        trials += [{key: big} for key in keys[1:]]
        trials += [{key: big for key in keys[:n]} for n in range(2, len(keys) + 1)]
    fix0, look0 = counts(before)
    adjust, ignored, notes = read_lists()
    original = open(PRINT_YAML, encoding='utf-8').read()
    for n, trial in enumerate(trials, 1):
        if progress:
            progress(n, len(trials))
        mine = [a for a in adjust if a['paragraph'].rstrip('…') not in trial]
        write_lists(mine + [{'paragraph': key, 'set': how} for key, how in trial.items()], ignored, notes)
        build()
        after = check()
        fix1, look1 = counts(after)
        gone = issue_id not in {i['id'] for i in after['issues']}
        better = fix1 < fix0 if issue['severity'] == 'fix' else (fix1 <= fix0 and look1 < look0)
        if gone and better:
            how = ', '.join(f'“{opening(key, 5)}” {v}' for key, v in trial.items())
            return {'ok': True, 'tries': n, 'adjusted': [{'paragraph': key, 'set': v} for key, v in trial.items()],
                    'message': f'Fixed by setting {len(trial)} paragraph{"s" if len(trial) > 1 else ""} a hair '
                               f'{"tighter" if trial[next(iter(trial))].startswith("tight") else "looser"} ({how}). '
                               f'Problems to fix: {fix0} → {fix1}; to look at: {look0} → {look1}.'}
    with open(PRINT_YAML, 'w', encoding='utf-8') as f:
        f.write(original)
    build()
    check()
    return {'ok': False, 'tries': len(trials),
            'message': f"No small spacing change fixed it ({len(trials)} tries). Edit the text nearby, or mark it fine."}


def set_ignored(issue_id, on):
    adjust, ignored, notes = read_lists()
    if on and issue_id not in ignored:
        last = json.load(open(REPORT, encoding='utf-8')) if os.path.exists(REPORT) else {'issues': []}
        i = next((x for x in last['issues'] if x['id'] == issue_id), None)
        if i:
            notes[issue_id] = f'{i["kind"]}, page {i["page"]}: {i["quote"][:40]}'
        ignored.append(issue_id)
    elif not on and issue_id in ignored:
        ignored.remove(issue_id)
    write_lists(adjust, ignored, notes)
    return check()


def draw_page(n, issue_id=None):
    pdf = pick_pdf()
    doc = fitz.open(pdf)
    page = doc[n - 1]
    name = f'layout-{n}.png'
    if issue_id:
        last = json.load(open(REPORT, encoding='utf-8')) if os.path.exists(REPORT) else {'issues': []}
        i = next((x for x in last['issues'] if x['id'] == issue_id and x['page'] == n), None)
        if i:
            x0, y0, x1, y1 = i['box']
            page.draw_rect(fitz.Rect(x0 - 3, y0 - 2, x1 + 3, y1 + 2), color=(0.85, 0.2, 0.15), width=1.2)
            name = f'layout-{n}-{issue_id}.png'
    os.makedirs(PAGES, exist_ok=True)
    out = os.path.join(PAGES, name)
    page.get_pixmap(dpi=110).save(out)
    return out


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    as_json = '--json' in sys.argv
    if args and args[0] == 'fix':
        result = fix(args[1], None if as_json else lambda n, total: print(f'try {n} of {total}…', file=sys.stderr))
        print(json.dumps(result, ensure_ascii=False, indent=1) if as_json else result['message'])
    elif args and args[0] in ('ignore', 'unignore'):
        report = set_ignored(args[1], args[0] == 'ignore')
        print(json.dumps(report, ensure_ascii=False, indent=1) if as_json else summary(report))
    elif args and args[0] == 'page':
        print(draw_page(int(args[1]), args[2] if len(args) > 2 else None))
    else:
        report = check(args[0] if args else None)
        print(json.dumps(report, ensure_ascii=False, indent=1) if as_json else summary(report))
