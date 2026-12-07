-- Book filter: the ebook and print builds both run it.
--
-- 1. Chapter and part numbers: headings carry number="3"; the number is shown
--    above the title and in the contents.
-- 2. Notes: sources are written as ordinary footnotes next to the text. The
--    build turns them into endnotes, numbered per chapter, and collects them
--    under the "Notes" heading, grouped by chapter, the way the Vellum
--    edition did. Asterisk asides (^\*^ plus a chapter-footnote div) are left
--    where they are.
-- 3. Contents: the "Contents" heading is filled with links to every part,
--    chapter and back-matter section that isn't marked .unlisted.
-- 4. Ornaments: "* * *" becomes the ornament image, and every block quote
--    gets the large quote mark, as in the Vellum design.
-- 5. Ebook picture sizes come from ebook-images in book.yaml.
-- 6. The design setting in book.yaml (scripts/design.py) picks the ebook's
--    chapter numbers ("1", "One", "Chapter 1"), the first paragraph of each
--    chapter (opening words in small caps, or a large first letter) and the
--    scene break. The print build does its own in styles/print.typ.

local stringify = pandoc.utils.stringify
local html = FORMAT:match('epub') or FORMAT:match('html')

local function heading_label(h)
  local num = h.attributes['number']
  local title = stringify(h.content)
  if num then return num .. '. ' .. title end
  return title
end

local function decorative_image(src, class)
  local img = pandoc.Image({}, src, '', pandoc.Attr('', {}, {{'role', 'presentation'}}))
  return pandoc.Div({pandoc.Para({img})}, pandoc.Attr('', {class}))
end

-- list[i..j] as a new pandoc.List
local function slice(list, i, j)
  local out = pandoc.List()
  for k = i, j or #list do out:insert(list[k]) end
  return out
end

local design = {}

local NUMBER_WORDS = {'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven',
  'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen', 'Twenty'}

local function chapter_number(n)
  local style = design['chapter-number'] or 'numeral'
  local word = NUMBER_WORDS[tonumber(n) or 0] or n
  if style == 'word' then return word
  elseif style == 'chapter-numeral' then return 'Chapter ' .. n
  elseif style == 'chapter-word' then return 'Chapter ' .. word end
  return n
end

local function chapter_like(h)
  local kind = h.attributes['epub:type']
  return h.classes:includes('chapter') or kind == 'introduction' or kind == 'epilogue'
end

-- The opening words in small caps, or the first letter large.
local function style_first_paragraph(para)
  local style = design['first-line'] or 'plain'
  local inl, host = para.content, para
  if inl[1] and inl[1].t == 'Emph' then host = inl[1]; inl = host.content end
  if style == 'small-caps' then
    local n, stop = 0, #inl
    for i, x in ipairs(inl) do
      if x.t == 'Str' then
        n = n + 1
        if n >= 5 or (n >= 2 and x.text:match('[,;:%.%?!]$')) then stop = i; break end
      elseif x.t ~= 'Space' and x.t ~= 'SoftBreak' then stop = i - 1; break end
    end
    if stop < 1 then return para end
    local lead = pandoc.Span(slice(inl, 1, stop), pandoc.Attr('', {'lead-in'}))
    host.content = pandoc.List({lead}) .. slice(inl, stop + 1)
  elseif style == 'drop-cap' then
    local first = inl[1]
    if not first or first.t ~= 'Str' then return para end
    local k = pandoc.text.sub(first.text, 1, 1):match('^[“‘"\']$') and 2 or 1
    if pandoc.text.len(first.text) <= k then return para end
    local cap = pandoc.Span({pandoc.Str(pandoc.text.sub(first.text, 1, k))}, pandoc.Attr('', {'drop-cap'}))
    inl[1] = pandoc.Str(pandoc.text.sub(first.text, k + 1))
    inl:insert(1, cap)
    host.content = inl
  end
  return para
end

local function scene_break()
  local style = design['scene-break'] or 'ornament'
  if style == 'asterisks' then
    return pandoc.Div({pandoc.Para({pandoc.Str('*'), pandoc.Space(), pandoc.Str('*'), pandoc.Space(), pandoc.Str('*')})},
      pandoc.Attr('', {'ornament'}))
  elseif style == 'space' then
    return pandoc.Div({}, pandoc.Attr('', {'space-break'}))
  end
  return decorative_image('images/ornament.jpg', 'ornament')
end

-- Passages for one edition only: ::: ebook-only / ::: print-only
function Div(d)
  if html and d.classes:includes('print-only') then return {} end
  if not html and d.classes:includes('ebook-only') then return {} end
end

