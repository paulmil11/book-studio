// Publish: the four steps from finished words to files at the stores.
//
// 1. Finish the words: saved versions, open review items, house style.
// 2. Ebook: build, validate, and compare with a reference edition if there is one.
// 3. Paperback: build, the printers' checks, and the production check.
// 4. Send: each store's file, and a record of what each store has.
// Every step reads its state from /api/publish, so it can be left and resumed.

export function setupPublish(ctx) {
  const { $, api, flush, toast, openPile, openPreview, showCommit, goTo } = ctx;
  let st = null;
  const busy = new Set();
  const expanded = new Set(['fix']);

  const plural = (n, w, ws) => `${n} ${n === 1 ? w : (ws || w + 's')}`;
  const when = iso => {
    if (!iso) return '';
    const d = new Date(iso);
    const today = new Date().toDateString() === d.toDateString();
    return today ? 'today at ' + d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
      : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  };
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const btn = (text, fn, cls = '') => {
    const b = el('button', cls, text); b.type = 'button';
    b.addEventListener('click', fn);
    return b;
  };

  async function show() {
    await flush();
    $('publish').hidden = false;
    await refresh();
  }
  function close() { $('publish').hidden = true; }

  async function refresh() {
    st = await api('/api/publish');
    draw();
  }

  async function act(key, fn) {
    busy.add(key); draw();
    try { await fn(); } catch (e) { toast(e.message); }
    busy.delete(key);
    await refresh();
  }

  function step(n, title, state, summary) {
    const s = el('section', 'pub-step');
    s.dataset.state = state;
    const num = el('div', 'pub-num', state === 'done' ? '✓' : String(n));
    const main = el('div', 'pub-main');
    const h = el('h3', null, title);
    const p = el('p', 'pub-sum', summary);
    const body = el('div', 'pub-body');
    main.append(h, p, body);
    s.append(num, main);
    $('pub-steps').append(s);
    return body;
  }

  function line(body, text, ...actions) {
    const r = el('div', 'pub-line');
    const t = el('div', 'pub-text');
    if (typeof text === 'string') t.textContent = text; else t.append(text);
    const a = el('div', 'pub-actions');
    a.append(...actions.filter(Boolean));
    r.append(t, a);
    body.append(r);
    return r;
  }

  function draw() {
    if (!st) return;
    $('pub-version').textContent = `Last saved version: ${st.head.subject} (${st.head.date})`;
    $('pub-steps').innerHTML = '';
    drawWords();
    drawEbook();
    drawPrint();
    drawSend();
  }

  // ---- 1. words ----
  function drawWords() {
    const r = st.review, open = r.proofread + r.copyedit + r.comment;
    const unsaved = st.unsaved.length;
    const done = !unsaved && st.style.fix === 0;
    const sum = [unsaved ? `${plural(unsaved, 'file')} not saved as a version` : 'Everything saved',
      open ? `${open} review items open` : 'no review items open',
      st.style.fix + st.style.look ? `${st.style.fix + st.style.look} house style notes` : 'house style clean'].join(' · ');
    const body = step(1, 'Finish the words', done ? 'done' : 'todo', sum);
    if (unsaved) line(body, `${plural(unsaved, 'file has', 'files have')} changes that aren’t saved as a version yet. Save one so you know exactly what you sent.`,
      btn('Save a version', () => showCommit(), 'primary'));
    else line(body, 'Every change is saved as a version.');
    const parts = [r.proofread && plural(r.proofread, 'proofread'), r.copyedit && plural(r.copyedit, 'copy edit'), r.comment && plural(r.comment, 'comment')].filter(Boolean);
    line(body, open ? `Waiting for you: ${parts.join(', ')}. These don’t stop you publishing.` : 'No review items are waiting for you.',
      open ? btn('Go through them', () => { close(); openPile(); }) : null);
    const s = st.style;
    if (s.fix) line(body, `${plural(s.fix, 'house style fix', 'house style fixes')} with one right answer (curly quotes, dashes, double spaces).`,
      busy.has('style-fix') ? el('span', 'muted', 'Fixing…') : btn(`Fix ${s.fix === 1 ? 'it' : 'all ' + s.fix}`, () => act('style-fix', async () => {
        const res = await api('/api/style', { method: 'POST', body: JSON.stringify({ op: 'fix', severity: 'fix' }) });
        toast(`Fixed ${res.fixed}` + (res.skipped ? `; ${res.skipped} need a hand edit` : ''));
        await ctx.afterServerEdit();
      }), 'primary'));
    if (s.look) {
      const r2 = line(body, `${plural(s.look, 'house style note')} to look at, like numbers under one hundred and em dashes. Each one is underlined in the chapter.`,
        btn(expanded.has('style') ? 'Hide' : 'Show them', () => { expanded.has('style') ? expanded.delete('style') : expanded.add('style'); draw(); }));
      if (expanded.has('style')) styleList(r2);
    }
  }

  async function styleList(after) {
    const box = el('div', 'pub-list'); after.after(box);
    box.textContent = 'Loading…';
    const all = await api('/api/style');
    box.textContent = '';
    for (const f of all.flags.filter(x => x.severity === 'look')) {
      const row = el('div', 'pub-item');
      const where = el('div', 'pub-where', ctx.titleOf(f.file));
      const q = el('div', 'pub-quote');
      q.append(document.createTextNode('…' + f.prefix.slice(-40)), el('del', null, f.quote), el('ins', null, f.replacement), document.createTextNode(f.suffix.slice(0, 40) + '…'));
      const label = el('div', 'pub-label muted', f.label);
      const a = el('div', 'pub-actions');
      a.append(
        btn('Go to it', () => { close(); goTo(f.file, f.quote, f.prefix.slice(-24), f.suffix.slice(0, 24), f.hint); }),
        btn('Fine as is', () => act('style', () => api('/api/style', { method: 'POST', body: JSON.stringify({ op: 'ignore', id: f.id }) }))),
        btn('Fix', () => act('style', async () => {
          await api('/api/style', { method: 'POST', body: JSON.stringify({ op: 'fix', name: f.file, ids: [f.id] }) });
          await ctx.afterServerEdit();
        })));
      row.append(where, q, label, a);
      box.append(row);
    }
  }

  // ---- 2. ebook ----
  function drawEbook() {
    const e = st.ebook, r = e.result || {};
    const ec = r.epubcheck || {};
    const clean = r.ok && ec.errors === 0 && ec.fatal === 0;
    const done = e.built && !e.stale && clean;
    const sum = !e.built ? 'Not built yet' : e.stale ? `Built ${when(e.built)}, before your latest changes` : `Built ${when(e.built)}`;
    const body = step(2, 'Build the ebook', busy.has('ebook') ? 'busy' : done ? 'done' : 'todo', sum);
    if (busy.has('ebook')) { line(body, 'Building the EPUB and the Kobo file, then checking them. This takes about ten seconds.'); return; }
    line(body, 'One EPUB for Kindle, Apple Books, Google Play and Barnes & Noble, plus a Kobo file.',
      btn(e.built ? 'Build again' : 'Build ebook', () => act('ebook', () => api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'build-ebook' }) })),
        e.stale || !e.built ? 'primary' : ''),
      e.built ? btn('Preview', () => { close(); openPreview(); }) : null);
    if (r.ok === false) { const pre = el('pre', 'result', r.log); body.append(pre); return; }
    if (r.ok) {
      line(body, ec.errors === 0 && ec.fatal === 0 ? 'The store validator (epubcheck) finds no errors.' :
        `The store validator (epubcheck) finds ${plural(ec.errors + ec.fatal, 'error')}.`);
      if (ec.problems?.length) body.append(el('pre', 'result', ec.problems.join('\n')));
      if (r.compare) line(body, 'Compared with the reference edition: ' + r.compare.replace(/^reference:\s*/, ''));
    }
  }

  // ---- 3. paperback ----
  function drawPrint() {
    const p = st.print, r = p.result || {};
    const checks = r.checks || [];
    const printersOk = checks.length > 0 && checks.every(c => c.result === 'meets every check');
    const lay = p.layout;
    const open = lay ? lay.issues.filter(i => !(lay.ignored || []).includes(i.id)) : [];
    const toFix = open.filter(i => i.severity === 'fix');
    const toLook = open.filter(i => i.severity !== 'fix');
    const done = p.built && !p.stale && printersOk && lay && !lay.stale && !toFix.length;
    const sum = !p.built ? 'Not built yet' : p.stale ? `Built ${when(p.built)}, before your latest changes` :
      `Built ${when(p.built)}` + (lay ? ` · ${toFix.length ? plural(toFix.length, 'layout problem') + ' to fix' : 'no layout problems to fix'}` : '');
    const body = step(3, 'Build the paperback', busy.has('print') ? 'busy' : done ? 'done' : 'todo', sum);
    if (busy.has('print')) { line(body, 'Laying out the pages, then running the printers’ checks and the production check. This takes a minute or two.'); return; }
    line(body, 'One print interior for Amazon KDP and IngramSpark.',
      btn(p.built ? 'Build again' : 'Build paperback', () => act('print', () => api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'build-print' }) })),
        p.stale || !p.built ? 'primary' : ''),
      p.built ? btn('Preview', () => { close(); openPreview('print'); }) : null);
    if (r.ok === false) { body.append(el('pre', 'result', r.log)); return; }
    for (const c of checks) {
      line(body, `${c.printer || c.file}: ${c.result}${c.pages ? ` · ${c.pages} pages` : ''}`);
      if (c.problems?.length) body.append(el('pre', 'result', c.problems.join('\n')));
    }
    if (!lay) {
      if (p.built) line(body, 'The production check runs with the next build.');
      return;
    }
    if (lay.stale) line(body, 'The production check below is from an earlier build. Build again to re-check.');
    const head = el('h4', 'pub-sub', toFix.length ? `Layout problems to fix (${toFix.length})` : 'No layout problems to fix');
    body.append(head);
    if (toFix.length) {
      const note = el('p', 'muted pub-note', 'Fix it sets that paragraph a hair tighter or looser so the line moves, without changing a word, then rebuilds and checks again.');
      body.append(note);
      const box = el('div', 'pub-list'); body.append(box);
      toFix.forEach(i => box.append(issueRow(i)));
    }
    if (toLook.length) {
      const groups = new Map();
      toLook.forEach(i => groups.set(i.label, [...(groups.get(i.label) || []), i]));
      body.append(el('h4', 'pub-sub', `Worth a look (${toLook.length})`));
      for (const [label, items] of groups) {
        const key = 'look:' + label;
        const r2 = line(body, `${label}: ${items.length}`, btn(expanded.has(key) ? 'Hide' : 'Show', () => { expanded.has(key) ? expanded.delete(key) : expanded.add(key); draw(); }));
        if (expanded.has(key)) {
          const box = el('div', 'pub-list'); r2.after(box);
          items.forEach(i => box.append(issueRow(i)));
        }
      }
    }
    const ign = (lay.ignored || []).length;
    if (ign) line(body, `${plural(ign, 'spot')} you marked fine.`);
  }

  function issueRow(i) {
    const row = el('div', 'pub-item');
    const where = el('div', 'pub-where', `Page ${i.page} · ${ctx.titleOf(i.file)}`);
    const q = el('div', 'pub-quote', i.quote);
    const label = el('div', 'pub-label muted', i.label + (i.fixed ? ' · adjusted, rebuild to see' : ''));
    const pages = el('div', 'pub-pages'); pages.hidden = true;
    const a = el('div', 'pub-actions');
    const key = 'fix:' + i.id;
    if (busy.has(key)) a.append(el('span', 'muted', 'Fixing and rebuilding… about a minute'));
    else {
      a.append(
        btn('See the page', async () => {
          pages.hidden = !pages.hidden;
          if (!pages.hidden && !pages.childNodes.length) {
            // the spread as the reader sees it, with the problem boxed in red
            const left = i.page % 2 ? i.page - 1 : i.page, right = left + 1;
            for (const n of [left, right]) {
              if (n < 1 || n > (st.print.layout?.pages || 9999)) continue;
              const r = await api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'layout-page', page: n, id: n === i.page ? i.id : null }) }).catch(() => null);
              if (!r) continue;
              const img = document.createElement('img');
              img.src = r.src; img.alt = `Page ${n}`;
              pages.append(img);
            }
          }
        }),
        i.file ? btn('Go to the text', () => { close(); goTo(i.file, (i.paragraph || i.quote || '').replace(/…$/, '').slice(0, 60)); }) : null,
        btn('Fine as is', () => act(key, () => api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'layout', action: 'ignore', id: i.id }) }))),
        btn('Fix it', () => act(key, async () => {
          const r = await api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'layout', action: 'fix', id: i.id }) });
          toast(r.message || (r.ok ? 'Fixed' : 'That one needs a word changed'));
        }), 'primary'));
    }
    row.append(where, q, label, a, pages);
    return row;
  }

  // ---- 4. send ----
  function drawSend() {
    const stores = st.stores;
    const anySent = stores.some(s => s.sent);
    const b = st.backup;
    const sum = anySent ? 'What each store has, and what changed since' : 'Record what you send, so you always know what readers have';
    const body = step(4, 'Send to the stores', 'todo', sum);
    const table = el('div', 'pub-stores');
    for (const s of stores) {
      const row = el('div', 'pub-store');
      const name = el('div', 'pub-sname');
      name.append(el('strong', null, s.name), el('span', 'muted', ` · ${s.where}`));
      const file = el('div', 'muted pub-file', s.file.replace('build/', ''));
      const sent = el('div', 'pub-sent', !s.sent ? 'No record yet' :
        `Sent ${new Date(s.sent.date + 'T12:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}` +
        (s.sent.since ? ` · ${plural(s.sent.since, 'saved version')} since` : ' · up to date'));
      const a = el('div', 'pub-actions');
      const key = 'sent:' + s.id;
      a.append(
        btn('Show file', () => api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'reveal', file: s.file }) }).catch(e => toast(e.message))),
        busy.has(key) ? el('span', 'muted', 'Recording…') : btn('Mark as sent', () => act(key, async () => {
          await api('/api/publish', { method: 'POST', body: JSON.stringify({ op: 'sent', store: s.id }) });
          toast(`Recorded: sent to ${s.name}`);
        })));
      const mark = a.lastChild;
      if (mark.tagName === 'BUTTON' && (st.unsaved.length || !s.ready)) {
        mark.disabled = true;
        mark.title = st.unsaved.length ? 'Save a version first, so the record points at exactly what you sent'
          : `Build the ${s.edition === 'print' ? 'paperback' : 'ebook'} from your latest saved version first`;
      }
      row.append(name, file, sent, a);
      table.append(row);
    }
    body.append(table);
    line(body, b.ahead == null ? 'GitHub backup: not set up.' : b.ahead ? `GitHub backup: ${plural(b.ahead, 'saved version')} not backed up yet.` : 'GitHub backup: up to date.',
      b.ahead ? (busy.has('backup') ? el('span', 'muted', 'Backing up…') : btn('Back up now', () => act('backup', () => api('/api/timeline', { method: 'POST', body: JSON.stringify({ op: 'backup' }) })))) : null);
  }

  $('pub-close').addEventListener('click', close);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('publish').hidden) close(); });
  return { show, refresh };
}
