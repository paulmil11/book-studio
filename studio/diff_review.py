#!/usr/bin/env python3
"""Turn the edits on a branch into Book Studio suggestions.

  python3 studio/diff_review.py BASE HEAD            # counts only
  python3 studio/diff_review.py BASE HEAD --write    # add them to review/*.json

BASE is the text the studio shows (normally main). HEAD is a branch with a
round of proposed edits, made one kind of change per commit. Every change
becomes a suggestion anchored in BASE's text, so the author can accept or reject
it in the studio. Its type (proofread or copy edit) and its note come from
the commit that made it, by the commit's subject (see KINDS).
"""
import argparse, collections, difflib, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review  # noqa: E402

ROOT = review.ROOT
TOK = re.compile(r'\s+|[^\s]+')
PICTURE = re.compile(r'^!\[((?:\\.|[^\]])*)\]\(([^)]*)\)$', re.M)

# Commit subject -> (type, note). The first pattern that matches wins.
KINDS = [
    (r'curly', 'proofread', 'Curly quotes.'),
    (r'typo|grammar|punctuation|spelling', 'proofread', 'Typo, grammar or punctuation.'),
    (r'consisten|house style', 'copyedit', 'House style, for consistency.'),
    (r'clarity', 'copyedit', 'A small rewording for clarity.'),
    (r'quote|name|source', 'copyedit', 'Quote, name or source detail.'),
    (r'fact check', 'copyedit', 'From your answers to the fact questions.'),
    (r'^proofread', 'proofread', 'Proofreading fix.'),
]
DEFAULT_KIND = ('copyedit', 'Copy edit.')


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def show(rev, name):
    r = subprocess.run(['git', 'show', f'{rev}:manuscript/{name}'], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ''


def kind_of(subject):
    for pat, t, note in KINDS:
        if re.search(pat, subject, re.I):
            return t, note
    return DEFAULT_KIND


def pair_leaves(a, b):
    """Pairs (i, j) of matching paragraphs in two versions of a chapter."""
    if len(a) == len(b):
        return list(zip(range(len(a)), range(len(b))))
    pairs = []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
            pairs += list(zip(range(i1, i2), range(j1, j2)))
    return pairs


def token_ops(a_md, b_md):
    A, B = TOK.findall(a_md), TOK.findall(b_md)
    ops = [o for o in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes() if o[0] != 'equal']
    return A, B, ops


def words(tokens):
    return collections.Counter(t for t in tokens if t.strip())


def hunks(a_md, b_md):
    """The changes between two versions of a paragraph, as token ranges
    (i1, i2, j1, j2) that each cover at least one visible word of a_md."""
    A, B, ops = token_ops(a_md, b_md)
    if not ops:
        return A, B, []
    start = [0]
    for t in A:
        start.append(start[-1] + len(t))
    pa, idx = review.plain_map(a_md)

    def visible(i1, i2):
        o0, o1 = start[i1], start[i2]
        return ''.join(pa[p] for p, k in enumerate(idx) if o0 <= k < o1).strip()

    out = []
    for _, i1, i2, j1, j2 in ops:
        # grow a pure insertion, or a change to markup only, to include a neighbouring word
        while not visible(i1, i2):
            if i1 > 0:
                i1 -= 1; j1 -= 1
            elif i2 < len(A):
                i2 += 1; j2 += 1
            else:
                break
        out.append([i1, i2, j1, j2])
    # merge changes that touch or are only a space apart
    merged = []
    for h in out:
        if merged and h[0] - merged[-1][1] <= 1:
            merged[-1][1] = max(merged[-1][1], h[1]); merged[-1][3] = max(merged[-1][3], h[3])
        else:
            merged.append(h)
    # drop spaces at the edges that both versions share
    for h in merged:
        while h[1] - h[0] > 1 and h[3] > h[2] and not A[h[0]].strip() and A[h[0]] == B[h[2]]:
            h[0] += 1; h[2] += 1
        while h[1] - h[0] > 1 and h[3] > h[2] and not A[h[1] - 1].strip() and A[h[1] - 1] == B[h[3] - 1]:
            h[1] -= 1; h[3] -= 1
    return A, B, merged


def pictures(text):
    return {m.group(2): m.group(1) for m in PICTURE.finditer(text)}


def commit_changes(base, head, files):
    """For each commit, the words it added and removed, per paragraph."""
    commits = [l.split(' ', 1) for l in git('log', '--reverse', '--format=%h %s', f'{base}..{head}').splitlines()]
    revs = [base] + [c[0] for c in commits]
    added, removed = [], []
    for k, (rev, subject) in enumerate(commits, start=1):
        add, rem = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
        for name in files:
            b_text, a_text = show(revs[k - 1], name), show(rev, name)
            pb, pa_ = pictures(b_text), pictures(a_text)
            for src in pb:
                if src in pa_ and pb[src] != pa_[src]:
                    add[(name, 'picture', src)][subject] += 1
            before, after = review.leaves(b_text), review.leaves(a_text)
            for i, j in pair_leaves(before, after):
                if before[i] == after[j]:
                    continue
                A, B, ops = token_ops(before[i], after[j])
                for _, i1, i2, j1, j2 in ops:
                    add[(name, j)] += words(B[j1:j2])
                    rem[(name, i)] += words(A[i1:i2])
        added.append(add); removed.append(rem)
    return commits, added, removed


def build(base, head):
    files = sorted(set(l.split('/')[-1] for l in git('ls-tree', '--name-only', f'{base}:manuscript').split()
                       if l.endswith('.md')))
    commits, added, removed = commit_changes(base, head, files)
    items = []
    for name in files:
        a_text, b_text = show(base, name), show(head, name)
        if a_text == b_text:
            continue
        # picture descriptions (alt text), which aren't part of the reading text
        pa_, pb_ = pictures(a_text), pictures(b_text)
        for src in pa_:
            if src in pb_ and pa_[src] != pb_[src]:
                kinds = [kind_of(subj) for k, (rev, subj) in enumerate(commits) if added[k].get((name, 'picture', src))]
                kinds = kinds or [DEFAULT_KIND]
                typ = 'copyedit' if any(t == 'copyedit' for t, _ in kinds) else 'proofread'
                note = 'Picture description (read aloud to blind readers). ' + ' '.join(dict.fromkeys(n for _, n in kinds))
                it = review.new_item('suggestion', {'image': src, 'quote': pa_[src]}, note, 'Claude', pb_[src], typ)
                it['source'] = head
                items.append((name, it))
        a_leaves, b_leaves = review.leaves(a_text), review.leaves(b_text)
        texts = [review.plain(l) for l in a_leaves]
        for li, lj in pair_leaves(a_leaves, b_leaves):
            if a_leaves[li] == b_leaves[lj]:
                continue
            A, B, hs = hunks(a_leaves[li], b_leaves[lj])
            pa, idx = review.plain_map(a_leaves[li])
            start = [0]
            for t in A:
                start.append(start[-1] + len(t))
            for i1, i2, j1, j2 in hs:
                o0, o1 = start[i1], start[i2]
                ps = [p for p, k in enumerate(idx) if o0 <= k < o1]
                p0, p1 = ps[0], ps[-1] + 1
                while p0 < p1 and pa[p0].isspace():
                    p0 += 1
                while p1 > p0 and pa[p1 - 1].isspace():
                    p1 -= 1
                quote = pa[p0:p1]
                old_w, new_w = words(A[i1:i2]), words(B[j1:j2])
                # which commits made this change
                kinds = []
                for k, (rev, subject) in enumerate(commits):
                    score = sum((new_w & added[k][(name, lj)]).values()) + sum((old_w & removed[k][(name, li)]).values())
                    if score:
                        kinds.append(kind_of(subject))
                kinds = kinds or [DEFAULT_KIND]
                typ = 'copyedit' if any(t == 'copyedit' for t, _ in kinds) else 'proofread'
                note = ' '.join(dict.fromkeys(n for _, n in kinds))
                anchor = {'quote': quote, 'prefix': pa[max(0, p0 - review.CONTEXT):p0],
                          'suffix': pa[p1:p1 + review.CONTEXT], 'hint': {'leaf': li, 'at': p0}}
                assert texts[li][p0:p1] == quote
                it = review.new_item('suggestion', anchor, note, 'Claude', ''.join(B[j1:j2]), typ)
                it['md_old'] = ''.join(A[i1:i2])
                it['source'] = head
                items.append((name, it))
    return items


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('base'); ap.add_argument('head')
    ap.add_argument('--write', action='store_true', help='add the suggestions to review/*.json')
    a = ap.parse_args()
    items = build(a.base, a.head)
    by = collections.Counter(it['type'] for _, it in items)
    notes = collections.Counter(it['text'] for _, it in items)
    print(f'{len(items)} suggestions: {by["proofread"]} proofread, {by["copyedit"]} copy edit')
    for n, c in notes.most_common():
        print(f'  {c:4}  {n}')
    if not a.write:
        return
    for name in sorted(set(n for n, _ in items)):
        data = review.load(name)
        if any(it.get('source') == a.head for it in data['items']):
            raise SystemExit(f'{name} already has suggestions from {a.head}. Remove them first.')
    for name, it in items:
        review.add(name, it)
    print(f'wrote {len(items)} suggestions to review/')


if __name__ == '__main__':
    main()
