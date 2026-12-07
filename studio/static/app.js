import { parseBlocks, serializeBlocks, renderInline, domToMd, headingInfo, divClass, plainWords, readerText, highlight, offsetOf } from './markdown.js';
import { setupHouseStyle } from './housestyle.js';
import { setupFind } from './find.js';
import { setupTimeline } from './timeline.js';
import { setupPublish } from './publish.js';
import { setupDesign } from './design.js';

const $ = id => document.getElementById(id);
const page = $('page');
const state = { book: null, file: null, text: '', hash: '', tree: [], timer: null, saving: null, dirty: new Set(), conflict: false,
  review: { items: [] }, reviewKey: '', active: null, pictures: {} };

// ---------- server ----------
async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts });
  const data = await res.json().catch(() => ({}));
  if (!res.ok && res.status !== 409) throw new Error(data.error || res.statusText);
  return { status: res.status, ...data };
}

// ---------- sidebar ----------
async function loadBook() {
  state.book = await api('/api/book');
  const b = state.book;
  $('book-title').textContent = b.title || 'Book';
  document.title = `${b.title || 'Book'} · Book Studio`;
  const nav = $('chapters');
  nav.innerHTML = '';
  let total = 0;
  for (const c of b.chapters) {
    total += c.words;
    const a = document.createElement('a');
    a.href = '#' + c.file;
    a.dataset.file = c.file;
    a.draggable = true;
    a.title = `${c.typeLabel} · drag to move`;
    a.className = [c.part ? 'part' : '', c.level === 2 ? 'in-part' : '', c.hidden ? 'hidden' : ''].join(' ');
    const num = document.createElement('span');
    num.className = 'num';
    num.textContent = c.number || '';
    const title = document.createElement('span');
    title.className = 't';
    title.textContent = c.title || c.file;
    const grip = document.createElement('span');
    grip.className = 'grip';
    grip.innerHTML = '<svg class="ic"><use href="#i-grip"/></svg>';
    const more = document.createElement('button');
    more.type = 'button'; more.className = 'icon more';
    more.setAttribute('aria-label', `More for ${c.title}`); more.setAttribute('aria-haspopup', 'menu');
    more.innerHTML = '<svg class="ic"><use href="#i-more"/></svg>';
    more.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openSectionMenu(more, c); });
    a.append(grip, num, title, more);
    if (c.editions && c.editions !== 'both') {
      const ed = document.createElement('span');
      ed.className = 'edition';
      ed.textContent = c.editions === 'ebook' ? 'ebook only' : 'print only';
      a.append(ed);
    }
    if (c.changed) {
      const dot = document.createElement('span');
      dot.className = 'dot';
      dot.textContent = '●';
      dot.title = 'Changed since the last saved version';
      a.append(dot);
    }
    if (c.file === state.file) a.setAttribute('aria-current', 'page');
    a.addEventListener('click', e => { e.preventDefault(); openFile(c.file); });
    a.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', c.file); e.dataTransfer.effectAllowed = 'move'; a.classList.add('dragging'); });
    a.addEventListener('dragend', () => { a.classList.remove('dragging'); clearDrop(); });
    a.addEventListener('dragover', e => {
      e.preventDefault();
      const r = a.getBoundingClientRect();
      const before = e.clientY < r.top + r.height / 2;
      clearDrop();
      a.classList.add(before ? 'drop-before' : 'drop-after');
    });
    a.addEventListener('drop', async e => {
      e.preventDefault();
      const moved = e.dataTransfer.getData('text/plain');
      const before = a.classList.contains('drop-before');
      clearDrop();
      if (!moved || moved === c.file) return;
      const files = state.book.chapters.map(x => x.file).filter(f => f !== moved);
      files.splice(files.indexOf(c.file) + (before ? 0 : 1), 0, moved);
      await structureChange('/api/structure/order', { order: files });
      flashItem(moved);
      toast('Moved. Chapters and parts renumbered.');
    });
    nav.append(a);
  }
  $('total-words').textContent = `${total.toLocaleString()} words in the book`;
  updatePileEntry();
}

// ---------- open and render a chapter ----------
async function openFile(name) {
  await flush();
  const r = await api('/api/file?name=' + encodeURIComponent(name));
  state.file = name; state.text = r.text; state.hash = r.hash; state.conflict = false;
  state.tree = parseBlocks(r.text);
  state.dirty.clear();
  hideBanner();
  await loadReview(true);
  render();
  history.replaceState(null, '', '#' + name);
  document.querySelectorAll('#chapters a').forEach(a => a.toggleAttribute('aria-current', a.dataset.file === name));
  document.querySelector('#chapters a[aria-current]')?.setAttribute('aria-current', 'page');
  $('scroller').scrollTop = 0;
  setSaveState('');
  if (!$('drawer').hidden && $('drawer').dataset.view === 'history-chapter') tools.timeline.show('chapter');
  tools.style?.refresh();
  showReview(state.review.items.some(it => it.status === 'open') || !$('review').hidden);
}

function noteNumbers(tree) {
  const nums = {};
  let n = 0;
  const visit = blocks => blocks.forEach(b => {
    const texts = b.type === 'list' ? b.items : b.type === 'note' ? [] : [b.text || ''];
    texts.forEach(t => { for (const m of t.matchAll(/\[\^([^\]]+)\]/g)) if (!(m[1] in nums)) nums[m[1]] = ++n; });
    if (b.children) visit(b.children);
  });
  visit(tree);
  return nums;
}

function render() {
  const nums = noteNumbers(state.tree);
  const opts = { noteNumbers: nums, base: '/' };
  page.innerHTML = '';
  const notes = [];
  let afterBreak = false;
  const build = (blocks, path, parent) => blocks.forEach((b, i) => {
    const p = [...path, i];
    if (b.type === 'note') { notes.push({ b, p }); return; }
    const el = blockEl(b, p, opts);
    if (afterBreak && el.tagName === 'P') el.classList.add('after-break');
    afterBreak = b.type === 'hr' || (b.type === 'div' && divClass(b.open) === 'space-break');
    parent.append(el);
    if (b.children) build(b.children, p, el.querySelector('.children') || el);
  });
  build(state.tree, [], page);
  if (notes.length) {
    const box = document.createElement('section');
    box.className = 'notes';
    box.innerHTML = '<h3>Notes in this chapter</h3>';
    notes.sort((a, b) => (nums[a.b.id] || 999) - (nums[b.b.id] || 999)).forEach(({ b, p }) => {
      const row = document.createElement('div');
      row.className = 'note';
      row.id = 'note-' + b.id;
      const n = document.createElement('span');
      n.className = 'n';
      n.textContent = nums[b.id] || '?';
      n.title = 'Go to the note marker';
      n.addEventListener('click', () => flashRef(b.id));
      row.append(n, leaf('div', b.text, p, null, opts));
      box.append(row);
    });
    page.append(box);
  }
  updateWords();
  applyReview();
  tools.design?.decorate();
}

function leaf(tag, md, path, item, opts) {
  const el = document.createElement(tag);
  el.className = 'leaf';
  el.contentEditable = 'true';
  el.dataset.path = path.join('/');
  if (item != null) el.dataset.item = item;
  el.innerHTML = renderInline(md, opts);
  return el;
}

// Under each picture: how it appears in the ebook and in print
// (book.yaml ebook-images and print.yaml images).
const PRINT_WIDTHS = { '3.75in': 'full width', '1.875in': 'half width' };
function pictureNote(src) {
  const pic = state.pictures[src];
  if (!pic) return null;
  const note = document.createElement('span');
  note.className = 'pic-note';
  note.contentEditable = 'false';
  note.dataset.ui = '';
  const ebook = pic.ebook === '100%' ? 'full width' : `${pic.ebook} of the screen`;
  const pr = pic.print || {};
  const facing = pr.placement === 'facing';
  const print = facing ? 'a full page on the left, facing the chapter opening'
    : pr.width ? (PRINT_WIDTHS[pr.width] || `${pr.width} wide`) : 'full width';
  note.innerHTML = '<span class="ed"><b>Ebook</b> <span></span></span><span class="ed"><b>Print</b> <span></span></span>';
  const [e, p] = note.querySelectorAll('.ed > span');
  e.textContent = ebook; p.textContent = print;
  if (facing && pr.file) {
    const thumb = document.createElement('img');
    thumb.className = 'pic-thumb';
    thumb.src = '/' + pr.file;
    thumb.alt = 'The full-page print version';
    thumb.title = 'The full-page print version';
    note.lastElementChild.prepend(thumb);
  }
  note.title = 'Ebook sizes are set in book.yaml, print layout in print.yaml';
  return note;
}

function blockEl(b, p, opts) {
  switch (b.type) {
    case 'heading': {
      const info = headingInfo(b);
      const h = document.createElement('h' + Math.min(b.level, 3));
      h.className = info.classes.join(' ');
      if (info.classes.includes('hidden-title')) h.title = 'This title is hidden in the book';
      const shown = info.label || info.number;
      if (shown) {
        const lab = document.createElement('span');
        lab.className = 'label';
        lab.contentEditable = 'false';
        lab.textContent = shown;
        h.append(lab);
      }
      h.append(leaf('span', b.text, p, null, opts));
      return h;
    }
    case 'para':
      if (/^!\[[^\]]*\]\([^)]*\)$/.test(b.text)) {
        const fig = document.createElement('p');
        fig.className = 'figure';
        fig.innerHTML = renderInline(b.text, opts);
        const src = b.text.match(/\]\(([^)]*)\)$/)[1];
        const note = pictureNote(src);
        if (note) { fig.querySelector('img').style.width = state.pictures[src].ebook; fig.append(note); }
        return fig;
      }
      return leaf('p', b.text, p, null, opts);
    case 'div': {
      const d = document.createElement('div');
      d.className = 'div ' + divClass(b.open);
      return d;
    }
    case 'quote': return document.createElement('blockquote');
    case 'list': {
      const l = document.createElement(b.ordered ? 'ol' : 'ul');
      b.items.forEach((t, k) => l.append(leaf('li', t, p, k, opts)));
      return l;
    }
    case 'hr': {
      const d = document.createElement('div');
      d.className = 'ornament';
      d.innerHTML = '<img src="/images/ornament.jpg" alt="Scene break">';
      const x = document.createElement('button');
      x.type = 'button'; x.className = 'remove'; x.textContent = 'Remove';
      x.addEventListener('click', () => { const r = resolve(p.join('/')); r.container.splice(r.index, 1); render(); scheduleSave(); });
      d.append(x);
      return d;
    }
    case 'comment': {
      const c = document.createElement('div');
      c.className = 'md-comment';
      return c;
    }
  }
  return document.createElement('div');
}

