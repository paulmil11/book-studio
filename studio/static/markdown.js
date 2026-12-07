// The Markdown subset used by the manuscript, read into blocks the editor
// can show and written back out byte for byte. Untouched blocks must come
// back exactly as they were; studio/test_roundtrip.mjs checks every file.

const FENCE = /^(:{3,})\s*(.*)$/;
const HEADING = /^(#{1,6}) (.*?)(\s+\{[^{}]*\})?$/;
const LIST_ITEM = /^(- |\d+\. )/;
const NOTE_DEF = /^\[\^([^\]]+)\]: ?(.*)$/;

function startsBlock(line) {
  return HEADING.test(line) || (FENCE.test(line) && line.match(FENCE)[2] !== undefined) ||
    line.startsWith('>') || LIST_ITEM.test(line) || NOTE_DEF.test(line) || line === '* * *';
}

export function parseBlocks(text) {
  return parseLines(text.replace(/\n+$/, '').split('\n'));
}

function parseLines(lines) {
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim() === '') { i++; continue; }
    let m;
    if (line.startsWith('<!--')) {
      let j = i;
      while (j < lines.length && !lines[j].includes('-->')) j++;
      blocks.push({ type: 'comment', raw: lines.slice(i, j + 1).join('\n') });
      i = j + 1; continue;
    }
    if ((m = line.match(HEADING))) {
      blocks.push({ type: 'heading', level: m[1].length, text: m[2], attrs: (m[3] || '').trim() });
      i++; continue;
    }
    if ((m = line.match(FENCE)) && m[2]) {
      let depth = 1, j = i + 1;
      for (; j < lines.length; j++) {
        const f = lines[j].match(FENCE);
        if (!f) continue;
        if (f[2]) depth++;
        else if (--depth === 0) break;
      }
      blocks.push({ type: 'div', open: line, children: parseLines(lines.slice(i + 1, j)) });
      i = j + 1; continue;
    }
    if (line.startsWith('>')) {
      let j = i;
      while (j < lines.length && lines[j].startsWith('>')) j++;
      const inner = lines.slice(i, j).map(l => l.replace(/^> ?/, ''));
      blocks.push({ type: 'quote', children: parseLines(inner) });
      i = j; continue;
    }
    if (LIST_ITEM.test(line)) {
      const ordered = /^\d/.test(line);
      const items = [];
      let j = i;
      while (j < lines.length && LIST_ITEM.test(lines[j])) { items.push(lines[j].replace(LIST_ITEM, '')); j++; }
      blocks.push({ type: 'list', ordered, items });
      i = j; continue;
    }
    if ((m = line.match(NOTE_DEF))) {
      blocks.push({ type: 'note', id: m[1], text: m[2] });
      i++; continue;
    }
    if (line === '* * *') { blocks.push({ type: 'hr' }); i++; continue; }
    let j = i + 1;
    while (j < lines.length && lines[j].trim() !== '' && !startsBlock(lines[j])) j++;
    blocks.push({ type: 'para', text: lines.slice(i, j).join('\n') });
    i = j;
  }
  return blocks;
}

export function serializeBlocks(blocks) {
  return join(blocks) + '\n';
}

function join(blocks) {
  return blocks.map(serializeBlock).join('\n\n');
}

function serializeBlock(b) {
  switch (b.type) {
    case 'comment': return b.raw;
    case 'heading': return '#'.repeat(b.level) + ' ' + b.text + (b.attrs ? ' ' + b.attrs : '');
    case 'div': return b.children.length ? `${b.open}\n${join(b.children)}\n:::` : `${b.open}\n:::`;
    case 'quote': return join(b.children).split('\n').map(l => (l ? '> ' + l : '>')).join('\n');
    case 'list': return b.items.map((t, k) => (b.ordered ? `${k + 1}. ` : '- ') + t).join('\n');
    case 'note': return `[^${b.id}]: ${b.text}`;
    case 'hr': return '* * *';
    case 'para': return b.text;
  }
  throw new Error('unknown block ' + b.type);
}

// ---- inline: Markdown -> HTML for the editing surface ----

const ESCAPABLE = '\\`*_[]<>$^~|';

export function escapeMd(text) {
  let out = '';
  for (const ch of text) out += ESCAPABLE.includes(ch) ? '\\' + ch : ch;
  return out;
}

