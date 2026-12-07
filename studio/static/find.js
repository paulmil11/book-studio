// Find and replace, in this chapter or the whole book (⌘F).
//
// Searches the text as a reader sees it, so italics and note numbers don't
// get in the way. Every match is listed before anything changes; untick the
// ones to leave alone.

export function setupFind(ctx) {
  const { $, state, api, page, openDrawer, flush, reloadFile, openFile, loadBook, toast, highlight, readerText, locate } = ctx;
  const f = { q: '', replacement: '', scope: 'chapter', case: false, words: false, hits: [], total: 0, skip: new Set() };
  let timer = null;

  function show() {
    const body = openDrawer('find', 'Find and replace');
    body.classList.add('find');
    const sel = getSelection().toString().trim();
    if (sel && sel.length < 80 && !sel.includes('\n')) f.q = sel;
    body.innerHTML = `
      <label class="field">Find<input type="search" id="find-q" autocomplete="off" spellcheck="false"></label>
      <label class="field">Replace with<input type="text" id="find-r" autocomplete="off" spellcheck="false"></label>
      <div class="find-opts">
        <div class="seg" id="find-scope">
          <button type="button" data-scope="chapter">This chapter</button>
          <button type="button" data-scope="book">Whole book</button>
        </div>
        <label><input type="checkbox" id="find-case"> Match case</label>
        <label><input type="checkbox" id="find-words"> Whole words</label>
      </div>
      <div class="find-go">
        <span id="find-count" class="muted" aria-live="polite"></span>
        <button type="button" id="find-replace" class="primary" disabled>Replace</button>
      </div>
      <div id="find-hits" class="find-hits"></div>`;
    $('find-q').value = f.q; $('find-r').value = f.replacement;
    $('find-case').checked = f.case; $('find-words').checked = f.words;
    const seg = $('find-scope');
    const setScope = s => { f.scope = s; seg.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.scope === s)); };
    setScope(f.scope);
    seg.addEventListener('click', e => { const b = e.target.closest('button'); if (b) { setScope(b.dataset.scope); run(); } });
    $('find-q').addEventListener('input', e => { f.q = e.target.value; clearTimeout(timer); timer = setTimeout(run, 220); });
    $('find-q').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); const h = f.hits.find(x => !f.skip.has(x.id)); if (h) go(h); } });
    $('find-r').addEventListener('input', e => { f.replacement = e.target.value; label(); drawHits(); });
    $('find-case').addEventListener('change', e => { f.case = e.target.checked; run(); });
    $('find-words').addEventListener('change', e => { f.words = e.target.checked; run(); });
    $('find-replace').addEventListener('click', replaceAll);
    $('find-q').focus(); $('find-q').select();
    run();
  }

  async function run() {
    f.skip.clear();
    if (!f.q) { f.hits = []; f.total = 0; drawHits(); label(); return; }
    await flush();
    const scope = f.scope === 'book' ? 'book' : state.file;
    const r = await api(`/api/search?q=${encodeURIComponent(f.q)}&scope=${encodeURIComponent(scope)}&case=${f.case ? 1 : 0}&words=${f.words ? 1 : 0}`);
    f.hits = r.hits; f.total = r.total;
    drawHits(); label();
  }

  function chosen() { return f.hits.filter(h => !f.skip.has(h.id)); }

  function label() {
    const n = chosen().length;
    $('find-count').textContent = !f.q ? '' : f.total === 0 ? 'No matches' :
      `${f.total} match${f.total === 1 ? '' : 'es'}` + (f.scope === 'book' ? (n => ` in ${n} section${n === 1 ? '' : 's'}`)(new Set(f.hits.map(h => h.file)).size) : '');
    const b = $('find-replace');
    b.disabled = !n || !f.q;
    b.textContent = n ? `Replace ${n}` : 'Replace';
  }

  function drawHits() {
    const box = $('find-hits');
    if (!box) return;
    box.innerHTML = '';
    let file = null;
    for (const h of f.hits) {
      if (f.scope === 'book' && h.file !== file) {
        file = h.file;
        const t = document.createElement('div'); t.className = 'find-file'; t.textContent = h.title;
        box.append(t);
      }
      const row = document.createElement('div'); row.className = 'find-hit';
      const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = !f.skip.has(h.id);
      cb.title = 'Include in Replace';
      cb.addEventListener('change', () => { cb.checked ? f.skip.delete(h.id) : f.skip.add(h.id); label(); });
      const b = document.createElement('button'); b.type = 'button'; b.className = 'find-ctx';
      const m = document.createElement(f.replacement ? 'del' : 'mark'); m.textContent = h.match;
      b.append(document.createTextNode(h.before), m);
      if (f.replacement) { const ins = document.createElement('ins'); ins.textContent = f.replacement; b.append(ins); }
      b.append(document.createTextNode(h.after));
      b.addEventListener('click', () => go(h));
      row.append(cb, b);
      box.append(row);
    }
  }

  async function go(h) {
    if (h.file !== state.file) { await openFile(h.file); await loadBook(); }
    const leaves = [...page.querySelectorAll('.leaf')];
    const texts = leaves.map(readerText);
    const at = locate(texts, h.match, h.before.replace(/^…/, '').slice(-24), h.after.replace(/…$/, '').slice(0, 24), { leaf: h.leaf, at: h.at });
    if (!at) return;
    page.querySelectorAll('mark.hit').forEach(m => m.replaceWith(...m.childNodes));
    const marks = highlight(leaves[at.li], at.at, at.at + h.match.length, () => { const m = document.createElement('mark'); m.className = 'hit'; return m; });
    marks[0]?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    setTimeout(() => { page.querySelectorAll('mark.hit').forEach(m => m.replaceWith(...m.childNodes)); leaves[at.li].normalize(); }, 2400);
  }

  async function replaceAll() {
    const ids = chosen().map(h => h.id);
    if (!ids.length) return;
    await flush();
    const scope = f.scope === 'book' ? 'book' : state.file;
    try {
      const r = await api('/api/replace', { method: 'POST', body: JSON.stringify({ q: f.q, replacement: f.replacement, scope, case: f.case, words: f.words, ids }) });
      const files = Object.keys(r.changed).length;
      toast(`Replaced ${r.replaced}` + (files > 1 ? ` in ${files} sections` : '') + (r.skipped ? `. ${r.skipped} cross italics or a line break; change those by hand.` : ''));
      if (r.changed[state.file]) await reloadFile();
      await loadBook();
      run();
    } catch (e) { toast(e.message); }
  }

  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'f' && !e.altKey) {
      if (!$('preview').hidden || !$('pile').hidden) return;
      e.preventDefault();
      if (e.shiftKey) f.scope = 'book';
      show();
    }
  });

  return { show };
}