function updateWords() {
  const n = plainWords(serializeBlocks(state.tree.filter(b => b.type !== 'note')));
  const info = state.book?.chapters.find(c => c.file === state.file);
  $('chapter-title').textContent = info ? (info.number && !info.part ? `${info.number}. ` : '') + info.title : state.file;
  $('chapter-words').textContent = `${n.toLocaleString()} words`;
}

// ---------- tree paths ----------
function resolve(path) {
  const idx = path.split('/').map(Number);
  let container = state.tree;
  for (let k = 0; k < idx.length - 1; k++) container = container[idx[k]].children;
  const index = idx[idx.length - 1];
  return { container, index, block: container[index] };
}

// ---------- editing ----------
function commitLeaf(el) {
  if (!state.dirty.has(el)) return false;
  state.dirty.delete(el);
  const md = domToMd(el);
  const r = resolve(el.dataset.path);
  if (el.dataset.item != null) r.block.items[+el.dataset.item] = md;
  else r.block.text = md;
  return true;
}

function commitAll() {
  let any = false;
  for (const el of [...state.dirty]) any = commitLeaf(el) || any;
  return any;
}

function pruned(blocks) {
  return blocks.filter(b => !(b.type === 'para' && !b.text.trim()))
    .map(b => (b.children ? { ...b, children: pruned(b.children) } : b));
}

function scheduleSave() {
  setSaveState('Unsaved changes');
  clearTimeout(state.timer);
  state.timer = setTimeout(save, 700);
}

async function save() {
  clearTimeout(state.timer);
  commitAll();
  if (state.conflict || !state.file) return;
  const text = serializeBlocks(pruned(state.tree));
  if (text === state.text) { setSaveState('Saved'); return; }
  setSaveState('Saving…');
  const name = state.file;
  state.saving = api('/api/file', { method: 'PUT', body: JSON.stringify({ name, text, base: state.hash }) });
  try {
    const r = await state.saving;
    if (r.status === 409) return showConflict(r);
    if (name === state.file) { state.text = text; state.hash = r.hash; }
    setSaveState('Saved');
    refreshSidebar();
    tools.style?.later();
  } catch (e) {
    setSaveState('Could not save: ' + e.message);
  } finally { state.saving = null; }
}

async function flush() {
  if (state.dirty.size || state.timer) await save();
  if (state.saving) await state.saving.catch(() => {});
}

let sidebarTimer;
function refreshSidebar() { clearTimeout(sidebarTimer); sidebarTimer = setTimeout(loadBook, 400); }

const STATUS = /^(|Saved|Saving…|Unsaved changes|Not saved|Could not save.*)$/;
function setSaveState(t) {
  if (!STATUS.test(t)) { toast(t); return; }
  const el = $('save-state');
  el.className = t === 'Saved' ? 'saved' : /^(Saving|Unsaved)/.test(t) ? 'busy' : /^(Could not|Not saved)/.test(t) ? 'error' : '';
  if (t === 'Saved') el.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>Saved';
  else el.textContent = t;
}

let toastTimer;
function toast(msg) {
  const t = $('toast');
  t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 2800);
}

function flashItem(file) {
  const a = document.querySelector(`#chapters a[data-file="${CSS.escape(file)}"]`);
  if (!a) return;
  a.scrollIntoView({ block: 'nearest' });
  a.classList.remove('moved'); void a.offsetWidth; a.classList.add('moved');
}

let popCleanup = null;
function closePop() {
  const p = $('pop');
  if (p.hidden) return;
  p.hidden = true; p.innerHTML = '';
  if (popCleanup) { const f = popCleanup; popCleanup = null; f(); }
}
function openPop(rect, build, { menu = false, onClose = null } = {}) {
  closePop();
  const p = $('pop');
  p.className = 'pop' + (menu ? ' menu' : '');
  build(p);
  p.hidden = false;
  popCleanup = onClose;
  const w = p.offsetWidth, h = p.offsetHeight;
  let x = Math.min(Math.max(8, rect.left), innerWidth - w - 8);
  let y = rect.bottom + 8;
  if (y + h > innerHeight - 8) y = Math.max(8, rect.top - h - 8);
  p.style.left = x + 'px'; p.style.top = y + 'px';
  const first = p.querySelector('input, textarea, button');
  first && first.focus();
}
document.addEventListener('mousedown', e => {
  if (!$('pop').hidden && !e.target.closest('#pop, .more')) closePop();
});

function selectionRect(fallbackEl) {
  const sel = getSelection();
  if (sel.rangeCount) {
    const r = sel.getRangeAt(0).getBoundingClientRect();
    if (r.width || r.height) return r;
  }
  return fallbackEl.getBoundingClientRect();
}

page.addEventListener('input', e => {
  const el = e.target.closest('[contenteditable="true"]');
  if (!el) return;
  state.dirty.add(el);
  scheduleSave();
});
page.addEventListener('focusout', e => {
  const el = e.target.closest?.('[contenteditable="true"]');
  if (el && commitLeaf(el)) scheduleSave();
});
page.addEventListener('paste', e => {
  e.preventDefault();
  const text = (e.clipboardData.getData('text/plain') || '').replace(/\s*\n\s*/g, ' ');
  document.execCommand('insertText', false, text);
});
page.addEventListener('click', e => {
  const mk = e.target.closest('mark.rv, .sugg-ins');
  if (mk) { selectItem(mk.dataset.rid, false); }
  const ref = e.target.closest('sup.ref');
  if (ref) { flashNote(ref.dataset.id); return; }
  const a = e.target.closest('a');
  if (a && (e.metaKey || e.ctrlKey)) window.open(a.href, '_blank');
});

function caretRange() {
  const sel = getSelection();
  return sel.rangeCount ? sel.getRangeAt(0) : null;
}

function textBeforeCaret(el) {
  const r = caretRange();
  if (!r) return null;
  const pre = document.createRange();
  pre.setStart(el, 0);
  pre.setEnd(r.startContainer, r.startOffset);
  return pre.toString();
}

function placeCaret(el, offset) {
  el.focus();
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node, left = offset;
  while ((node = walker.nextNode())) {
    if (left <= node.length) {
      const r = document.createRange();
      r.setStart(node, left); r.collapse(true);
      const s = getSelection(); s.removeAllRanges(); s.addRange(r);
      return;
    }
    left -= node.length;
  }
  const r = document.createRange();
  r.selectNodeContents(el); r.collapse(offset === 0);
  const s = getSelection(); s.removeAllRanges(); s.addRange(r);
}

function focusLeaf(path, item, offset = 0) {
  const sel = `[data-path="${path}"]` + (item != null ? `[data-item="${item}"]` : '');
  const el = page.querySelector(sel);
  if (el) placeCaret(el, offset);
}

function split(el) {
  const r = caretRange();
  if (!r) return;
  r.deleteContents();
  const tail = document.createRange();
  tail.setStart(r.endContainer, r.endOffset);
  tail.setEnd(el, el.childNodes.length);
  const holder = document.createElement('div');
  holder.append(tail.extractContents());
  state.dirty.delete(el);
  const left = domToMd(el), right = domToMd(holder);
  const ref = resolve(el.dataset.path);
  if (el.dataset.item != null) {
    const k = +el.dataset.item;
    ref.block.items[k] = left;
    ref.block.items.splice(k + 1, 0, right);
    render(); focusLeaf(el.dataset.path, k + 1);
  } else {
    ref.block.text = left;
    ref.container.splice(ref.index + 1, 0, { type: 'para', text: right });
    const parts = el.dataset.path.split('/');
    parts[parts.length - 1] = ref.index + 1;
    render(); focusLeaf(parts.join('/'));
  }
  scheduleSave();
}

function merge(el) {
  const ref = resolve(el.dataset.path);
  commitLeaf(el);
  if (el.dataset.item != null) {
    const k = +el.dataset.item;
    if (k === 0) return false;
    const prev = ref.block.items[k - 1];
    const at = plainLength(prev);
    ref.block.items[k - 1] = prev + ref.block.items[k];
    ref.block.items.splice(k, 1);
    render(); focusLeaf(el.dataset.path, k - 1, at);
    scheduleSave();
    return true;
  }
  const prev = ref.container[ref.index - 1];
  if (!prev || prev.type !== 'para' || ref.block.type !== 'para') return false;
  const at = plainLength(prev.text);
  prev.text = prev.text + ref.block.text;
  ref.container.splice(ref.index, 1);
  const parts = el.dataset.path.split('/');
  parts[parts.length - 1] = ref.index - 1;
  render(); focusLeaf(parts.join('/'), null, at);
  scheduleSave();
  return true;
}

function plainLength(md) {
  const d = document.createElement('div');
  d.innerHTML = renderInline(md);
  return d.textContent.length;
}

page.addEventListener('keydown', e => {
  const el = e.target.closest?.('[contenteditable="true"]');
  if (!el) return;
  const kind = resolve(el.dataset.path).block.type;
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    if (kind === 'para' || el.dataset.item != null) split(el);
    return;
  }
  if (e.key === 'Enter' && e.shiftKey) {
    e.preventDefault();
    if (kind === 'para') document.execCommand('insertLineBreak');
    return;
  }
  if (e.key === 'Backspace' && getSelection().isCollapsed && textBeforeCaret(el) === '') {
    if (merge(el)) e.preventDefault();
  }
});

document.addEventListener('keydown', e => {
  const mod = e.metaKey || e.ctrlKey;
  if (mod && e.key === 's') { e.preventDefault(); save(); toast('Saved'); }
  const leaf = document.activeElement?.closest?.('#page [contenteditable="true"]');
  if (mod && e.key.toLowerCase() === 'k' && leaf) { e.preventDefault(); linkPop(leaf); }
  if (mod && e.altKey && (e.key.toLowerCase() === 'm' || e.code === 'KeyM') && leaf) { e.preventDefault(); addComment(leaf); }
  if (e.key === 'Escape') {
    if (!$('pop').hidden) { closePop(); return; }
    if (!$('pile').hidden) { closePile(); return; }
    if (!$('drawer').hidden) { $('drawer').hidden = true; return; }
  }
  if (e.key === 'Escape' && document.body.classList.contains('focus')) toggleFocus();
});

