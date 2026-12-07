// Design: how the book looks, in the ebook, the print book and here.
//
// The settings live in the design block of book.yaml (scripts/design.py).
// Titles, chapter numbers, first lines and scene breaks change on the page as
// you choose; the print body font and page size show in the next paperback
// build (Publish, step 3).

const WORDS = 'Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen'.split(' ');
const TENS = 'Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety'.split(' ');
const word = n => n < 20 ? WORDS[n] : TENS[Math.floor(n / 10) - 2] + (n % 10 ? '-' + WORDS[n % 10].toLowerCase() : '');

export function numberLabel(n, style) {
  const k = parseInt(n, 10);
  if (!k || isNaN(k)) return String(n);
  if (style === 'word') return word(k);
  if (style === 'chapter-numeral') return `Chapter ${k}`;
  if (style === 'chapter-word') return `Chapter ${word(k)}`;
  return String(k);
}

export function setupDesign(ctx) {
  const { $, state, api, page, openDrawer, toast } = ctx;
  let d = { settings: { 'title-font': 'Cormorant', 'title-case': 'capitals' }, options: {}, families: {}, bodyFonts: [] };

  const normalize = r => r;

  function titleLook(el, s) {
    el.style.setProperty('--title-font', `"${s['title-font']}", var(--display)`);
    el.style.setProperty('--title-transform', s['title-case'] === 'capitals' ? 'uppercase' : 'none');
    el.style.setProperty('--title-caps', s['title-case'] === 'small-caps' ? 'small-caps' : 'normal');
    el.style.setProperty('--title-track', s['title-case'] === 'as-written' ? '0' : '1');
  }

  function fontFaces() {
    let css = '';
    for (const [family, faces] of Object.entries(d.families)) {
      for (const f of faces) {
        css += `@font-face { font-family: "${family}"; font-weight: ${f.weight}; font-style: ${f.style}; src: url("/fonts/${encodeURIComponent(f.file)}"); }\n`;
      }
    }
    let style = $('title-fonts');
    if (!style) { style = document.createElement('style'); style.id = 'title-fonts'; document.head.append(style); }
    style.textContent = css;
  }

  function apply() {
    const s = d.settings;
    titleLook(document.documentElement, s);
    document.body.dataset.firstLine = s['first-line'] || 'plain';
    document.body.dataset.sceneBreak = s['scene-break'] || 'ornament';
    decorate();
  }

  // after each render: chapter number labels in the chosen style, and the
  // chapter's opening paragraph marked for its first-line style
  function decorate() {
    const s = d.settings;
    const h = page.querySelector('h2.chapter, h1.chapter');
    if (h) {
      const lab = h.querySelector('.label');
      if (lab) {
        lab.dataset.n = lab.dataset.n || lab.textContent;
        lab.textContent = numberLabel(lab.dataset.n, s['chapter-number']);
      }
    }
    page.querySelectorAll('.opening').forEach(p => p.classList.remove('opening'));
    if (h) {
      const first = [...page.children].find(el => el.tagName === 'P' && !el.classList.contains('figure')
        && (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING));
      first?.classList.add('opening');
    }
  }

  async function load() {
    d = normalize(await api('/api/design'));
    fontFaces();
    apply();
  }

  async function choose(changes) {
    const before = d.settings;
    d.settings = { ...d.settings, ...changes };
    apply(); draw();
    try {
      d = normalize(await api('/api/design', { method: 'POST', body: JSON.stringify({ changes }) }));
      apply(); draw();
    } catch (e) {
      d.settings = before; apply(); draw();
      toast(e.message);
    }
  }

  let drawer = null;
  function show() {
    drawer = openDrawer('design', 'Design');
    draw();
  }

  function draw() {
    if (!drawer || $('drawer').hidden || $('drawer').dataset.view !== 'design') return;
    const s = d.settings;
    drawer.innerHTML = '';
    const chapter = state.book?.chapters.find(c => c.file === state.file && c.type === 'chapter')
      || state.book?.chapters.find(c => c.type === 'chapter');
    const title = chapter?.title || state.book?.title || 'Book Title';
    const num = chapter?.number || '1';

    const section = (name, note) => {
      const sec = document.createElement('section'); sec.className = 'dz';
      const h = document.createElement('h3'); h.textContent = name; sec.append(h);
      if (note) { const p = document.createElement('p'); p.className = 'muted dz-note'; p.textContent = note; sec.append(p); }
      drawer.append(sec);
      return sec;
    };
    const group = (sec, label, key, opts, render, cols) => {
      if (!opts?.length) return;
      const g = document.createElement('div'); g.className = 'design-group';
      const l = document.createElement('div'); l.className = 'lbl'; l.textContent = label;
      const list = document.createElement('div'); list.className = 'opts'; if (cols) list.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
      for (const o of opts) {
        const b = document.createElement('button'); b.type = 'button'; b.className = 'design-opt';
        b.setAttribute('aria-pressed', String(s[key] === o.value));
        const sample = document.createElement('span'); sample.className = 'sample';
        render(sample, o.value);
        const n = document.createElement('span'); n.className = 'name'; n.textContent = o.label;
        b.append(sample, n);
        if (o.note) b.title = o.note;
        b.addEventListener('click', () => { if (s[key] !== o.value) choose({ [key]: o.value }); });
        list.append(b);
      }
      g.append(l, list);
      const pick = opts.find(o => o.value === s[key]);
      if (pick?.note) { const w = document.createElement('p'); w.className = key === 'trim' && pick.value !== '5x8' ? 'dz-warn' : 'dz-pick muted'; w.textContent = pick.note; g.append(w); }
      sec.append(g);
    };

    const titles = section('Titles');
    group(titles, 'Font', 'title-font', Object.keys(d.families).map(f => ({ value: f, label: f })),
      (el, v) => { el.textContent = title; titleLook(el, { ...s, 'title-font': v }); });
    group(titles, 'Letters', 'title-case', d.options['title-case'],
      (el, v) => { el.textContent = state.book?.title || 'Book Title'; titleLook(el, { ...s, 'title-case': v }); el.classList.add('small'); }, 3);

    if (d.options['chapter-number'] || d.options['first-line']) {
      const open = section('Chapter openings');
      group(open, 'Chapter number', 'chapter-number', d.options['chapter-number'],
        (el, v) => { el.textContent = numberLabel(num, v); titleLook(el, s); }, 2);
      group(open, 'First line', 'first-line', d.options['first-line'],
        (el, v) => { el.className = 'sample para fl-' + v; el.textContent = 'The first chapter came together late one afternoon, all at once.'; }, 3);
    }
    if (d.options['scene-break']) {
      const sb = section('Scene breaks');
      group(sb, 'Between scenes', 'scene-break', d.options['scene-break'], (el, v) => {
        el.className = 'sample sb';
        if (v === 'ornament') el.innerHTML = '<img src="/images/ornament.jpg" alt="">';
        else if (v === 'asterisks') el.textContent = '*   *   *';
        else el.innerHTML = '<span class="muted">(space)</span>';
      }, 3);
    }
    if (d.bodyFonts?.length || d.options.trim) {
      const pr = section('Print book', 'These show in the paperback after its next build (Publish, step 3). The ebook leaves body text to the reader’s own font.');
      group(pr, 'Body font', 'body-font', (d.bodyFonts || []).map(f => ({ value: f.family, label: f.family, note: f.note })),
        (el, v) => { el.className = 'sample para'; el.style.fontFamily = `"${v}", serif`; el.textContent = 'The first chapter came together late one afternoon, all at once.'; });
      group(pr, 'Page size', 'trim', d.options.trim, (el, v) => {
        el.className = 'sample trim';
        const [w, hgt] = v.split('x').map(Number);
        const box = document.createElement('span'); box.className = 'trim-box';
        box.style.width = (w * 9) + 'px'; box.style.height = (hgt * 9) + 'px';
        el.append(box);
      }, 4);
    }
    const hint = document.createElement('p'); hint.className = 'hint muted';
    hint.textContent = 'Saved in book.yaml as you choose, so Save version keeps it with the chapters.';
    drawer.append(hint);
  }

  $('open-design').addEventListener('click', () => {
    if (!$('drawer').hidden && $('drawer').dataset.view === 'design') { $('drawer').hidden = true; return; }
    show();
  });

  return { load, decorate, show, settings: () => d.settings };
}
