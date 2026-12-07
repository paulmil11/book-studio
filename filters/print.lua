-- Print filter: turns the book into Typst for the paperback
-- interior. It runs after book.lua, which numbers the source notes and
-- gathers them under "Notes", and it only acts on Typst output, so the
-- EPUB build is untouched.
--
-- Each part, chapter or other top-level section becomes a call to
-- section-start() in styles/print.typ, then its text, then section-end().
-- Divs and quotations become calls to the matching layout functions there.
-- Picture files and per-section settings come from print.yaml.

if not FORMAT:match('typst') then return {} end

local stringify = pandoc.utils.stringify
local settings = {images = {}, sections = {}, adjust = {}}
local design = {}

local function raw(s) return pandoc.RawBlock('typst', s) end

-- A Typst string literal, or none.
local function lit(s)
  if s == nil then return 'none' end
  local escaped = tostring(s):gsub('\\', '\\\\'):gsub('"', '\\"')
  return '"' .. escaped .. '"'
end

-- Blocks as Typst markup on one line (for footnote text). typst-smart
-- keeps curly quotes as they are instead of leaving them to Typst.
local function typst(blocks)
  local s = pandoc.write(pandoc.Pandoc(blocks), 'typst-smart', {wrap_text = 'wrap-none'})
  return (s:gsub('%s+$', ''))
end

-- #fn(args)[ ...blocks... ]
local function wrap(fn, blocks, args)
  local out = pandoc.List({raw('#' .. fn .. '(' .. (args or '') .. ')[')})
  out:extend(blocks)
  out:insert(raw(']'))
  return out
end

local function load_settings(meta)
  for k, v in pairs(meta.design or {}) do design[k] = stringify(v) end
  local p = meta.print
  if not p then return end
  for _, a in ipairs(p.adjust or {}) do
    table.insert(settings.adjust, {paragraph = stringify(a.paragraph), set = stringify(a.set)})
  end
  for _, key in ipairs({'images', 'sections'}) do
    for name, fields in pairs(p[key] or {}) do
      local s = {}
      for k, v in pairs(fields) do s[k] = stringify(v) end
      settings[key][name] = s
    end
  end
end

-- list[i..j] as a new pandoc.List
local function slice(list, i, j)
  local out = pandoc.List()
  for k = i, j or #list do out:insert(list[k]) end
  return out
end

local function only_image(blk)
  if (blk.t == 'Para' or blk.t == 'Plain') and #blk.content == 1 and blk.content[1].t == 'Image' then
    return blk.content[1]
  end
end

local function image_call(img)
  local s = settings.images[img.src]
  if not s then
    io.stderr:write('print.lua: ' .. img.src .. ' has no print version in print.yaml; using the ebook file\n')
    return raw('#inline-image(' .. lit('/' .. img.src) .. ')')
  end
  return raw('#inline-image(' .. lit('/' .. s.file) .. ', width: ' .. (s.width or 'auto') .. ')')
end

-- Headings carry a "num" span that book.lua adds for the ebook.
local function title_inlines(h)
  local c = pandoc.List(h.content)
  if c[1] and c[1].t == 'Span' and c[1].classes:includes('num') then
    c:remove(1)
    if c[1] and c[1].t == 'Space' then c:remove(1) end
  end
  return c
end

------------------------------------------------------------------ blocks

local convert_blocks

-- Links print as their text; the paper can't be clicked. Emoji are asked
-- for in their plain text form (no U+FE0F), since the interior is black ink.
local function convert_inlines(inlines)
  return pandoc.Inlines(inlines):walk({
    Link = function(l) return l.content end,
    Str = function(s)
      if s.text:find('\u{FE0F}') then return pandoc.Str((s.text:gsub('\u{FE0F}', ''))) end
    end,
  })
end

-- A paragraph's opening words as a reader sees them (no note numbers),
-- with spaces collapsed, for matching print.yaml's `adjust` entries.
local function opening(inlines)
  local plain = pandoc.Inlines(inlines):walk({
    Superscript = function() return {} end,
    Note = function() return {} end,
  })
  return (stringify(plain):gsub('%s+', ' '):gsub('^ ', ''))
end