// ---------- toolbar ----------
document.querySelector('.tools').addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });
document.querySelector('.tools').addEventListener('click', e => {
  const btn = e.target.closest('button');
  if (!btn || !btn.dataset.cmd) return;
  const cmd = btn.dataset.cmd;
  const el = document.activeElement?.closest?.('#page [contenteditable="true"]') ||
    (cmd === 'comment' ? getSelection().anchorNode?.parentElement?.closest('#page .leaf') : null);
  if (!el) { setSaveState('Click into the text first'); return; }
  document.execCommand('styleWithCSS', false, false);
  if (cmd === 'bold' || cmd === 'italic') document.execCommand(cmd);
  if (cmd === 'link') { linkPop(el); return; }
  if (cmd === 'note') addNote(el);
  if (cmd === 'break') addBreak(el);
  if (cmd === 'comment') addComment(el);
  if (!['note', 'break', 'comment'].includes(cmd)) { state.dirty.add(el); scheduleSave(); }
});

function linkPop(el) {
  const sel = getSelection();
  const range = sel.rangeCount ? sel.getRangeAt(0).cloneRange() : null;
  if (!range || range.collapsed) { toast('Select the words to link first'); return; }
  const existing = range.commonAncestorContainer.parentElement?.closest('a');
  openPop(selectionRect(el), p => {
    p.innerHTML = '<input type="url" placeholder="https://" aria-label="Link address"><div class="row"><span class="hint">Enter to add</span></div>';
    const input = p.querySelector('input');
    input.value = existing ? existing.getAttribute('href') : '';
    const row = p.querySelector('.row');
    if (existing) {
      const rm = document.createElement('button'); rm.type = 'button'; rm.textContent = 'Remove link';
      rm.addEventListener('click', () => { restore(); document.execCommand('unlink'); done(); });
      row.append(rm);
    }
    const add = document.createElement('button'); add.type = 'button'; add.className = 'primary'; add.textContent = existing ? 'Update' : 'Add link';
    row.append(add);
    const restore = () => { el.focus(); sel.removeAllRanges(); sel.addRange(range); };
    const done = () => { state.dirty.add(el); scheduleSave(); closePop(); };
    const apply = () => {
      const url = input.value.trim();
      if (!url) return;
      restore();
      document.execCommand('createLink', false, /^(https?:|mailto:)/.test(url) ? url : 'https://' + url);
      done();
    };
    add.addEventListener('click', apply);
    input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); apply(); } });
  });
}

function addNote(el) {
  const ids = [];
  const visit = bs => bs.forEach(b => { if (b.type === 'note') ids.push(b.id); if (b.children) visit(b.children); });
  visit(state.tree);
  const prefix = state.file.match(/^ch\d\d/) ? state.file.slice(0, 4) : state.file.replace(/\.md$/, '');
  const used = ids.filter(id => id.startsWith(prefix + '-')).map(id => +id.slice(prefix.length + 1)).filter(Number.isFinite);
  const id = `${prefix}-${(used.length ? Math.max(...used) : 0) + 1}`;
  const r = caretRange();
  const sup = document.createElement('sup');
  sup.className = 'ref'; sup.contentEditable = 'false'; sup.dataset.id = id; sup.textContent = '•';
  r.collapse(false);
  r.insertNode(sup);
  state.dirty.add(el);
  commitLeaf(el);
  state.tree.push({ type: 'note', id, text: '' });
  render();
  scheduleSave();
  const row = document.getElementById('note-' + id);
  row?.scrollIntoView({ block: 'center' });
  row?.querySelector('.leaf')?.focus();
}

function addBreak(el) {
  commitLeaf(el);
  const top = +el.dataset.path.split('/')[0];
  state.tree.splice(top + 1, 0, { type: 'hr' });
  render();
  scheduleSave();
}

function flashNote(id) {
  const row = document.getElementById('note-' + id);
  if (!row) return;
  row.scrollIntoView({ block: 'center', behavior: 'smooth' });
  row.classList.add('flash');
  setTimeout(() => row.classList.remove('flash'), 1200);
}

function flashRef(id) {
  const sup = page.querySelector(`sup.ref[data-id="${CSS.escape(id)}"]`);
  if (!sup) return;
  sup.scrollIntoView({ block: 'center', behavior: 'smooth' });
  sup.classList.add('flash');
  setTimeout(() => sup.classList.remove('flash'), 1200);
}

// ---------- review: comments and suggested edits ----------
async function loadReview(force) {
  if (!state.file) return false;
  const r = await api('/api/review?name=' + encodeURIComponent(state.file)).catch(() => null);
  if (!r) return false;
  const key = JSON.stringify(r.items);
  if (!force && key === state.reviewKey) return false;
  state.review = r; state.reviewKey = key;
  return true;
}

// Proofread: errors with one right answer. Copy edit: judgment calls. Comment: questions and notes.
const itemType = it => it.type || (it.kind === 'suggestion' ? 'copyedit' : 'comment');
const TYPE_LABEL = { proofread: 'Proofread', copyedit: 'Copy edit', comment: 'Comment' };
let reviewFilter = 'all';
try { reviewFilter = localStorage.getItem('reviewFilter') || 'all'; } catch { /* private window */ }
const inFilter = t => reviewFilter === 'all' || t === reviewFilter;
const visibleItems = () => state.review.items.filter(it => (it.status === 'open' || $('show-resolved').checked) && inFilter(itemType(it)));

function score(text, at, len, prefix = '', suffix = '') {
  let s = 0;
  const before = text.slice(0, at), after = text.slice(at + len);
  while (s < prefix.length && before[before.length - 1 - s] === prefix[prefix.length - 1 - s]) s++;
  let t = 0;
  while (t < suffix.length && after[t] === suffix[t]) t++;
  return s + t;
}

function locate(texts, quote, prefix, suffix, hint) {
  let best = null;
  const far = (li, at) => hint ? Math.abs(li - hint.leaf) * 1e6 + Math.abs(at - hint.at) : 0;
  texts.forEach((t, li) => {
    for (let at = t.indexOf(quote); at >= 0; at = t.indexOf(quote, at + 1)) {
      const sc = score(t, at, quote.length, prefix, suffix), d = far(li, at);
      if (!best || sc > best.sc || (sc === best.sc && d < best.d)) best = { li, at, sc, d };
    }
  });
  return best;
}

function clearReviewMarks() {
  page.querySelectorAll('[data-ui]:not(.pic-note)').forEach(n => n.remove());
  page.querySelectorAll('mark.rv, mark.hs, mark.hit').forEach(m => m.replaceWith(...m.childNodes));
  page.querySelectorAll('.leaf').forEach(l => l.normalize());
}

function applyReview() {
  clearReviewMarks();
  const leaves = [...page.querySelectorAll('.leaf')];
  const texts = leaves.map(readerText);
  const order = new Map();
  for (const it of visibleItems()) {
    it._found = true;
    const a = it.anchor || {};
    if (a.chapter) { order.set(it.id, -1); continue; }
    if (a.image) { order.set(it.id, -0.5); continue; }   // a picture's description
    const start = locate(texts, a.quote, a.prefix, a.suffix, a.hint);
    if (!start) { it._found = false; continue; }
    const cls = 'rv ' + (it.kind === 'suggestion' ? 'sugg' : 'comment') + (it.status !== 'open' ? ' resolved' : '');
    const make = () => { const m = document.createElement('mark'); m.className = cls; m.dataset.rid = it.id; return m; };
    let marks;
    if (a.end) {
      const end = locate(texts, a.end, a.end_prefix, a.end_suffix);
      if (!end || end.li < start.li) { it._found = false; continue; }
      marks = [];
      for (let li = start.li; li <= end.li; li++) {
        const from = li === start.li ? start.at : 0;
        const to = li === end.li ? end.at + a.end.length : texts[li].length;
        marks.push(...highlight(leaves[li], from, to, make));
      }
    } else {
      marks = highlight(leaves[start.li], start.at, start.at + a.quote.length, make);
    }
    order.set(it.id, start.li * 1e6 + start.at);
    if (it.kind === 'suggestion' && it.status === 'open' && marks.length) {
      const ins = document.createElement('span');
      ins.className = 'sugg-ins'; ins.dataset.ui = '1'; ins.dataset.rid = it.id; ins.contentEditable = 'false';
      ins.innerHTML = renderInline(it.replacement || '');
      marks[marks.length - 1].after(ins);
    }
  }
  renderReviewPanel(order);
  tools.style?.draw();
}

function fmtDate(iso) {
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

function renderReviewPanel(order) {
  const list = $('review-list');
  list.innerHTML = '';
  const items = visibleItems().sort((a, b) => (order.get(a.id) ?? 9e12) - (order.get(b.id) ?? 9e12));
  const open = state.review.items.filter(it => it.status === 'open').length;
  const btn = $('toggle-review');
  btn.innerHTML = open ? `Review <span class="count">${open}</span>` : 'Review';
  const ch = state.book?.chapters.find(c => c.file === state.file);
  const waiting = state.review.items.filter(needsAuthor);
  if (ch) {
    ch.open = waiting.length;
    ch.openTypes = { proofread: 0, copyedit: 0, comment: 0 };
    for (const it of waiting) ch.openTypes[itemType(it)]++;
  }
  drawReviewFilter(waiting);
  updatePileEntry();
  if (!items.length) {
    const p = document.createElement('p');
    p.className = 'rv-empty';
    const what = reviewFilter === 'all' ? 'comments' : TYPE_LABEL[reviewFilter].toLowerCase() + ' items';
    p.textContent = bookOpen() ? `No open ${what} in this chapter.` : 'No comments on this chapter. Select some words and press Comment, or ask Claude to review it.';
    list.append(p);
    return;
  }
  for (const it of items) list.append(itemCard(it));
}

function drawReviewFilter(waiting) {
  const bar = $('rv-filter');
  const here = { all: waiting.length, proofread: 0, copyedit: 0, comment: 0 };
  for (const it of waiting) here[itemType(it)]++;
  bar.innerHTML = '';
  for (const t of ['all', 'proofread', 'copyedit', 'comment']) {
    const b = document.createElement('button');
    b.type = 'button'; b.dataset.type = t;
    b.setAttribute('aria-pressed', reviewFilter === t);
    b.innerHTML = `${t === 'all' ? 'All' : t === 'comment' ? 'Comments' : TYPE_LABEL[t]} <span class="n">${here[t]}</span>`;
    b.addEventListener('click', () => setReviewFilter(t));
    bar.append(b);
  }
  // proofread fixes have one right answer, so they can be accepted together
  const bulk = $('rv-bulk');
  const inBook = bookCount('proofread');
  bulk.hidden = reviewFilter !== 'proofread' || !inBook;
  if (!bulk.hidden) {
    bulk.innerHTML = '';
    const mk = (label, scope, n) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.disabled = !n;
      b.addEventListener('click', () => acceptAll('proofread', scope, n, b));
      bulk.append(b); return b;
    };
    mk(`Accept all ${here.proofread} in this chapter`, 'chapter', here.proofread).className = 'primary';
    mk(`All ${inBook} in the book`, 'book', inBook);
  }
}