const html = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// find the index of the closing bracket for s[i] === '[', honoring escapes and nesting
function closeBracket(s, i) {
  let depth = 0;
  for (let k = i; k < s.length; k++) {
    if (s[k] === '\\') { k++; continue; }
    if (s[k] === '[') depth++;
    else if (s[k] === ']' && --depth === 0) return k;
  }
  return -1;
}

export function renderInline(md, opts = {}) {
  const out = [];
  const stack = [];           // open marks: 'em' | 'strong'
  const open = t => { out.push(`<${t}>`); stack.push(t); };
  const close = t => {        // close t, reopening anything opened after it
    const idx = stack.lastIndexOf(t);
    if (idx < 0) return open(t);
    const reopen = stack.slice(idx + 1);
    for (let k = stack.length - 1; k >= idx; k--) out.push(`</${stack[k]}>`);
    stack.length = idx;
    reopen.forEach(open);
  };
  const toggle = t => (stack.includes(t) ? close(t) : open(t));
  let i = 0;
  while (i < md.length) {
    const c = md[i];
    if (c === '\\' && md[i + 1] === '\n') { out.push('<br>'); i += 2; continue; }
    if (c === '\\' && i + 1 < md.length) { out.push(html(md[i + 1])); i += 2; continue; }
    if (c === '!' && md[i + 1] === '[') {
      const e = closeBracket(md, i + 1);
      if (e > 0 && md[e + 1] === '(') {
        const p = md.indexOf(')', e);
        const alt = md.slice(i + 2, e), src = md.slice(e + 2, p);
        out.push(`<img contenteditable="false" data-md="${html(md.slice(i, p + 1))}" alt="${html(alt.replace(/\\(.)/g, '$1'))}" src="${html((opts.base || '/') + src)}">`);
        i = p + 1; continue;
      }
    }
    if (c === '[' && md[i + 1] === '^') {
      const e = md.indexOf(']', i);
      const id = md.slice(i + 2, e);
      const n = opts.noteNumbers ? (opts.noteNumbers[id] || '?') : '•';
      out.push(`<sup class="ref" contenteditable="false" data-id="${html(id)}">${n}</sup>`);
      i = e + 1; continue;
    }
    if (c === '[') {
      const e = closeBracket(md, i);
      if (e > 0 && md[e + 1] === '(') {
        const p = md.indexOf(')', e);
        const href = md.slice(e + 2, p);
        out.push(`<a href="${html(href)}">${renderInline(md.slice(i + 1, e), opts)}</a>`);
        i = p + 1; continue;
      }
    }
    if (c === '^') {
      let e = i + 1;
      while (e < md.length && md[e] !== '^') { if (md[e] === '\\') e++; e++; }
      if (e < md.length) {
        const inner = md.slice(i + 1, e);
        out.push(`<sup class="mark" contenteditable="false" data-md="${html(inner)}">${renderInline(inner)}</sup>`);
        i = e + 1; continue;
      }
    }
    if (c === '*') {
      let n = 0;
      while (md[i + n] === '*') n++;
      if (n >= 3) {
        if (stack.includes('em') && stack.includes('strong')) {
          // close in reverse order of opening
          const a = stack[stack.length - 1], b = stack[stack.length - 2];
          close(a); close(b);
        } else if (stack.includes('em')) { close('em'); toggle('strong'); }
        else if (stack.includes('strong')) { close('strong'); toggle('em'); }
        else { open('strong'); open('em'); }
        i += 3; continue;
      }
      toggle(n === 2 ? 'strong' : 'em');
      i += n; continue;
    }
    out.push(html(c));
    i++;
  }
  for (let k = stack.length - 1; k >= 0; k--) out.push(`</${stack[k]}>`);
  return out.join('');
}

// ---- inline: editing surface DOM -> Markdown ----

function wrap(inner, mark) {
  const m = inner.match(/^(\s*)([\s\S]*?)(\s*)$/);
  if (!m[2]) return inner;
  return m[1] + mark + m[2] + mark + m[3];
}

function isEm(n) { return n.nodeType === 1 && (n.tagName === 'EM' || n.tagName === 'I'); }
function isStrong(n) { return n.nodeType === 1 && (n.tagName === 'STRONG' || n.tagName === 'B'); }

// merge adjacent identical marks so "*a**b*" can't happen
function normalize(el) {
  for (const c of [...el.childNodes]) if (c.nodeType === 1) normalize(c);
  let c = el.firstChild;
  while (c) {
    const next = c.nextSibling;
    if (next && c.nodeType === 1 && next.nodeType === 1 &&
        ((isEm(c) && isEm(next)) || (isStrong(c) && isStrong(next)))) {
      while (next.firstChild) c.appendChild(next.firstChild);
      next.remove();
      continue;
    }
    c = next;
  }
  el.normalize();
}