-- Ebook picture sizes from book.yaml (ebook-images), as in the Vellum ebook.
local function size_pictures(doc)
  local sizes = doc.meta['ebook-images']
  if not (html and sizes) then return doc end
  return doc:walk({Image = function(img)
    local w = sizes[img.src]
    if w then img.attributes['width'] = stringify(w) end
    return img
  end})
end

function Pandoc(doc)
  for k, v in pairs(doc.meta.design or {}) do design[k] = stringify(v) end
  doc = size_pictures(doc)
  local groups = {}
  local current = nil
  local toc = {}
  local blocks = pandoc.List()
  local first_pending = false

  for _, blk in ipairs(doc.blocks) do
    if html and first_pending and blk.t ~= 'Header' then
      local subtitle = blk.t == 'Div' and blk.classes:includes('chapter-subtitle')
      local picture = (blk.t == 'Para' or blk.t == 'Plain') and #blk.content == 1 and blk.content[1].t == 'Image'
      if blk.t == 'Para' and not picture then
        blk = style_first_paragraph(blk)
        first_pending = false
      elseif not (subtitle or picture) then
        first_pending = false
      end
    end
    if blk.t == 'Header' and blk.level <= 2 then
      first_pending = chapter_like(blk) and (design['first-line'] or 'plain') ~= 'plain' 
      current = {title = heading_label(blk), notes = {}}
      table.insert(groups, current)
      local listed = not blk.classes:includes('unlisted')
      if listed then
        table.insert(toc, {level = blk.level, id = blk.identifier, label = heading_label(blk)})
      end
      local shown = blk.attributes['label'] or blk.attributes['number']
      local classes = {'num'}
      if html and blk.classes:includes('chapter') and blk.attributes['number'] then
        shown = chapter_number(blk.attributes['number'])
        if shown ~= blk.attributes['number'] then table.insert(classes, 'words') end
      end
      if shown then
        blk.content:insert(1, pandoc.Space())
        blk.content:insert(1, pandoc.Span(pandoc.Inlines(shown), pandoc.Attr('', classes)))
      end
    end

    if current then
      local g = current
      local gi = #groups
      blk = pandoc.walk_block(blk, {
        Note = function(note)
          local n = #g.notes + 1
          local nid = 'note-' .. gi .. '-' .. n
          table.insert(g.notes, {id = nid, n = n, blocks = note.content})
          return pandoc.Superscript({
            pandoc.Link({pandoc.Str(tostring(n))}, '#' .. nid, '',
              pandoc.Attr('ref-' .. nid, {'noteref'}, {{'role', 'doc-noteref'}}))
          })
        end
      })
    end

    if html then
      -- ornaments and quote marks at any depth (epigraphs sit inside a div)
      local top = pandoc.Div({blk})
      top = pandoc.walk_block(top, {
        HorizontalRule = scene_break,
        BlockQuote = function(q)
          q.content:insert(1, decorative_image('images/quote-mark.png', 'quote-mark'))
          return q
        end,
      })
      blk = top.content[1]
    end

    blocks:insert(blk)
  end

  -- second pass: fill the Contents and Notes placeholders
  local out = pandoc.List()
  for _, blk in ipairs(blocks) do
    out:insert(blk)
    if blk.t == 'Header' and blk.classes:includes('contents') then
      local items, sub = {}, nil
      for _, e in ipairs(toc) do
        local link = pandoc.Plain({pandoc.Link(e.label, '#' .. e.id)})
        if e.level == 1 then
          sub = {}
          table.insert(items, {link, sub})
        else
          table.insert(sub or items, {link})
        end
      end
      local function build(list)
        local lis = {}
        for _, it in ipairs(list) do
          local li = {it[1]}
          if it[2] and #it[2] > 0 then table.insert(li, build(it[2])) end
          table.insert(lis, li)
        end
        return pandoc.BulletList(lis)
      end
      -- top-level items only keep their own children
      out:insert(pandoc.Div({build(items)}, pandoc.Attr('', {'toc'})))
    elseif blk.t == 'Header' and blk.classes:includes('notes') then
      for _, g in ipairs(groups) do
        if #g.notes > 0 then
          out:insert(pandoc.Header(3, g.title, pandoc.Attr('', {'notes-group', 'unlisted'})))
          for _, note in ipairs(g.notes) do
            local content = pandoc.List(note.blocks)
            local back = pandoc.Link({pandoc.Str(tostring(note.n))}, '#ref-' .. note.id, '',
              pandoc.Attr('', {'backlink'}))
            if content[1] and (content[1].t == 'Para' or content[1].t == 'Plain') then
              content[1].content:insert(1, pandoc.Space())
              content[1].content:insert(1, back)
            end
            out:insert(pandoc.Div(content, pandoc.Attr(note.id, {'endnote'})))
          end
        end
      end
    end
  end
  doc.blocks = out
  return doc
end