function setReviewFilter(t) {
  reviewFilter = t;
  try { localStorage.setItem('reviewFilter', t); } catch { /* private window */ }
  flip.items = []; flip.i = -1;
  applyReview();
}

async function acceptAll(type, scope, n, btn) {
  if (scope === 'book' && !btn.dataset.armed) {
    btn.dataset.armed = '1'; btn.textContent = `Accept all ${n} in the book?`; btn.classList.add('primary');
    return;
  }
  await flush();
  btn.disabled = true; btn.textContent = 'Accepting…';
  try {
    const r = await api('/api/review', { method: 'POST', body: JSON.stringify({ name: state.file, op: 'accept-all', type, scope }) });
    await reloadFile();
    await loadBook();
    const left = r.failed.length ? ` ${r.failed.length} no longer fit the text and are still open.` : '';
    toast(`Accepted ${r.accepted} ${TYPE_LABEL[type].toLowerCase()} ${r.accepted === 1 ? 'fix' : 'fixes'}.${left}`);
  } catch (e) { toast(e.message); applyReview(); }
}

// re-read the open chapter after the server changed it, keeping your place
async function reloadFile() {
  const top = $('scroller').scrollTop;
  const r = await api('/api/file?name=' + encodeURIComponent(state.file));
  state.text = r.text; state.hash = r.hash; state.conflict = false;
  state.tree = parseBlocks(r.text);
  state.dirty.clear();
  await loadReview(true);
  render();
  $('scroller').scrollTop = top;
}

async function acceptItem(it) {
  await flush();
  try {
    await api('/api/review', { method: 'POST', body: JSON.stringify({ name: state.file, op: 'accept', id: it.id }) });
    await reloadFile();
  } catch (e) { toast(e.message); }
}

function itemCard(it) {
  const card = document.createElement('div');
  card.className = 'rv-item' + (it.status !== 'open' ? ' closed' : '') + (state.active === it.id ? ' active' : '');
  card.dataset.rid = it.id;
  const meta = document.createElement('div');
  meta.className = 'rv-meta';
  const who = document.createElement('span'); who.className = 'who'; who.textContent = it.author;
  const when = document.createElement('span'); when.textContent = fmtDate(it.created);
  meta.append(who, when);
  if (itemType(it) !== 'comment') { const ty = document.createElement('span'); ty.textContent = TYPE_LABEL[itemType(it)]; meta.append(ty); }
  if (it.status !== 'open') { const st = document.createElement('span'); st.textContent = it.status; meta.append(st); }
  if (!it._found && !it.anchor?.image) { const st = document.createElement('span'); st.textContent = 'text not found'; meta.append(st); }
  card.append(meta);
  const a = it.anchor || {};
  if (it.kind === 'suggestion') {
    const ch = document.createElement('div');
    ch.className = 'rv-change';
    const del = document.createElement('del'); del.textContent = a.quote;
    const ins = document.createElement('ins'); ins.innerHTML = renderInline(it.replacement || '');
    ch.append(del, ' ', ins);
    card.append(ch);
  } else {
    const q = document.createElement('div');
    q.className = 'rv-quote';
    q.textContent = a.chapter ? 'On the whole chapter' : a.end ? `“${a.quote}” … “${a.end}”` : `“${a.quote.length > 140 ? a.quote.slice(0, 140) + '…' : a.quote}”`;
    card.append(q);
  }
  if (it.text) { const t = document.createElement('div'); t.className = 'rv-text'; t.textContent = it.text; card.append(t); }
  if (it.replies?.length) {
    const rs = document.createElement('div'); rs.className = 'rv-replies';
    for (const r of it.replies) { const d = document.createElement('div'); d.textContent = `${r.author}: ${r.text}`; rs.append(d); }
    card.append(rs);
  }
  const acts = document.createElement('div');
  acts.className = 'rv-actions';
  const button = (label, fn, primary) => {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = label;
    if (primary) b.className = 'primary';
    b.addEventListener('click', e => { e.stopPropagation(); fn(); });
    acts.append(b);
  };
  if (it.status === 'open') {
    if (it.kind === 'suggestion') {
      if (it._found || it.anchor?.image) button('Accept', () => acceptItem(it), true);
      button('Reject', () => setStatus(it, 'rejected'));
    } else {
      button('Resolve', () => setStatus(it, 'resolved'));
    }
    button('Reply', () => showReply(card, it));
  } else {
    button('Reopen', () => setStatus(it, 'open'));
  }
  card.append(acts);
  card.addEventListener('click', () => selectItem(it.id, true));
  return card;
}

function showReply(card, it) {
  if (card.querySelector('.rv-reply')) return;
  const box = document.createElement('div');
  box.className = 'rv-reply';
  const ta = document.createElement('textarea');
  ta.placeholder = 'Reply';
  const send = document.createElement('button');
  send.type = 'button'; send.textContent = 'Send';
  send.addEventListener('click', async e => {
    e.stopPropagation();
    if (!ta.value.trim()) return;
    await reviewOp({ op: 'reply', id: it.id, text: ta.value.trim(), author: 'Author' });
  });
  ta.addEventListener('click', e => e.stopPropagation());
  box.append(ta, send);
  card.append(box);
  ta.focus();
}

async function reviewOp(body) {
  const r = await api('/api/review', { method: 'POST', body: JSON.stringify({ name: state.file, ...body }) });
  state.review = r; state.reviewKey = JSON.stringify(r.items);
  applyReview();
}

function setStatus(it, status) { return reviewOp({ op: 'status', id: it.id, status }); }

function selectItem(id, scrollPage) {
  state.active = id;
  page.querySelectorAll('mark.rv.active').forEach(m => m.classList.remove('active'));
  const marks = page.querySelectorAll(`mark.rv[data-rid="${CSS.escape(id)}"]`);
  marks.forEach(m => { m.classList.add('active'); m.classList.remove('pulse'); void m.offsetWidth; m.classList.add('pulse'); });
  if (scrollPage && marks[0]) marks[0].scrollIntoView({ block: 'center', behavior: 'smooth' });
  if (scrollPage && !marks.length) {
    const it = state.review.items.find(x => x.id === id);
    setSaveState(it?.anchor?.chapter ? 'This note is on the whole chapter' : 'That text is no longer in this chapter');
  }
  showReview(true);
  document.querySelectorAll('.rv-item').forEach(c => c.classList.toggle('active', c.dataset.rid === id));
  const card = document.querySelector(`.rv-item[data-rid="${CSS.escape(id)}"]`);
  if (!scrollPage) card?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

function addComment(el) {
  const sel = getSelection();
  const text = readerText(el);
  let start = 0, end = text.length;
  if (sel.rangeCount && !sel.isCollapsed) {
    const r = sel.getRangeAt(0);
    if (el.contains(r.startContainer) && el.contains(r.endContainer)) {
      start = offsetOf(el, r.startContainer, r.startOffset);
      end = offsetOf(el, r.endContainer, r.endOffset);
    }
  }
  const quote = text.slice(start, end).trim();
  if (!quote) { toast('Select some words to comment on'); return; }
  const at = text.indexOf(quote, start);
  openPop(selectionRect(el), p => {
    p.innerHTML = '<div class="q"></div><textarea placeholder="Your comment" aria-label="Comment"></textarea><div class="row"><span class="hint">⌘↵ to post</span><button type="button" class="cancel">Cancel</button><button type="button" class="primary">Comment</button></div>';
    p.querySelector('.q').textContent = `“${quote.length > 120 ? quote.slice(0, 120) + '…' : quote}”`;
    const ta = p.querySelector('textarea');
    const post = async () => {
      if (!ta.value.trim()) return;
      closePop();
      await reviewOp({ op: 'add', author: 'Author', text: ta.value.trim(),
        anchor: { quote, prefix: text.slice(Math.max(0, at - 40), at), suffix: text.slice(at + quote.length, at + quote.length + 40) } });
      showReview(true);
      toast('Comment added');
    };
    p.querySelector('.primary').addEventListener('click', post);
    p.querySelector('.cancel').addEventListener('click', closePop);
    ta.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); post(); } });
  });
}

// a Comment button above any words selected in the text
const selBtn = $('sel-comment');
let selDragging = false;
function selectedLeaf() {
  const sel = getSelection();
  if (!sel.rangeCount || sel.isCollapsed || !sel.toString().trim()) return null;
  const leafOf = n => (n?.nodeType === 3 ? n.parentElement : n)?.closest?.('#page .leaf');
  const a = leafOf(sel.anchorNode);
  return a && a === leafOf(sel.focusNode) ? a : null;
}
function updateSelBtn() {
  const el = !selDragging && $('pop').hidden ? selectedLeaf() : null;
  if (!el) { selBtn.hidden = true; return; }
  const r = getSelection().getRangeAt(0).getBoundingClientRect();
  const box = $('scroller').getBoundingClientRect();
  if (r.bottom < box.top || r.top > box.bottom) { selBtn.hidden = true; return; }
  selBtn.hidden = false;
  const w = selBtn.offsetWidth, h = selBtn.offsetHeight;
  let y = r.top - h - 8;
  if (y < box.top + 4) y = r.bottom + 8;
  selBtn.style.left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), innerWidth - w - 8) + 'px';
  selBtn.style.top = y + 'px';
}
page.addEventListener('mousedown', () => { selDragging = true; selBtn.hidden = true; });
document.addEventListener('mouseup', () => { if (selDragging) { selDragging = false; setTimeout(updateSelBtn); } });
document.addEventListener('selectionchange', () => requestAnimationFrame(updateSelBtn));
$('scroller').addEventListener('scroll', updateSelBtn);
addEventListener('resize', updateSelBtn);
selBtn.addEventListener('mousedown', e => e.preventDefault());   // keep the selection
selBtn.addEventListener('click', () => {
  const el = selectedLeaf();
  selBtn.hidden = true;
  if (el) addComment(el);
});

