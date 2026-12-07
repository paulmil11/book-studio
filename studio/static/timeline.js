// History: the whole book's saved versions, or one chapter's.
//
// Whole book: every saved version, who made it (you in the studio, you in
// Vellum, or Claude), what it touched, named versions and what went to which
// store. Open one to see a chapter's changes, restore a chapter, or name it.

export function setupTimeline(ctx) {
  const { $, state, api, openDrawer, flush, loadBook, openFile, reloadFile, toast, renderDiff, showChapterHistory } = ctx;
  let scope = 'book';
  let open = null;

  const WHO = { Author: 'You', Vellum: 'You, in Vellum', Claude: 'Claude' };
  const fmt = d => {
    const t = new Date(d + 'T12:00:00');
    return isNaN(t) ? d : t.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  };
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

  async function show(which) {
    await flush();
    if (which) scope = which;
    if (scope === 'chapter') return showChapterHistory(head());
    const body = openDrawer('history', 'History');
    body.prepend(head());
    const box = document.createElement('div'); box.className = 'tl'; box.textContent = 'Loading…';
    body.append(box);
    draw(box, await api('/api/timeline'));
  }

  function head() {
    const seg = document.createElement('div'); seg.className = 'seg tl-scope';
    seg.innerHTML = '<button type="button" data-s="book">Whole book</button><button type="button" data-s="chapter">This chapter</button>';
    seg.querySelectorAll('button').forEach(b => {
      b.setAttribute('aria-pressed', b.dataset.s === scope);
      b.addEventListener('click', () => show(b.dataset.s));
    });
    return seg;
  }

  function draw(box, data) {
    box.innerHTML = '';
    const top = document.createElement('div'); top.className = 'tl-now';
    const unsavedMs = data.unsaved.filter(p => p.startsWith('manuscript/')).length;
    const settings = data.unsaved.some(p => !p.startsWith('manuscript/'));
    const now = document.createElement('p');
    now.textContent = !data.unsaved.length ? 'Everything is saved as a version.'
      : `Not saved as a version yet: ${unsavedMs ? plural(unsavedMs, 'section') : ''}${unsavedMs && settings ? ' and ' : ''}${settings ? 'design settings' : ''}.`;
    top.append(now);
    if (data.unsaved.length) {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Save a version';
      b.addEventListener('click', () => ctx.showCommit());
      top.append(b);
    }
    box.append(top);

    let month = '';
    for (const v of data.versions) {
      const m = v.date.slice(0, 7);
      if (m !== month) {
        month = m;
        const h = document.createElement('h3'); h.className = 'tl-month';
        h.textContent = new Date(m + '-15T12:00:00').toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
        box.append(h);
      }
      for (const mk of v.marks) {
        const n = document.createElement('div'); n.className = 'tl-mark ' + mk.kind; n.textContent = mk.name;
        box.append(n);
      }
      const row = document.createElement('button'); row.type = 'button'; row.className = 'tl-row';
      row.setAttribute('aria-expanded', open === v.rev);
      const what = v.files.length ? plural(v.files.length, 'section') : v.settings.length ? 'Design settings' : '';
      row.innerHTML = '<span class="tl-date"></span><span class="tl-subj"></span><span class="tl-meta muted"></span>';
      row.querySelector('.tl-date').textContent = fmt(v.date).replace(/, \d{4}$/, '');
      row.querySelector('.tl-subj').textContent = v.subject;
      row.querySelector('.tl-meta').textContent = [WHO[v.who] || v.who, what].filter(Boolean).join(' · ');
      const detail = document.createElement('div'); detail.className = 'tl-detail'; detail.hidden = open !== v.rev;
      row.addEventListener('click', () => {
        open = open === v.rev ? null : v.rev;
        box.querySelectorAll('.tl-row').forEach(r => r.setAttribute('aria-expanded', 'false'));
        box.querySelectorAll('.tl-detail').forEach(d => { d.hidden = true; });
        if (open) { row.setAttribute('aria-expanded', 'true'); detail.hidden = false; fill(detail, v, box); }
      });
      if (open === v.rev) fill(detail, v, box);
      box.append(row, detail);
    }
  }

  function fill(detail, v, box) {
    detail.innerHTML = '';
    for (const f of v.files) {
      const line = document.createElement('div'); line.className = 'tl-file';
      const name = document.createElement('span'); name.className = 'tl-fname'; name.textContent = f.title;
      const n = document.createElement('span'); n.className = 'muted';
      const paras = Math.max(f.added, f.deleted);
      n.textContent = plural(paras, 'paragraph');
      const see = document.createElement('button'); see.type = 'button'; see.className = 'link'; see.textContent = 'Changes';
      const diff = document.createElement('div'); diff.className = 'diff'; diff.hidden = true;
      see.addEventListener('click', async () => {
        diff.hidden = !diff.hidden;
        if (!diff.hidden && !diff.childNodes.length) {
          diff.textContent = 'Loading…';
          const r = await api(`/api/diff?name=${encodeURIComponent(f.file)}&rev=${v.rev}&mode=in`).catch(() => null);
          if (r) renderDiff(diff, r.diff); else diff.textContent = 'This section is no longer in the book.';
        }
      });
      const restore = document.createElement('button'); restore.type = 'button'; restore.className = 'link'; restore.textContent = 'Restore';
      restore.title = 'Put this section back the way it was after this version';
      restore.addEventListener('click', async () => {
        if (!restore.dataset.armed) { restore.dataset.armed = '1'; restore.textContent = 'Click again to restore'; return; }
        await flush();
        try {
          await api('/api/timeline', { method: 'POST', body: JSON.stringify({ op: 'restore', rev: v.rev, file: f.file }) });
          toast(`Restored “${f.title}”. Save a version to keep it, or restore a later one to undo.`);
          if (f.file === state.file) await reloadFile(); else await openFile(f.file);
          await loadBook();
          show();
        } catch (e) { toast(e.message); }
      });
      line.append(name, n, see, restore);
      detail.append(line, diff);
    }
    if (v.settings.length) {
      const s = document.createElement('div'); s.className = 'tl-file muted';
      s.textContent = 'Design and print settings changed';
      detail.append(s);
    }
    const named = document.createElement('div'); named.className = 'tl-name';
    for (const mk of v.marks) {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'link';
      b.textContent = `Remove “${mk.name}”`;
      b.addEventListener('click', async () => {
        draw(box, await api('/api/timeline', { method: 'POST', body: JSON.stringify({ op: 'unname', tag: mk.tag }) }));
      });
      named.append(b);
    }
    const input = document.createElement('input'); input.type = 'text'; input.placeholder = 'Name this version, e.g. Sent to my editor';
    const go = document.createElement('button'); go.type = 'button'; go.textContent = 'Name';
    const save = async () => {
      if (!input.value.trim()) return;
      try {
        draw(box, await api('/api/timeline', { method: 'POST', body: JSON.stringify({ op: 'name', rev: v.rev, name: input.value }) }));
        toast('Named');
      } catch (e) { toast(e.message); }
    };
    go.addEventListener('click', save);
    input.addEventListener('keydown', e => { if (e.key === 'Enter') save(); });
    const row = document.createElement('div'); row.className = 'tl-name-row'; row.append(input, go);
    named.append(row);
    detail.append(named);
  }

  return { show };
}
