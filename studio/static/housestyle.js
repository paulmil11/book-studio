// House style as you type, and the style checks on the page.
//
// Typing: straight quotes become curly, "..." becomes …, and a hyphen or two
// between spaces becomes a spaced en dash. The checks come from the server
// (studio/production.py, the same rules the Publish page counts) and show as
// a dotted underline; click one to fix it or mark it fine.

export function setupHouseStyle(ctx) {
  const { $, state, api, page, highlight, readerText, locate, openPop, closePop, toast, flush, reloadFile } = ctx;
  let flags = [];
  let timer = null;

  // ---- as you type ----
  const leafOf = n => (n?.nodeType === 1 ? n : n?.parentElement)?.closest?.('#page [contenteditable="true"]');
  const before = () => {
    const sel = getSelection();
    if (!sel.rangeCount) return '';
    const r = sel.getRangeAt(0), el = leafOf(r.startContainer);
    if (!el) return '';
    const pre = document.createRange();
    pre.setStart(el, 0); pre.setEnd(r.startContainer, r.startOffset);
    return pre.toString();
  };
  const replaceBack = (n, text) => {
    const sel = getSelection();
    for (let i = 0; i < n; i++) sel.modify('extend', 'backward', 'character');
    document.execCommand('insertText', false, text);
  };

  page.addEventListener('beforeinput', e => {
    if (e.inputType !== 'insertText' || !leafOf(e.target) || !getSelection().isCollapsed) return;
    if (e.data !== '"' && e.data !== "'") return;
    const prev = before().slice(-1);
    const opening = !prev || /[\s([{—–\-/‘“]/.test(prev);
    e.preventDefault();
    if (e.data === '"') document.execCommand('insertText', false, opening ? '“' : '”');
    else document.execCommand('insertText', false, opening ? '‘' : '’');
  });
  page.addEventListener('input', e => {
    if (e.inputType !== 'insertText' || !leafOf(e.target)) return;
    const t = before();
    if (e.data === '.' && /(^|[^.])\.\.\.$/.test(t)) replaceBack(3, '…');
    else if (e.data === ' ' && / --? $/.test(t)) replaceBack(t.endsWith(' -- ') ? 4 : 3, ' – ');
    else if (e.data === '-' && /\S--$/.test(t)) replaceBack(2, ' – ');
  });

  // ---- checks on the page ----
  async function refresh() {
    if (!state.file) return;
    const name = state.file;
    const r = await api('/api/style?name=' + encodeURIComponent(name)).catch(() => null);
    if (!r || name !== state.file) return;
    flags = r.flags;
    draw();
  }
  function later() { clearTimeout(timer); timer = setTimeout(refresh, 900); }

  function clear() {
    page.querySelectorAll('mark.hs').forEach(m => m.replaceWith(...m.childNodes));
  }

  function draw() {
    clear();
    const leaves = [...page.querySelectorAll('.leaf')];
    const texts = leaves.map(readerText);
    for (const f of flags) {
      const at = locate(texts, f.quote, f.prefix.slice(-24), f.suffix.slice(0, 24), f.hint);
      if (!at) continue;
      const end = at.at + f.quote.length;
      const make = () => {
        const m = document.createElement('mark');
        m.className = 'hs ' + f.severity; m.dataset.flag = f.id; m.title = f.label;
        return m;
      };
      // a lone space can't be underlined usefully; mark the character after it too
      highlight(leaves[at.li], at.at, f.quote.trim() ? end : end + 1, make);
    }
    page.querySelectorAll('.leaf').forEach(l => l.normalize());
  }

  page.addEventListener('click', e => {
    const m = e.target.closest('mark.hs');
    if (!m || !getSelection().isCollapsed) return;
    const f = flags.find(x => x.id === m.dataset.flag);
    if (!f) return;
    openPop(m.getBoundingClientRect(), p => {
      p.classList.add('hs-pop');
      const label = document.createElement('div'); label.className = 'hs-label'; label.textContent = f.label;
      const change = document.createElement('div'); change.className = 'hs-change';
      const show = s => (s.trim() ? s : '(space)');
      change.innerHTML = '<del></del> → <ins></ins>';
      change.querySelector('del').textContent = show(f.quote);
      change.querySelector('ins').textContent = show(f.replacement);
      const row = document.createElement('div'); row.className = 'row';
      const fine = document.createElement('button'); fine.type = 'button'; fine.textContent = 'Fine as is';
      const fix = document.createElement('button'); fix.type = 'button'; fix.className = 'primary'; fix.textContent = 'Fix';
      fine.addEventListener('click', async () => {
        closePop();
        await api('/api/style', { method: 'POST', body: JSON.stringify({ op: 'ignore', id: f.id }) });
        flags = flags.filter(x => x.id !== f.id); draw();
      });
      fix.addEventListener('click', async () => {
        closePop();
        await flush();
        try {
          const r = await api('/api/style', { method: 'POST', body: JSON.stringify({ op: 'fix', name: state.file, ids: [f.id] }) });
          if (!r.fixed) toast('That one needs a hand edit.');
          await reloadFile();
        } catch (err) { toast(err.message); }
      });
      row.append(fine, fix);
      p.append(label, change, row);
    });
  });

  return { refresh, later, draw, clear, count: () => flags.length };
}