// ---------- review pile: every open item in the book, one at a time ----------
// Open items the author hasn't answered yet. Answered ones wait for Claude to apply.
const needsAuthor = it => it.status === 'open' && !(it.replies?.length && it.replies[it.replies.length - 1].author === 'Author');
const pile = { items: [], i: 0, done: new Map(), returnTo: null };
const bookCount = t => (state.book?.chapters || []).reduce((n, c) => n + (t === 'all' ? (c.open || 0) : (c.openTypes?.[t] || 0)), 0);
const bookOpen = () => bookCount(reviewFilter);
const pileFilter = x => needsAuthor(x.item) && inFilter(x.itemType || itemType(x.item));

function updatePileEntry() {
  const n = bookOpen();
  const entry = $('pile-entry');
  entry.hidden = $('rv-nav').hidden = !n;
  entry.innerHTML = `<span>Go through the review pile</span><span class="n">${n}</span>`;
  const at = flip.items.findIndex(x => x.item.id === state.active);
  $('nav-pos').textContent = at >= 0 && flip.items.length === n ? `${at + 1} of ${n} in the book` : `${n} ${reviewFilter === 'all' ? 'open ' : ''}in the book`;
}

// ---------- flip through open items in place, chapter to chapter ----------
const flip = { items: [], i: -1 };

async function navGo(dir) {
  await flush();
  const was = state.active, wasI = flip.i;
  const r = await api('/api/review-pile');
  flip.items = r.items.filter(pileFilter);
  const n = flip.items.length;
  if (!n) { flip.i = -1; updatePileEntry(); toast('Nothing left to review'); return; }
  let i = flip.items.findIndex(x => x.item.id === was);
  if (i >= 0) i += dir;
  else if (wasI >= 0) i = dir > 0 ? wasI : wasI - 1;   // the one we were on was just resolved
  else {                                             // start from where you are in the book
    const order = state.book.chapters.map(c => c.file);
    const here = order.indexOf(state.file), pos = x => order.indexOf(x.file);
    i = dir > 0 ? flip.items.findIndex(x => pos(x) >= here) : flip.items.map(pos).findLastIndex(p => p <= here);
    if (i < 0) i = dir > 0 ? 0 : n - 1;
  }
  flip.i = i = (i + n) % n;
  const x = flip.items[i];
  if (x.file !== state.file) await openFile(x.file);
  showReview(true);
  selectItem(x.item.id, true);
  document.querySelector('.rv-item.active')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  if (!x.context) $('scroller').scrollTo({ top: 0, behavior: 'smooth' });
  updatePileEntry();
}
$('nav-prev').addEventListener('click', () => navGo(-1));
$('nav-next').addEventListener('click', () => navGo(1));
document.addEventListener('keydown', e => {
  if (!e.altKey || e.metaKey || e.ctrlKey || !$('pile').hidden) return;
  if (e.target.closest('[contenteditable="true"], textarea, input')) return;
  if (e.key === 'ArrowDown') { e.preventDefault(); navGo(1); }
  if (e.key === 'ArrowUp') { e.preventDefault(); navGo(-1); }
});

function whereLabel(x) {
  if (x.type === 'part' && x.number) return `Part ${x.number}: ${x.title}`;
  if (x.number) return `Chapter ${x.number}: ${x.title}`;
  return x.title || x.file;
}

async function openPile() {
  await flush();
  const r = await api('/api/review-pile');
  pile.items = r.items.filter(pileFilter);
  pile.i = 0; pile.done = new Map(); pile.returnTo = state.file;
  $('pile').hidden = false;
  drawPile();
}

async function closePile() {
  $('pile').hidden = true;
  if (pile.returnTo && pile.returnTo !== state.file) await openFile(pile.returnTo);
  else if (await loadReview(true)) applyReview();
  await loadBook();
}

function trimContext(c) {
  let a = 0, b = c.text.length;
  if (c.start > 260) a = c.text.lastIndexOf(' ', c.start - 220) + 1;
  if (b - c.end > 260) b = c.text.indexOf(' ', c.end + 220);
  if (b < 0) b = c.text.length;
  return { pre: (a ? '…' : '') + c.text.slice(a, c.start), hit: c.text.slice(c.start, c.end), post: c.text.slice(c.end, b) + (b < c.text.length ? '…' : '') };
}

const DONE_LABEL = { answered: 'Answered', resolved: 'Resolved', accepted: 'Accepted', rejected: 'Rejected' };

function drawPile(dir) {
  const card = $('pile-card');
  const total = pile.items.length;
  const handled = pile.done.size;
  $('pile-progress').textContent = !total ? '' : pile.i >= total ? `${handled} of ${total} done` : `${pile.i + 1} of ${total} · ${handled} done`;
  $('pile-prev').disabled = pile.i <= 0;
  $('pile-next').disabled = pile.i >= total;
  card.className = 'pile-card' + (dir ? (dir > 0 ? ' enter-next' : ' enter-prev') : '');
  card.innerHTML = '';
  if (pile.i >= total) return drawPileDone(card);

  const x = pile.items[pile.i], it = x.item, a = it.anchor || {};
  const head = document.createElement('h3'); head.className = 'pile-where';
  const title = document.createElement('span'); title.textContent = whereLabel(x);
  const go = document.createElement('button'); go.type = 'button'; go.className = 'link open-ch'; go.textContent = 'Open in the chapter';
  go.addEventListener('click', () => openInChapter(x));
  head.append(title, go);
  card.append(head);

  const passage = document.createElement('blockquote'); passage.className = 'pile-passage';
  if (x.context) {
    const t = trimContext(x.context);
    const m = document.createElement('mark');
    if (it.kind === 'suggestion') {
      const del = document.createElement('del'); del.textContent = t.hit;
      const ins = document.createElement('ins'); ins.innerHTML = renderInline(it.replacement || '');
      m.className = 'rv-change'; m.append(del, ' ', ins);
    } else m.textContent = t.hit;
    passage.append(t.pre, m, t.post);
  } else {
    passage.classList.add('whole');
    passage.textContent = a.chapter ? 'A note on the whole chapter' : `“${a.quote}” is no longer in the chapter`;
  }
  card.append(passage);

  const note = document.createElement('div'); note.className = 'pile-note';
  note.innerHTML = '<span class="who"></span><p></p>';
  note.querySelector('.who').textContent = [it.author, fmtDate(it.created), itemType(it) !== 'comment' && TYPE_LABEL[itemType(it)]].filter(Boolean).join(' · ');
  note.querySelector('p').textContent = it.text || (it.kind === 'suggestion' ? 'Suggested change' : '');
  card.append(note);

  if (it.replies?.length) {
    const th = document.createElement('div'); th.className = 'pile-thread';
    for (const rp of it.replies) {
      const p = document.createElement('p');
      const w = document.createElement('span'); w.className = 'who'; w.textContent = rp.author + ': ';
      p.append(w, rp.text); th.append(p);
    }
    card.append(th);
  }

  const status = pile.done.get(it.id);
  if (status) {
    const st = document.createElement('div'); st.className = 'pile-status';
    st.innerHTML = '<svg class="ic"><use href="#i-check"/></svg><span></span>';
    st.querySelector('span').textContent = DONE_LABEL[status] + (status === 'answered' ? '. Claude will make the change when you ask it to apply your answers.' : '');
    card.append(st);
  }

  const ta = document.createElement('textarea');
  ta.placeholder = it.kind === 'suggestion' ? 'Add a note (optional)' : 'Your answer. Claude will make the change.';
  ta.setAttribute('aria-label', 'Your answer');
  card.append(ta);

  const acts = document.createElement('div'); acts.className = 'pile-actions';
  const btn = (label, fn, cls) => {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = label;
    if (cls) b.className = cls;
    b.addEventListener('click', fn); acts.append(b); return b;
  };
  btn('Skip', () => pileMove(1), 'ghost');
  if (it.kind === 'suggestion') {
    btn('Reject', () => pileAct(x, 'rejected', ta.value));
    acts.append(Object.assign(document.createElement('span'), { className: 'spacer' }));
    btn('Accept', () => pileAct(x, 'accepted', ta.value), 'primary');
  } else {
    btn('Resolve, no change', () => pileAct(x, 'resolved', ta.value));
    acts.append(Object.assign(document.createElement('span'), { className: 'spacer' }));
    btn('Answer', () => ta.value.trim() ? pileAct(x, 'answered', ta.value) : ta.focus(), 'primary');
  }
  card.append(acts);
  ta.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      if (it.kind === 'suggestion') pileAct(x, 'accepted', ta.value);
      else if (ta.value.trim()) pileAct(x, 'answered', ta.value);
    }
  });
  if (!status) ta.focus({ preventScroll: true });
}

function drawPileDone(card) {
  const counts = {};
  for (const v of pile.done.values()) counts[v] = (counts[v] || 0) + 1;
  const skipped = pile.items.length - pile.done.size;
  const parts = Object.entries(counts).map(([k, n]) => `${n} ${DONE_LABEL[k].toLowerCase()}`);
  if (skipped) parts.push(`${skipped} skipped`);
  const box = document.createElement('div'); box.className = 'pile-done';
  const h = document.createElement('h3');
  h.textContent = pile.items.length ? 'That’s the whole pile' : 'Nothing left to review';
  box.append(h);
  if (parts.length) { const p = document.createElement('p'); p.textContent = parts.join(', ') + '.'; box.append(p); }
  if (counts.answered) {
    const p = document.createElement('p');
    p.textContent = 'Your answers are saved with each comment. Ask Claude to “apply my review answers” and it will make the changes for you to check.';
    box.append(p);
  }
  const row = document.createElement('div'); row.className = 'pile-actions';
  if (skipped) {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = `Go back to the ${skipped} skipped`;
    b.addEventListener('click', () => { pile.i = pile.items.findIndex(x => !pile.done.has(x.item.id)); drawPile(-1); });
    row.append(b);
  }
  const close = document.createElement('button'); close.type = 'button'; close.className = 'primary'; close.textContent = 'Back to editing';
  close.addEventListener('click', closePile);
  row.append(close);
  box.append(row);
  card.append(box);
}

function pileMove(dir) {
  const next = Math.max(0, Math.min(pile.items.length, pile.i + dir));
  if (next === pile.i) return;
  pile.i = next; drawPile(dir);
}