local function adjustment(para)
  if #settings.adjust == 0 then return nil end
  local text = opening(para.content)
  for _, a in ipairs(settings.adjust) do
    local key = a.paragraph:gsub('%s+', ' '):gsub('…$', '')
    if key ~= '' and text:sub(1, #key) == key then return a.set end
  end
end

local function convert_block(b, ctx)
  local t = b.t
  if t == 'Para' or t == 'Plain' then
    local img = only_image(b)
    if img then return {image_call(img)} end
    local how = t == 'Para' and adjustment(b)
    b.content = convert_inlines(b.content)
    if how then return wrap('adjusted', {b}, lit(how)) end
    return {b}
  elseif t == 'Div' then
    local c = b.classes
    if c:includes('epigraph') then
      return wrap('epigraph', convert_blocks(b.content, {epigraph = true}))
    elseif c:includes('attribution') then
      return wrap('attribution', convert_blocks(b.content, ctx))
    elseif c:includes('space-break') then
      return {raw('#space-break()')}
    elseif c:includes('center') then
      return wrap('centered', convert_blocks(b.content, ctx))
    elseif c:includes('subtitle') then
      return {raw('#title-subtitle(' .. lit(stringify(b)) .. ')')}
    elseif c:includes('author') then
      return {raw('#title-author(' .. lit(stringify(b)) .. ')')}
    elseif c:includes('publisher-logo') then
      local img = only_image(b.content[1])
      local s = img and settings.images[img.src]
      return {raw('#title-logo(' .. lit('/' .. (s and s.file or img.src)) .. ')')}
    elseif c:includes('copyright') then
      return wrap('copyright-text', convert_blocks(b.content, ctx))
    elseif c:includes('dedication') then
      return wrap('dedication', convert_blocks(b.content, ctx))
    elseif c:includes('toc') then
      return {}
    elseif c:includes('endnote') then
      -- book.lua starts each note with a link back to the text: its number
      local content = pandoc.List(b.content)
      local p1, n = content[1], ''
      if p1 and (p1.t == 'Para' or p1.t == 'Plain') and p1.content[1] and p1.content[1].t == 'Link' then
        n = stringify(p1.content[1])
        p1.content:remove(1)
        if p1.content[1] and p1.content[1].t == 'Space' then p1.content:remove(1) end
      end
      return wrap('endnote', convert_blocks(content, ctx), lit(n))
    end
    return convert_blocks(b.content, ctx)
  elseif t == 'BlockQuote' then
    if ctx.epigraph then return convert_blocks(b.content, ctx) end
    local attributed = false
    for _, x in ipairs(b.content) do
      if x.t == 'Div' and x.classes:includes('attribution') then attributed = true end
    end
    return wrap(attributed and 'quotation' or 'pull-quote', convert_blocks(b.content, ctx))
  elseif t == 'HorizontalRule' then
    return {raw('#scene-break()')}
  elseif t == 'Header' then
    local fn = b.classes:includes('notes-group') and 'notes-group' or 'subhead'
    return {raw('#' .. fn .. '(' .. lit(stringify(b.content)) .. ')')}
  elseif t == 'BulletList' or t == 'OrderedList' then
    b.content = b.content:map(function(item) return convert_blocks(item, ctx) end)
    return {b}
  end
  return {b}
end

convert_blocks = function(blocks, ctx)
  local out = pandoc.List()
  for _, b in ipairs(blocks) do out:extend(convert_block(b, ctx or {})) end
  return out
end

-- An asterisk aside (^\*^ in the text, a chapter-footnote div at the end of
-- the chapter) becomes a footnote at the foot of its page.
local function move_aside(blocks)
  local note
  blocks = blocks:filter(function(b)
    if b.t == 'Div' and b.classes:includes('chapter-footnote') then note = b; return false end
    return true
  end)
  if not note then return blocks end
  local content = pandoc.List(note.content)
  local first = content[1]
  if first and first.content and first.content[1] and first.content[1].t == 'Str' then
    local s = first.content[1].text:gsub('^%*', '')
    if s == '' then
      first.content:remove(1)
      if first.content[1] and first.content[1].t == 'Space' then first.content:remove(1) end
    else
      first.content[1].text = s
    end
  end
  local call = '#footnote[' .. typst(convert_blocks(content)) .. ']'
  local placed = false
  blocks = pandoc.Pandoc(blocks):walk({Superscript = function(el)
    if not placed and stringify(el) == '*' then
      placed = true
      return pandoc.RawInline('typst', call)
    end
  end}).blocks
  if not placed then
    io.stderr:write('print.lua: an aside has no ^\\*^ marker in its chapter; printing it at the end\n')
    blocks:extend(convert_blocks(note.content))
  end
  return blocks
end

-- The first paragraph of a chapter, for a first line in small caps or a
-- large first letter: its opening plain words (up to the first note, link
-- or other markup) go to first-paragraph() as strings, the rest as content.
local function chapter_like(h)
  local kind = h.attributes['epub:type']
  return h.classes:includes('chapter') or kind == 'introduction' or kind == 'epilogue'
end

local function first_paragraph(para)
  local inl = convert_inlines(para.content)
  local italic, after = false, pandoc.List()
  if inl[1] and inl[1].t == 'Emph' then   -- the paragraph opens in italics
    italic, after, inl = true, slice(inl, 2), pandoc.List(inl[1].content)
  end
  local words, cur, i = {}, '', 1
  while i <= #inl do
    local x = inl[i]
    if x.t == 'Str' then cur = cur .. x.text
    elseif x.t == 'Space' or x.t == 'SoftBreak' then
      if cur ~= '' then table.insert(words, cur); cur = '' end
    else break end
    i = i + 1
  end
  local rest = slice(inl, i)
  if cur ~= '' then
    if i <= #inl then rest:insert(1, pandoc.Str(cur)) else table.insert(words, cur) end
  end
  if #words == 0 then return nil end
  if italic then rest = (#rest > 0 and pandoc.List({pandoc.Emph(rest)}) or pandoc.List()) .. after end
  local lits = {}
  for _, w in ipairs(words) do table.insert(lits, lit(w)) end
  local markup = #rest > 0 and typst({pandoc.Plain(rest)}) or ''
  return raw('#first-paragraph(words: (' .. table.concat(lits, ', ') .. ',), italic: ' .. tostring(italic) ..
    ', rest: [' .. markup .. '])')
end

local function style_first_paragraph(h, blocks)
  if (design['first-line'] or 'plain') == 'plain' or not chapter_like(h) then return blocks end
  for i, b in ipairs(blocks) do
    if b.t == 'Para' and not only_image(b) then
      local call = first_paragraph(b)
      if call then blocks[i] = call end
      return blocks
    elseif b.t ~= 'Para' and b.t ~= 'Plain' then
      return blocks   -- a quote or other block comes first: leave it be
    end
  end
  return blocks
end

---------------------------------------------------------------- sections

local function section_info(h)
  local c = h.classes
  local kind, start, heads
  if c:includes('title-page') then kind, start, heads = 'title', 'first', 'none'
  elseif c:includes('contents') then kind, start, heads = 'contents', 'next', 'none'
  elseif c:includes('part') then kind, start, heads = 'part', 'right', 'none'
  elseif c:includes('epigraph-page') then kind, start, heads = 'epigraph', 'right', 'none'
  elseif c:includes('hidden-title') and c:includes('unlisted') then kind, start, heads = 'hidden', 'next', 'none'
  elseif c:includes('hidden-title') then kind, start, heads = 'hidden', 'right', 'book-and-section'
  elseif c:includes('chapter') then kind, start, heads = 'chapter', 'next', 'book-and-section'
  else kind, start, heads = 'section', 'right', 'book-and-section' end
  local s = settings.sections[h.identifier] or {}
  return {
    kind = kind, start = s.start or start, heads = s.heads or heads, opener = s.opener or 'main',
    title_y = s['title-y'],
    number = h.attributes.number, label = h.attributes.label,
  }
end

local function toc_entries(sections)
  local items = {}
  for _, sec in ipairs(sections) do
    local h = sec.header
    if not h.classes:includes('unlisted') then
      local kind = h.classes:includes('part') and 'part' or (h.level == 1 and 'top' or 'sub')
      table.insert(items, string.format('(kind: %s, id: %s, number: %s, label: %s, title: %s)',
        lit(kind), lit(h.identifier), lit(h.attributes.number), lit(h.attributes.label),
        lit(stringify(title_inlines(h)))))
    end
  end
  return '(' .. table.concat(items, ', ') .. ',)'
end

local function render_section(sec, info, toc)
  local h = sec.header
  local blocks = sec.blocks

  local facing, subtitle
  blocks = blocks:filter(function(b)
    local img = only_image(b)
    local s = img and settings.images[img.src]
    if s and s.placement == 'facing' then facing = s.file; return false end
    if b.t == 'Div' and b.classes:includes('chapter-subtitle') then subtitle = stringify(b); return false end
    return true
  end)
  blocks = move_aside(blocks)
  blocks = style_first_paragraph(h, blocks)

  local args = table.concat({
    'id: ' .. lit(h.identifier), 'kind: ' .. lit(info.kind), 'start: ' .. lit(info.start),
    'heads: ' .. lit(info.heads), 'opener: ' .. lit(info.opener),
    'number: ' .. lit(info.number), 'label: ' .. lit(info.label),
    'title: ' .. lit(stringify(title_inlines(h))), 'subtitle: ' .. lit(subtitle),
    'facing: ' .. (facing and lit('/' .. facing) or 'none'),
    info.title_y and ('title-y: ' .. info.title_y) or nil,
  }, ', ')
  local out = pandoc.List({raw('#section-start(' .. args .. ')')})
  if info.kind == 'contents' then
    out:insert(raw('#contents(' .. toc .. ')'))
  else
    out:extend(convert_blocks(blocks))
  end
  out:insert(raw('#section-end()'))
  return out
end

function Pandoc(doc)
  load_settings(doc.meta)
  local sections, current = {}, nil
  for _, blk in ipairs(doc.blocks) do
    if blk.t == 'Header' and blk.level <= 2 then
      current = {header = blk, blocks = pandoc.List()}
      table.insert(sections, current)
    elseif current then
      current.blocks:insert(blk)
    end
  end
  local toc = toc_entries(sections)
  local out = pandoc.List()
  local previous
  for _, sec in ipairs(sections) do
    local info = section_info(sec.header)
    -- the first chapter after a part's epigraphs opens on a right-hand page
    if previous and previous.kind == 'epigraph' and not settings.sections[sec.header.identifier] then
      info.start = 'right'
    end
    out:extend(render_section(sec, info, toc))
    previous = info
  end
  doc.blocks = out
  return doc
end