export function domToMd(el) {
  const copy = el.cloneNode(true);
  copy.querySelectorAll('[data-ui]').forEach(n => n.remove());
  copy.querySelectorAll('mark').forEach(m => m.replaceWith(...m.childNodes));
  normalize(copy);
  return walk(copy).replace(/ /g, ' ').replace(/[ \t]+\n/g, '\n').trim();
}

function walk(node) {
  let out = '';
  for (const c of node.childNodes) out += nodeToMd(c);
  return out;
}

function nodeToMd(n) {
  if (n.nodeType === 3) return escapeMd(n.nodeValue);
  if (n.nodeType !== 1) return '';
  const tag = n.tagName;
  if (tag === 'BR') return '\\\n';
  if (tag === 'SUP' && n.classList.contains('ref')) return `[^${n.dataset.id}]`;
  if (tag === 'SUP' && n.dataset.md !== undefined) return `^${n.dataset.md}^`;
  if (tag === 'IMG') return n.dataset.md || `![${escapeMd(n.alt || '')}](${n.getAttribute('src')})`;
  if (tag === 'A') return `[${walk(n)}](${n.getAttribute('href')})`;
  if (isEm(n)) return wrap(walk(n), '*');
  if (isStrong(n)) return wrap(walk(n), '**');
  if (tag === 'SPAN' && n.style && n.style.fontStyle === 'italic') return wrap(walk(n), '*');
  if (tag === 'SPAN' && n.style && /bold|[6-9]00/.test(n.style.fontWeight)) return wrap(walk(n), '**');
  return walk(n);
}

// ---- review: the text a reader sees, and where it sits in the DOM ----

const SKIP = n => n.nodeType === 1 && (n.tagName === 'SUP' || n.tagName === 'IMG' || n.hasAttribute('data-ui'));

// text nodes of a leaf with their offsets in its reader text (BR counts as "\n")
export function textMap(el) {
  const parts = [];
  let pos = 0;
  const visit = node => {
    for (const c of node.childNodes) {
      if (c.nodeType === 3) { parts.push({ node: c, start: pos, end: pos + c.length }); pos += c.length; }
      else if (c.nodeType === 1 && c.tagName === 'BR') { parts.push({ br: c, start: pos, end: pos + 1 }); pos += 1; }
      else if (c.nodeType === 1 && !SKIP(c)) visit(c);
    }
  };
  visit(el);
  return { parts, length: pos };
}

export function readerText(el) {
  return textMap(el).parts.map(p => (p.node ? p.node.nodeValue : '\n')).join('');
}

// wrap [start, end) of a leaf's reader text in <mark> elements, one per text node
export function highlight(el, start, end, make) {
  const made = [];
  for (const p of textMap(el).parts) {
    if (!p.node || p.end <= start || p.start >= end) continue;
    const a = Math.max(start, p.start) - p.start, b = Math.min(end, p.end) - p.start;
    let mid = p.node;
    if (a > 0) mid = mid.splitText(a);
    if (b - a < mid.length) mid.splitText(b - a);
    const m = make();
    mid.replaceWith(m);
    m.append(mid);
    made.push(m);
  }
  return made;
}

// convert a DOM position inside a leaf to a reader-text offset
export function offsetOf(el, node, offset) {
  const r = document.createRange();
  r.setStart(el, 0);
  r.setEnd(node, offset);
  const frag = r.cloneContents();
  const box = document.createElement('div');
  box.append(frag);
  return readerText(box).length;
}

// ---- helpers shared with the app ----

export function headingInfo(b) {
  const classes = [...(b.attrs || '').matchAll(/\.([\w-]+)/g)].map(m => m[1]);
  const attr = k => ((b.attrs || '').match(new RegExp(k + '="([^"]*)"')) || [])[1];
  return { classes, number: attr('number'), label: attr('label') };
}

export function divClass(open) {
  const m = open.match(/^:{3,}\s*(?:\{\.?([\w-]+)[^}]*\}|([\w-]+))/);
  return m ? (m[1] || m[2]) : '';
}

export function plainWords(md) {
  return md.replace(/\[\^[^\]]+\]|!\[[^\]]*\]\([^)]*\)|\]\([^)]*\)|[*_\\[\]^]/g, ' ').split(/\s+/).filter(Boolean).length;
}