// after acting, go to the next item not yet handled (or the end)
function pileAdvance() {
  let j = pile.i + 1;
  while (j < pile.items.length && pile.done.has(pile.items[j].item.id)) j++;
  pile.i = j; drawPile(1);
}

async function pileAct(x, what, note) {
  const it = x.item, text = (note || '').trim();
  const post = body => api('/api/review', { method: 'POST', body: JSON.stringify({ name: x.file, id: it.id, ...body }) });
  try {
    if (what === 'accepted') {
      await flush();
      if (text) await post({ op: 'reply', text, author: 'Author' });
      await post({ op: 'accept' });
      if (state.file === x.file) await reloadFile();
    } else if (what === 'answered') {
      await post({ op: 'reply', text, author: 'Author' });
    } else {
      if (text) await post({ op: 'reply', text, author: 'Author' });
      await post({ op: 'status', status: what });
    }
    if (text && what !== 'answered') it.replies = [...(it.replies || []), { author: 'Author', text }];
    if (what === 'answered') it.replies = [...(it.replies || []), { author: 'Author', text }];
    pile.done.set(it.id, what);
    toast(DONE_LABEL[what]);
    pileAdvance();
  } catch (e) { toast(e.message); }
}

async function openInChapter(x) {
  $('pile').hidden = true;
  pile.returnTo = null;
  await openFile(x.file);
  await loadBook();
  selectItem(x.item.id, true);
}

$('pile-entry').addEventListener('click', openPile);
$('pile-open').addEventListener('click', openPile);
$('pile-close').addEventListener('click', closePile);
$('pile-prev').addEventListener('click', () => pileMove(-1));
$('pile-next').addEventListener('click', () => pileMove(1));
document.addEventListener('keydown', e => {
  if ($('pile').hidden || (e.target.closest('textarea, input') && e.target.value)) return;
  if (e.key === 'ArrowRight') { e.preventDefault(); pileMove(1); }
  if (e.key === 'ArrowLeft') { e.preventDefault(); pileMove(-1); }
});

function showReview(on) {
  $('review').hidden = !on;
  $('toggle-review').setAttribute('aria-pressed', on);
}
$('toggle-review').addEventListener('click', () => showReview($('review').hidden));
$('show-resolved').addEventListener('change', applyReview);

// pick up comments Claude adds while the chapter is open
setInterval(async () => {
  if (!state.file || document.hidden) return;
  const typing = state.dirty.size || state.timer;
  if (typing) return;
  if (await loadReview(false)) {
    applyReview();
    if (state.review.items.some(it => it.status === 'open')) showReview(true);
  }
}, 5000);

// ---------- conflicts ----------
function showConflict(r) {
  state.conflict = true;
  setSaveState('Not saved');
  const b = $('banner');
  b.hidden = false;
  b.innerHTML = '';
  const msg = document.createElement('span');
  msg.textContent = 'This chapter was changed outside the studio while you were editing.';
  const load = document.createElement('button');
  load.textContent = 'Load the version on disk';
  load.addEventListener('click', () => openFile(state.file));
  const keep = document.createElement('button');
  keep.textContent = 'Keep my version';
  keep.addEventListener('click', () => { state.hash = r.hash; state.conflict = false; hideBanner(); state.text = r.text; save(); });
  b.append(msg, load, keep);
}
function hideBanner() { $('banner').hidden = true; }

window.addEventListener('focus', async () => {
  if (!state.file || state.dirty.size || state.timer || state.conflict) return;
  const r = await api('/api/file?name=' + encodeURIComponent(state.file)).catch(() => null);
  if (r && r.hash !== state.hash) {
    state.text = r.text; state.hash = r.hash; state.tree = parseBlocks(r.text); render();
    setSaveState('Reloaded changes made outside the studio');
  }
  refreshSidebar();
});
window.addEventListener('beforeunload', e => { if (state.dirty.size || state.timer) { save(); e.preventDefault(); } });

// ---------- drawer: history, save version, build ----------
function openDrawer(view, title) {
  const d = $('drawer');
  d.style.top = $('toolbar').getBoundingClientRect().bottom + 'px';
  d.hidden = false; d.dataset.view = view;
  $('drawer-title').textContent = title;
  $('drawer-body').innerHTML = '';
  return $('drawer-body');
}
$('drawer-close').addEventListener('click', () => { $('drawer').hidden = true; });

async function showHistory(head) {
  const body = openDrawer('history-chapter', 'History');
  if (head) body.append(head);
  const { versions } = await api('/api/history?name=' + encodeURIComponent(state.file));
  if (!versions.length) { body.append('No saved versions yet.'); return; }
  const intro = document.createElement('p');
  intro.className = 'muted';
  intro.textContent = 'Every saved version of this chapter. Pick one to see what changed.';
  const seg = document.createElement('div');
  seg.className = 'seg';
  seg.innerHTML = '<button type="button" data-mode="in" aria-pressed="true">Changes in that version</button><button type="button" data-mode="since" aria-pressed="false">Changes since then</button>';
  const list = document.createElement('ul');
  list.className = 'versions';
  const diff = document.createElement('div');
  diff.className = 'diff';
  let mode = 'in', current = null;
  const show = async () => {
    if (!current) return;
    diff.textContent = 'Loading…';
    const r = await api(`/api/diff?name=${encodeURIComponent(state.file)}&rev=${current}&mode=${mode}`);
    renderDiff(diff, r.diff);
  };
  seg.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    mode = b.dataset.mode;
    seg.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b));
    show();
  });
  versions.forEach(v => {
    const li = document.createElement('li');
    const b = document.createElement('button');
    b.type = 'button'; b.setAttribute('aria-pressed', 'false');
    b.innerHTML = '<span class="date"></span><span class="subj"></span>';
    b.querySelector('.date').textContent = v.date;
    b.querySelector('.subj').textContent = v.subject;
    b.addEventListener('click', () => {
      list.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b));
      current = v.rev; show();
    });
    li.append(b); list.append(li);
  });
  body.append(intro, seg, list, diff);
}

function renderDiff(box, porcelain) {
  box.innerHTML = '';
  if (!porcelain.trim()) { box.textContent = 'No changes to the text in this chapter.'; return; }
  // porcelain: one paragraph per "line", made of ' ' / '-' / '+' segments and ended by '~'
  const clean = s => s.replace(/\s*\{[^{}]*\}\s*$/, '').replace(/\[\^[^\]]+\]/g, '').replace(/\\(.)/g, '$1');
  const lines = [];
  let segs = [];
  for (const raw of porcelain.split('\n')) {
    if (/^(diff |index |--- |\+\+\+ |new file|deleted file|@@)/.test(raw)) continue;
    if (raw[0] === '~') { lines.push(segs); segs = []; continue; }
    if (raw) segs.push([raw[0], clean(raw.slice(1))]);
  }
  if (segs.length) lines.push(segs);
  const changed = lines.filter(l => l.some(([t]) => t !== ' '));
  if (!changed.length) { box.textContent = 'No changes to the text in this chapter.'; return; }
  const TRIM = 160;
  for (const l of changed) {
    const row = document.createElement('div');
    row.className = 'hunk';
    l.forEach(([t, s], k) => {
      if (t === ' ') {
        let text = s;
        if (text.length > TRIM * 2) {
          if (k === 0) text = '…' + text.slice(-TRIM);
          else if (k === l.length - 1) text = text.slice(0, TRIM) + '…';
          else text = text.slice(0, TRIM) + ' … ' + text.slice(-TRIM);
        }
        row.append(document.createTextNode(text));
      } else {
        const el = document.createElement(t === '-' ? 'del' : 'ins');
        el.textContent = s;
        row.append(el);
      }
    });
    box.append(row);
  }
}

async function showCommit() {
  await flush();
  await loadBook();
  const body = openDrawer('commit', 'Save a version');
  const changed = state.book.changed;
  const intro = document.createElement('p');
  if (!changed.length) {
    intro.textContent = 'Nothing has changed since the last saved version.';
    const last = document.createElement('p'); last.className = 'muted'; last.textContent = 'Last version: ' + state.book.last;
    body.append(intro, last); return;
  }
  intro.textContent = 'Your edits are already saved to the files. Saving a version records them in the book’s history so you can compare or undo them later.';
  const ul = document.createElement('ul');
  ul.className = 'changed-list';
  for (const f of changed) {
    const c = state.book.chapters.find(x => x.file === f);
    const li = document.createElement('li');
    li.textContent = c ? (c.number && !c.part ? `${c.number}. ` : '') + c.title : f;
    ul.append(li);
  }
  const label = document.createElement('label');
  label.htmlFor = 'commit-msg'; label.textContent = 'What changed?';
  const ta = document.createElement('textarea');
  ta.id = 'commit-msg'; ta.placeholder = 'Rewrote the opening of Chapter 6';
  const btn = document.createElement('button');
  btn.className = 'primary'; btn.textContent = 'Save version';
  const out = document.createElement('p'); out.className = 'muted';
  btn.addEventListener('click', async () => {
    try {
      const r = await api('/api/commit', { method: 'POST', body: JSON.stringify({ message: ta.value }) });
      out.textContent = 'Saved: ' + r.last;
      ta.value = '';
      await loadBook();
    } catch (e) { out.textContent = e.message; }
  });
  body.append(intro, ul, label, ta, btn, out);
  ta.focus();
}

$('open-history').addEventListener('click', () => tools.timeline.show());

// ---------- preview: the built ebook, paginated like an e-reader ----------
const DEVICES = { phone: [360, 640], kindle: [420, 560], tablet: [600, 800] };
const THEMES = { light: ['#ffffff', '#1a1a1a'], sepia: ['#f4ecd8', '#4a3b2a'], dark: ['#121212', '#d9d9d9'] };
const pv = { info: null, href: null, page: 0, pages: 1, size: 100, theme: 'light', device: 'kindle', goLast: false };
const GAP = 48;

function pvStatus(t) { $('pv-status').textContent = t; }

async function openPreview() {
  await flush();
  $('preview').hidden = false;
  pvStatus('Checking the ebook…');
  pv.info = await api('/api/preview');
  if (!pv.info.built || pv.info.stale) await rebuildPreview();
  else pvStatus('');
  $('pv-mode').querySelector('[data-mode="print"]').hidden = !pv.info.print;
  fillChapters();
  showChapterPreview(pv.info.map[state.file] || pv.info.spine[0].href);
}

async function rebuildPreview() {
  pvStatus('Building the ebook…');
  const r = await api('/api/build', { method: 'POST', body: '{}' });
  pv.info = await api('/api/preview');
  pvStatus(r.ok ? 'Built from your latest edits' : 'The build failed. Open Build for details.');
}

function fillChapters() {
  const sel = $('pv-chapter');
  sel.innerHTML = '';
  pv.info.spine.forEach(s => {
    const o = document.createElement('option');
    o.value = s.href; o.textContent = s.title || s.href.split('/').pop();
    sel.append(o);
  });
}

function showChapterPreview(href, last = false) {
  pv.href = href; pv.goLast = last;
  $('pv-chapter').value = href;
  const [w, h] = DEVICES[pv.device];
  const f = $('pv-frame');
  const margin = pv.device === 'phone' ? 20 : 28;
  f.style.width = w + 'px'; f.style.height = h + 'px';
  f.dataset.margin = margin;
  $('pv-frame-wrap').className = 'pv-device ' + pv.device;
  f.src = '/preview/' + href + '?t=' + Date.now();
}

$('pv-frame').addEventListener('load', () => layoutPreview(true));

function layoutPreview(fresh) {
  const f = $('pv-frame');
  const doc = f.contentDocument;
  if (!doc || !doc.body) return;
  const [w, h] = DEVICES[pv.device];
  const m = +f.dataset.margin;
  const [bg, fg] = THEMES[pv.theme];
  let st = doc.getElementById('pv-style');
  if (!st) { st = doc.createElement('style'); st.id = 'pv-style'; doc.head.append(st); }
  st.textContent = `
    html { height: ${h}px; overflow: hidden; background: ${bg}; }
    body { margin: 0; padding: ${m}px ${m}px; box-sizing: border-box; height: ${h}px; color: ${fg}; background: ${bg};
      column-width: ${w - 2 * m}px; column-gap: ${GAP + 2 * m}px; column-fill: auto; font-size: ${pv.size}%; }
    img { max-width: 100%; max-height: ${h - 2 * m}px; }
    a { color: inherit; }`;
  const step = w + GAP;
  const total = doc.documentElement.scrollWidth;
  pv.pages = Math.max(1, Math.round(total / step));
  if (fresh) pv.page = pv.goLast ? pv.pages - 1 : 0;
  pv.page = Math.min(pv.page, pv.pages - 1);
  doc.documentElement.scrollLeft = pv.page * step;
  $('pv-page').textContent = `Page ${pv.page + 1} of ${pv.pages} in this chapter`;
}

function turn(dir) {
  const i = pv.info.spine.findIndex(s => s.href === pv.href);
  if (dir > 0 && pv.page < pv.pages - 1) { pv.page++; layoutPreview(false); return; }
  if (dir < 0 && pv.page > 0) { pv.page--; layoutPreview(false); return; }
  const next = pv.info.spine[i + dir];
  if (next) showChapterPreview(next.href, dir < 0);
}

$('pv-next').addEventListener('click', () => turn(1));
$('pv-prev').addEventListener('click', () => turn(-1));
$('pv-chapter').addEventListener('change', e => showChapterPreview(e.target.value));
$('pv-device').addEventListener('change', e => { pv.device = e.target.value; showChapterPreview(pv.href); });
$('pv-theme').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  pv.theme = b.dataset.theme;
  $('pv-theme').querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b));
  layoutPreview(false);
});
$('pv-bigger').addEventListener('click', () => { pv.size = Math.min(180, pv.size + 10); layoutPreview(false); });
$('pv-smaller').addEventListener('click', () => { pv.size = Math.max(70, pv.size - 10); layoutPreview(false); });
$('pv-rebuild').addEventListener('click', async () => {
  if (!$('pv-print').hidden) return buildPrint();
  await rebuildPreview(); showChapterPreview(pv.href);
});
$('pv-close').addEventListener('click', () => { $('preview').hidden = true; });
$('open-preview').addEventListener('click', openPreview);
document.addEventListener('keydown', e => {
  if ($('preview').hidden) return;
  const printing = !$('pv-print').hidden;
  if (e.target.closest && e.target.closest('input')) return;
  if (e.key === 'ArrowRight') printing ? turnSpread(1) : turn(1);
  if (e.key === 'ArrowLeft') printing ? turnSpread(-1) : turn(-1);
  if (e.key === 'Escape') $('preview').hidden = true;
});

$('pv-mode').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  $('pv-mode').querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b));
  const print = b.dataset.mode === 'print';
  $('pv-ebook').hidden = print; $('pv-print').hidden = !print;
  document.querySelector('.pv-ebook-tools').hidden = print;
  if (print) showPrint();
});

// ---------- print preview: the paperback as an open book ----------
const book = { count: 0, version: '', spread: 0 };

async function showPrint() {
  const box = $('pv-print');
  box.innerHTML = '';
  const hasPdf = (pv.info.pdfs || []).length > 0;
  if (!hasPdf) {
    const d = document.createElement('div'); d.className = 'pv-print-empty';
    d.innerHTML = '<p>No print PDF yet. Rebuild makes one from your latest edits.</p>';
    box.append(d);
    return;
  }
  pvStatus('Laying out the pages…');
  const r = await api('/api/print-pages');
  book.count = r.count; book.version = r.version;
  pvStatus('');
  box.innerHTML = `
    <div class="bk-wrap">
      <button type="button" class="pv-turn" id="bk-prev" aria-label="Previous pages">‹</button>
      <div class="bk" id="bk"><div class="bk-page left" id="bk-left"></div><div class="bk-page right" id="bk-right"></div></div>
      <button type="button" class="pv-turn" id="bk-next" aria-label="Next pages">›</button>
    </div>
    <div class="bk-bar">
      <span id="bk-label" class="muted"></span>
      <label class="muted">Go to page <input type="number" id="bk-go" min="1" max="${book.count}" inputmode="numeric"></label>
      <button type="button" id="bk-open">Open the PDF</button>
    </div>`;
  $('bk-prev').addEventListener('click', () => turnSpread(-1));
  $('bk-next').addEventListener('click', () => turnSpread(1));
  $('bk-open').addEventListener('click', () => api('/api/open-pdf', { method: 'POST', body: '{}' }));
  $('bk-go').addEventListener('change', e => {
    const n = Math.max(1, Math.min(book.count, +e.target.value || 1));
    book.spread = Math.floor(n / 2);
    drawSpread();
  });
  window.addEventListener('resize', sizeBook);
  sizeBook();
  drawSpread();
}

function sizeBook() {
  const bk = $('bk'); if (!bk) return;
  const stage = $('pv-print').getBoundingClientRect();
  const h = Math.max(300, Math.min(stage.height - 90, (stage.width - 160) / 2 / 0.625));
  bk.style.setProperty('--pg-h', h + 'px');
  bk.style.setProperty('--pg-w', (h * 0.625) + 'px');
}

function pageImg(n) {
  const img = document.createElement('img');
  img.src = `/build/print-pages/page-${String(n).padStart(3, '0')}.png?v=${book.version}`;
  img.alt = `Page ${n}`;
  return img;
}

function drawSpread() {
  const maxSpread = Math.floor(book.count / 2);
  book.spread = Math.max(0, Math.min(maxSpread, book.spread));
  const left = book.spread === 0 ? null : 2 * book.spread;
  const right = 2 * book.spread + 1 <= book.count ? 2 * book.spread + 1 : null;
  for (const [id, n] of [['bk-left', left], ['bk-right', right]]) {
    const el = $(id);
    el.innerHTML = '';
    el.classList.toggle('blank', !n);
    if (n) el.append(pageImg(n));
  }
  const shown = [left, right].filter(Boolean);
  $('bk-label').textContent = shown.length > 1 ? `Pages ${shown[0]}–${shown[1]} of ${book.count}` : `Page ${shown[0]} of ${book.count}`;
  [2 * book.spread + 2, 2 * book.spread + 3].forEach(n => { if (n <= book.count) pageImg(n); }); // preload
}

function turnSpread(dir) {
  const before = book.spread;
  book.spread += dir; drawSpread();
  const bk = $('bk');
  if (bk && book.spread !== before) { bk.classList.remove('turn-next', 'turn-prev'); void bk.offsetWidth; bk.classList.add(dir > 0 ? 'turn-next' : 'turn-prev'); }
}

async function buildPrint() {
  pvStatus('Building the print PDF… this takes a little longer');
  try {
    const r = await api('/api/build-print', { method: 'POST', body: '{}' });
    pv.info.pdfs = r.pdfs;
    pvStatus(r.ok ? 'Print PDF built' : 'The print build failed');
  } catch (e) { pvStatus(e.message); }
  showPrint();
}
$('open-commit').addEventListener('click', showCommit);
$('open-publish').addEventListener('click', () => tools.publish.show());
$('open-find').addEventListener('click', () => tools.find.show());

function toggleFocus() { document.body.classList.toggle('focus'); }
$('focus-toggle').addEventListener('click', toggleFocus);

function clearDrop() {
  document.querySelectorAll('#chapters .drop-before, #chapters .drop-after').forEach(x => x.classList.remove('drop-before', 'drop-after'));
}

async function structureChange(url, body, open) {
  await flush();
  try {
    const r = await api(url, { method: 'POST', body: JSON.stringify(body) });
    await loadBook();
    const target = open || r.file || state.file;
    const still = state.book.chapters.some(c => c.file === target) ? target : state.book.chapters[0].file;
    state.file = null;           // force a fresh read, since headings may have changed
    await openFile(still);
    return r;
  } catch (e) { setSaveState(e.message); }
}

let TYPES = null;
async function loadTypes() { if (!TYPES) TYPES = (await api('/api/types')).types; return TYPES; }

const TYPE_DESC = {
  'title-page': 'Title, subtitle, author and logo', 'copyright': 'ISBNs, credits and rights', 'dedication': 'A line for the people it’s for',
  'epigraph': 'An opening quote for the whole book', 'contents': 'Built from your headings', 'foreword': 'An opening written by someone else',
  'preface': 'How the book came to be', 'introduction': 'The opening, without a number', 'prologue': 'A scene before chapter 1',
  'part': 'Groups the chapters after it', 'part-epigraph': 'Quotes that open a part', 'chapter': 'Numbered for you',
  'section': 'Like a chapter, without a number', 'epilogue': 'A closing scene or story', 'afterword': 'A note after the book ends',
  'acknowledgments': 'Thank the people who helped', 'appendix': 'Extra material and tools', 'about-author': 'Your bio and photo',
  'also-by': 'Your other books', 'notes': 'Source notes, gathered for you',
};
const SINGLE = new Set(['title-page', 'copyright', 'dedication', 'contents', 'notes', 'about-author', 'also-by']);
let addChoice = null, addNameTouched = false;

async function openAddDialog(after) {
  await flush();
  const types = await loadTypes();
  const present = new Set(state.book.chapters.map(c => c.type));
  const cols = $('add-cols');
  cols.innerHTML = '';
  for (const [group, label] of [['front', 'Front matter'], ['body', 'Body'], ['back', 'Back matter']]) {
    const col = document.createElement('div');
    col.className = 'add-col';
    col.innerHTML = `<h3>${label}</h3><div class="opts"></div>`;
    for (const t of types.filter(x => x.group === group)) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'opt'; b.dataset.type = t.type;
      b.innerHTML = '<span class="name"></span><span class="desc"></span>';
      b.querySelector('.name').textContent = t.label;
      b.disabled = SINGLE.has(t.type) && present.has(t.type);
      b.querySelector('.desc').textContent = b.disabled ? 'In the book' : TYPE_DESC[t.type] || '';
      if (b.disabled) b.title = 'The book already has one';
      b.addEventListener('click', () => chooseType(t));
      b.addEventListener('dblclick', () => { chooseType(t); $('add-form').requestSubmit(); });
      col.querySelector('.opts').append(b);
    }
    cols.append(col);
  }
  const sel = $('add-after');
  sel.innerHTML = '';
  for (const c of state.book.chapters) {
    const o = document.createElement('option');
    o.value = c.file;
    o.textContent = (c.part ? `Part ${c.number}: ` : c.number ? `${c.number}. ` : '') + c.title;
    sel.append(o);
  }
  sel.value = after || state.file;
  addNameTouched = false;
  chooseType(types.find(t => t.type === 'chapter'));
  $('add-dialog').showModal();
  $('add-name').focus();
  $('add-name').select();
}

function chooseType(t) {
  addChoice = t;
  document.querySelectorAll('#add-cols .opt').forEach(b => b.setAttribute('aria-pressed', b.dataset.type === t.type));
  if (!addNameTouched) $('add-name').value = t.title;
  $('add-go').textContent = `Add ${t.label.replace(/ \(.*\)/, '').toLowerCase()}`;
}
$('add-name').addEventListener('input', () => { addNameTouched = true; });
$('add-cancel').addEventListener('click', () => $('add-dialog').close());
$('add-form').addEventListener('submit', async e => {
  e.preventDefault();
  if (!addChoice) return;
  const after = $('add-after').value;
  const info = state.book.chapters.find(c => c.file === after);
  $('add-dialog').close();
  const r = await structureChange('/api/structure/new', {
    type: addChoice.type, title: $('add-name').value.trim() || addChoice.title, after,
    inPart: !!info && (info.level === 2 || info.part),
  });
  if (r && r.file) { flashItem(r.file); toast(`Added “${$('add-name').value.trim() || addChoice.title}”`); }
});
$('new-section').addEventListener('click', () => openAddDialog());

function openSectionMenu(btn, c) {
  btn.setAttribute('aria-expanded', 'true');
  openPop(btn.getBoundingClientRect(), p => {
    const item = (label, fn, cls) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = label;
      if (cls) b.className = cls;
      b.addEventListener('click', fn);
      p.append(b); return b;
    };
    item('Section settings', async () => { closePop(); if (c.file !== state.file) await openFile(c.file); showSection(); });
    item('Add a section after this', () => { closePop(); openAddDialog(c.file); });
    p.append(document.createElement('hr'));
    const del = item('Delete…', async () => {
      if (!del.dataset.armed) { del.dataset.armed = '1'; del.textContent = `Delete “${c.title}”?`; return; }
      closePop();
      const files = state.book.chapters.map(x => x.file);
      const next = files[files.indexOf(c.file) + 1] || files[files.indexOf(c.file) - 1];
      await structureChange('/api/structure/delete', { file: c.file }, c.file === state.file ? next : state.file);
      toast(`Deleted “${c.title}”`);
    }, 'danger-item');
  }, { menu: true, onClose: () => btn.setAttribute('aria-expanded', 'false') });
}

async function showSection() {
  await flush();
  await loadBook();
  const c = state.book.chapters.find(x => x.file === state.file);
  if (!c) return;
  const types = await loadTypes();
  const body = openDrawer('section', 'Section settings');
  const form = document.createElement('div');
  form.className = 'form';
  const field = (label, el) => { const l = document.createElement('label'); l.append(label, el); form.append(l); return el; };
  const check = (label, on) => {
    const l = document.createElement('label'); l.className = 'check';
    const i = document.createElement('input'); i.type = 'checkbox'; i.checked = on;
    l.append(i, label); form.append(l); return i;
  };
  const title = field('Title', Object.assign(document.createElement('input'), { type: 'text', value: c.title }));
  const sub = field('Subtitle', Object.assign(document.createElement('input'), { type: 'text', value: c.subtitle || '', placeholder: 'None' }));
  const kind = document.createElement('select');
  for (const t of types) { const o = document.createElement('option'); o.value = t.type; o.textContent = t.label; kind.append(o); }
  kind.value = c.type;
  field('Type', kind);
  const ed = document.createElement('select');
  for (const [v, l] of [['both', 'Ebook and print'], ['ebook', 'Ebook only'], ['print', 'Print only']]) {
    const o = document.createElement('option'); o.value = v; o.textContent = l; ed.append(o);
  }
  ed.value = c.editions || 'both';
  field('Include in', ed);
  const shown = check('Show the title in the book', !c.hidden);
  const listed = check('List it in the contents', c.listed);
  let numbered = null, inPart = null;
  if (c.type === 'chapter') numbered = check('Number this chapter', c.numbered);
  if (c.type === 'section') inPart = check('Keep it inside the part above it', c.level === 2);
  const note = document.createElement('p');
  note.className = 'muted';
  note.textContent = 'Chapters and parts renumber themselves when you move them. Drag sections in the list to reorder.';
  const row = document.createElement('div'); row.className = 'row';
  const save = document.createElement('button'); save.className = 'primary'; save.textContent = 'Save changes';
  row.append(save);
  const zone = document.createElement('div'); zone.className = 'danger-zone';
  const del = document.createElement('button'); del.className = 'danger'; del.textContent = 'Delete this section';
  const dnote = document.createElement('p'); dnote.className = 'muted'; dnote.style.margin = '0';
  dnote.textContent = 'Removes it from the book. If it was in a saved version, you can get it back from History.';
  zone.append(del, dnote);
  form.append(note, row, zone);
  body.append(form);
  save.addEventListener('click', async () => {
    await structureChange('/api/structure/settings', {
      file: c.file, title: title.value, subtitle: sub.value, type: kind.value !== c.type ? kind.value : null,
      editions: ed.value, hidden: !shown.checked, listed: listed.checked, numbered: numbered ? numbered.checked : null, inPart: inPart ? inPart.checked : null,
    });
    toast('Section updated');
    showSection();
  });
  del.addEventListener('click', async () => {
    if (del.dataset.armed) {
      const files = state.book.chapters.map(x => x.file);
      const next = files[files.indexOf(c.file) + 1] || files[files.indexOf(c.file) - 1];
      await structureChange('/api/structure/delete', { file: c.file }, next);
      $('drawer').hidden = true;
      setSaveState(`Deleted “${c.title}”. It stays in history until you save a version.`);
      return;
    }
    del.dataset.armed = '1';
    del.textContent = `Click again to delete “${c.title}”`;
  });
}
$('open-section').addEventListener('click', showSection);

// ---------- production tools: house style, find, history, publish ----------
const tools = {};

// open a chapter and show a passage in it, found by its words
async function goTo(file, quote, prefix = '', suffix = '', hint) {
  if (file !== state.file) { await openFile(file); await loadBook(); }
  const leaves = [...page.querySelectorAll('.leaf')];
  const texts = leaves.map(readerText);
  let at = quote ? locate(texts, quote, prefix, suffix, hint) : null;
  if (!at && quote) {   // a printed line can differ from the text (hyphens); fall back to its first words
    const words = quote.replace(/[\u00ad-]\s*$/, '').split(/\s+/).slice(0, 5).join(' ');
    at = words ? locate(texts, words, '', '', hint) : null;
    if (at) quote = words;
  }
  if (!at) { toast('Couldn’t find that passage in the chapter.'); return; }
  page.querySelectorAll('mark.hit').forEach(m => m.replaceWith(...m.childNodes));
  const marks = highlight(leaves[at.li], at.at, at.at + quote.length, () => { const m = document.createElement('mark'); m.className = 'hit'; return m; });
  marks[0]?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  setTimeout(() => { page.querySelectorAll('mark.hit').forEach(m => m.replaceWith(...m.childNodes)); leaves[at.li]?.normalize(); }, 2600);
}

const titleOf = file => {
  const c = state.book?.chapters.find(x => x.file === file);
  return c ? (c.number && !c.part ? `${c.number}. ` : '') + c.title : (file || '').replace(/\.md$/, '');
};

async function afterServerEdit() {
  if (state.file) await reloadFile();
  await loadBook();
}

async function openPreviewIn(mode) {
  await openPreview();
  if (mode === 'print') $('pv-mode').querySelector('[data-mode="print"]')?.click();
}

const ctx = { $, state, api, page, highlight, readerText, locate, openPop, closePop, toast, flush, reloadFile, openFile, loadBook,
  openDrawer, renderDiff, showCommit, openPile, goTo, titleOf, afterServerEdit, openPreview: openPreviewIn,
  showChapterHistory: head => showHistory(head) };
tools.style = setupHouseStyle(ctx);
tools.find = setupFind(ctx);
tools.timeline = setupTimeline(ctx);
tools.publish = setupPublish(ctx);
tools.design = setupDesign(ctx);

// ---------- start ----------
(async () => {
  await loadBook();
  tools.design.load().catch(() => { /* titles keep the studio's own look */ });
  try { state.pictures = (await api('/api/pictures')).pictures; } catch { /* the notes under pictures are optional */ }
  const first = location.hash.slice(1) || state.book.chapters.find(c => c.file.startsWith('introduction'))?.file || state.book.chapters[0].file;
  await openFile(first);
})();
