// The print interior.
//
// filters/print.lua turns the manuscript into calls to the functions below,
// and `make pdf` compiles the result. Sizes and positions follow a Vellum
// paperback measured page by page: 5 x 8 in trim, 11.5 pt body text on
// 16.5 pt lines, the title font for titles, running heads and page numbers.
// Positions written as page coordinates (points from the top of the trim)
// are measured from that PDF.
//
// One input changes the layout: `--input target=kdp` (default) or
// `--input target=ingram`. The design setting in book.yaml (see
// scripts/design.py) picks the fonts, chapter numbers, first lines, scene
// breaks and trim size; its defaults give the published book.

#let target = sys.inputs.at("target", default: "kdp")
#let book-meta = yaml("/book.yaml")
#let design = book-meta.at("design", default: (:))
#let setting(key, default) = design.at(key, default: default)

// ---------------------------------------------------------------- geometry
//
// KDP gets Vellum's margins: 0.875 in at the spine, 0.375 in outside.
// IngramSpark asks for everything, running heads and page numbers too, to
// sit at least 0.5 in inside the trim. Its file moves the text block 9 pt
// toward the spine and 3 pt up, keeping the same size so every line and
// page breaks in the same place, and pulls the running heads, page numbers
// and full-page pictures inside 0.5 in.
//
// Other trim sizes scale the 5 x 8 in page: margins with the width, the
// space above and below the text block with the height, and as many 16.5 pt
// lines as fit. Openers keep their place in proportion.
#let base = if target == "ingram" {
  (inside: 54pt, outside: 36pt, top: 48.8pt, head: 43.5pt, folio: 536.5pt,
   picture-top: 36pt, picture-height: 504pt)
} else {
  (inside: 63pt, outside: 27pt, top: 51.8pt, head: 35.5pt, folio: 544.5pt,
   picture-top: 19pt, picture-height: 537.5pt)
}
#let trim = setting("trim", "5x8").split("x").map(float)
#let page-w = trim.at(0) * 72pt
#let page-h = trim.at(1) * 72pt
#let sx = page-w / 360pt
#let sy = page-h / 576pt
#let body-size = 11.5pt
#let line-pitch = 16.5pt        // baseline to baseline
#let gap = line-pitch - body-size  // space between two lines' boxes
#let base-block-h = 28 * line-pitch + body-size   // 29 lines on the 5 x 8 page
#let block-top = base.top * sy
#let lines-per-page = calc.floor((page-h - block-top - (576pt - base.top - base-block-h) * sy - body-size) / line-pitch + 0.001) + 1
#let block-h = (lines-per-page - 1) * line-pitch + body-size
#let geo = (
  inside: base.inside * sx, outside: base.outside * sx, top: block-top,
  head: block-top - (base.top - base.head), folio: block-top + block-h + (base.folio - base.top - base-block-h),
  picture-top: base.picture-top * sy, picture-height: base.picture-height * sy,
)
#let measure-w = page-w - geo.inside - geo.outside   // text block width
#let vellum-top = 51.8pt        // text block top in the Vellum book

#let book-title = book-meta.at("title", default: "Untitled")
#let book-author = {
  let c = book-meta.at("creator", default: ())
  if type(c) == array and c.len() > 0 { c.at(0).at("text", default: "") } else if type(c) == str { c } else { "" }
}
#let serif = setting("body-font", "Newsreader")
// For the few characters the body font lacks (Chinese, emoji), the fallback
// Vellum uses on a Mac. Elsewhere Typst falls back to a font it has.
#let fallback = "Arial Unicode MS"
// Titles: the manuscript writes them in title case; the design setting
// says how they are drawn.
#let display = setting("title-font", "Cormorant")
#let title-case = setting("title-case", "capitals")
#let chapter-number = setting("chapter-number", "numeral")
#let first-line = setting("first-line", "plain")
#let scene-style = setting("scene-break", "ornament")

// Vellum page coordinates -> offsets inside the text block. Openers keep
// their place relative to the text block (and in proportion on other trims).
#let from-top(y) = (y - vellum-top) * sy
// On other trims, where body text starts after an opener lands on a line.
#let to-grid(d) = if sy == 1 { d } else { calc.round(d / line-pitch) * line-pitch }

// Text whose box starts at its baseline, for exact placement.
#let on-baseline(body) = text(top-edge: "baseline", bottom-edge: "baseline", body)
#let at-y(y, body) = place(top + center, dy: from-top(y), on-baseline(body))

// Small caps made from capitals, since most title fonts have none of
// their own: lowercase letters become capitals at 78% size.
#let small-caps(body) = if type(body) == str {
  body.clusters().map(c => if c != upper(c) { text(size: 0.78em, upper(c)) } else { c }).join()
} else { smallcaps(body) }

// A title drawn in the title case setting.
#let cased(body) = if title-case == "small-caps" { small-caps(body) } else if title-case == "as-written" { body } else { upper(body) }

// Titles in the title font. Tracking values are measured from the Vellum
// book, which set titles in capitals; titles as written get none.
#let caps(body, size: 11pt, weight: 500, tracking: 0.03em) = text(
  font: display, weight: weight, size: size, tracking: if title-case == "as-written" { 0em } else { tracking }, cased(body))

// Break a title into the two most even lines when it is wider than `max`,
// the way Vellum does for a long title. Lines sit
// `pitch` apart, baseline to baseline.
#let balanced(title, style, max, pitch) = context {
  let words = title.split(" ")
  let w(s) = measure(style(s)).width
  if w(title) <= max or words.len() < 2 {
    on-baseline(style(title))
  } else {
    let best = none
    let best-w = 10000pt
    for i in range(1, words.len()) {
      let a = words.slice(0, i).join(" ")
      let b = words.slice(i).join(" ")
      let m = calc.max(w(a), w(b))
      if m < best-w { best = (a, b); best-w = m }
    }
    stack(dir: ttb, spacing: pitch, on-baseline(style(best.at(0))), on-baseline(style(best.at(1))))
  }
}

// Vellum keeps body text on a 16.5 pt grid: after a picture or a break the
// next line lands where it would have if the space were filled with text.
// A block between paragraphs is made a height that keeps the grid.
#let grid-height(h) = calc.ceil((h + gap) / line-pitch) * line-pitch - gap
#let on-grid(body, margin: 6pt) = context {
  let h = measure(body, width: measure-w).height
  block(above: gap, below: gap, width: 100%, height: grid-height(h + 2 * margin),
    align(center + horizon, body))
}

// ------------------------------------------------- section marks and furniture
//
// Every section leaves a mark where it starts and ends, and full-page
// pictures leave one too. Running heads and page numbers are drawn from
// them: none on blank pages, picture pages, parts and front matter; a page
// number but no head on a section's first page.
#let mark(..fields) = [#metadata((gw: true, ..fields.named())) <gw-mark>]
// The page each section starts on, for scripts/check_layout.py:
//   typst query build/print/book.typ "<gw-page>" --field value
#let page-mark(id) = context [#metadata((id: id, page: here().page())) <gw-page>]

#let furniture = context {
  let p = here().page()
  let marks = query(<gw-mark>)
  let on = marks.filter(m => m.location().page() == p)
  let before = marks.filter(m => m.location().page() < p)
  let opener = on.find(m => m.value.kind == "start")
  let sec = none
  let show-head = false
  if opener != none {
    sec = opener.value
  } else if on.any(m => m.value.kind == "image") or before.len() == 0 {
    return
  } else if before.last().value.kind in ("end", "image") {
    return  // a blank page between sections
  } else {
    sec = before.filter(m => m.value.kind == "start").last().value
    show-head = true
  }
  if sec.heads == "none" { return }
  let recto = calc.odd(p)
  let x0 = if recto { geo.inside } else { geo.outside }
  let line(y, body) = place(top + left, dx: x0, dy: y,
    box(width: measure-w, align(center, on-baseline(body))))
  if show-head {
    let head = if recto or sec.heads == "section" { sec.head } else { book-title }
    line(geo.head, caps(head, size: 9.5pt))
  }
  line(geo.folio, text(font: display, weight: 500, size: 11pt, str(p)))
}

// ----------------------------------------------------------------- the book

#let book(body) = {
  set document(title: book-title, author: book-author)
  set page(
    width: page-w, height: page-h,
    margin: (inside: geo.inside, outside: geo.outside, top: geo.top,
             bottom: page-h - geo.top - block-h - 0.3pt),
    background: furniture,
  )
  set text(font: (serif, fallback), size: body-size, lang: "en", region: "US",
           hyphenate: true, overhang: false, top-edge: 0.8em, bottom-edge: -0.2em,
           // Line breaking works harder to avoid a lone word on a paragraph's
           // last line: 500% takes the book from 61 such lines to 38 with no
           // looser spacing and the same 220 pages. Widows and orphans stay
           // at full cost, so there are none.
           costs: (runt: 500%, widow: 100%, orphan: 100%))
  set par(justify: true, leading: gap, spacing: gap,
          first-line-indent: (amount: 1.5em, all: false))
  set block(spacing: gap)
  // Quote marks print exactly as typed in the manuscript (pandoc keeps the
  // curly ones; a few straight ones are deliberate, as in the Vellum book).
  set smartquote(enabled: false)
  set super(typographic: false, size: 8pt, baseline: -4.3pt)
  set list(indent: 0.75em, body-indent: 0.6em, marker: [•])
  set image(scaling: "smooth")

  // Asterisk asides print at the foot of the page, as in Vellum.
  set footnote(numbering: (..n) => text(baseline: 1.5pt, "*"))
  set footnote.entry(separator: line(length: 67.5pt, stroke: 0.75pt),
                     clearance: 12pt, gap: 4pt, indent: 0pt)
  show footnote.entry: it => {
    set text(size: 9.2pt)
    set par(leading: 12pt - 9.2pt, first-line-indent: 0pt, hanging-indent: 0pt)
    block(text(baseline: -1pt, "*") + h(7pt) + it.note.body)
  }
  body
  // printers want an even page count: end on a blank left-hand page if needed
  pagebreak(to: "odd", weak: true)
}

// --------------------------------------------------------------- openers

#let full-page-picture(path) = context {
  // Same box as the Vellum book for KDP: 19 pt from the top, 30 pt from the
  // outside edge. Centered inside the 0.5 in safety area for IngramSpark.
  let verso = calc.even(here().page())
  let pic = image(path, height: geo.picture-height)
  let w = measure(pic).width
  let x = if target == "ingram" { (page-w - w) / 2 } else if verso { 30pt * sx } else { page-w - 30pt * sx - w }
  let text-left = if verso { geo.outside } else { geo.inside }
  place(top + left, dx: x - text-left, dy: geo.picture-top - geo.top, pic)
}

#let title-style(s) = caps(s, size: 15.5pt, weight: 600, tracking: 0.04em)

// "One", "Chapter 1" or "Chapter One" above a chapter title
#let number-words = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
  "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen",
  "Twenty", "Twenty-One", "Twenty-Two", "Twenty-Three", "Twenty-Four", "Twenty-Five")
#let number-label(n) = {
  let word = if n.match(regex("^\\d+$")) != none and int(n) < number-words.len() { number-words.at(int(n)) } else { n }
  if chapter-number == "word" { word }
  else if chapter-number == "chapter-numeral" { "Chapter " + n }
  else if chapter-number == "chapter-word" { "Chapter " + word }
  else { n }
}

#let section-start(id: none, kind: "section", start: "right", heads: "none",
                   opener: "main", number: none, label: none, title: "",
                   subtitle: none, facing: none, title-y: 104pt) = {
  if kind != "title" {
    if facing != none {
      pagebreak(weak: true, to: "even")
      mark(kind: "image")
      full-page-picture(facing)
      pagebreak()
    } else {
      pagebreak(weak: true, to: if start == "right" { "odd" } else { none })
    }
  }
  mark(kind: "start", id: id, heads: heads, head: title)
  page-mark(id)

  if kind == "title" {
    at-y(160pt, caps(title, size: 20pt, weight: 600, tracking: 0.04em))
  } else if kind == "part" {
    at-y(135pt, caps(label, size: 15.5pt, weight: 600, tracking: 0em))
    at-y(156pt, balanced(title, s => caps(s, size: 18.5pt, weight: 600, tracking: 0.04em), 170pt, 22pt))
  } else if kind == "epigraph" {
    v(from-top(187pt) - 0.8 * body-size)
  } else if kind == "contents" {
    at-y(77.5pt, caps(title, size: 13.5pt, weight: 600, tracking: 0.04em))
    v(from-top(125.5pt) - 0.8 * 10.35pt)
  } else if kind == "hidden" {
    // copyright, dedication and other pages with no visible title
  } else if opener == "back" {
    // Vellum's back-matter pages: a smaller title, nearer the top
    at-y(title-y, caps(title, size: 14.5pt, weight: 600, tracking: 0.04em))
    if subtitle != none { at-y(title-y + 17.4pt, caps(subtitle, size: 12pt, tracking: 0.01em)) }
    v(to-grid(from-top(title-y + if subtitle != none { 52pt } else { 59pt }) - 0.8 * body-size))
  } else {
    if number != none {
      if chapter-number == "numeral" {
        at-y(125.5pt, text(font: display, weight: 600, size: 33pt, number))
      } else {
        at-y(127pt, caps(number-label(number), size: 12.5pt, weight: 600, tracking: 0.12em))
      }
    }
    at-y(150.2pt, balanced(title, title-style, 232pt, 18.6pt))
    if subtitle != none {
      at-y(168.2pt, balanced(subtitle, s => caps(s, size: 12pt, tracking: 0.01em), 200pt, 14.1pt))
    }
    v(to-grid(from-top(259pt) - 0.8 * body-size))
  }
}

#let section-end() = mark(kind: "end")

// ------------------------------------------------------------ front matter

#let title-subtitle(s) = at-y(180.2pt, caps(s, size: 12pt, weight: 600, tracking: 0.02em))
#let title-author(s) = at-y(269.5pt, caps(s, size: 15.5pt, weight: 600, tracking: 0em))
#let title-logo(path) = place(top + center, dy: from-top(477.2pt), image(path, width: 0.7in))

#let copyright-text(body) = {
  set text(size: 9.2pt)
  set par(justify: false, first-line-indent: 0pt, leading: 13pt - 9.2pt, spacing: 20pt - 9.2pt)
  v(1fr)
  body
}

#let dedication(body) = {
  v(from-top(187pt) - 0.8 * body-size)
  align(center, text(style: "italic", body))
}

// The contents, with page numbers looked up from the section marks.
// Baseline-to-baseline distances are Vellum's.
#let contents(entries) = {
  let size = 10.35pt
  set text(size: size)
  set par(justify: false, first-line-indent: 0pt)
  let page-of(id) = {
    let m = query(<gw-mark>).find(m => m.value.kind == "start" and m.value.at("id", default: none) == id)
    if m == none { "" } else { str(m.location().page()) }
  }
  // `above`: baseline-to-baseline distance from the previous line, given
  // that line's descent
  let row(num, title, id, from, prev-descent) = block(
    above: from - prev-descent - 0.8 * size, below: 0pt, width: 100%,
    grid(columns: (1fr, auto), column-gutter: 8pt,
      {
        if num != none {
          box(width: 0pt, move(dx: -13pt, box(width: 9.5pt, align(right, text(size: 9.5pt, num + ".")))))
        }
        title
      },
      context text(font: display, weight: 500, size: 10.5pt, page-of(id)),
    ))
  pad(x: 21.6pt, {
    let prev = "first"
    for e in entries {
      let descent = if prev == "part" { 0.2 * 11.05pt } else { 0.2 * size }
      if e.kind == "part" {
        block(above: 22.6pt - descent - 0.8 * 9.35pt, below: 0pt,
          caps(e.label, size: 9.35pt, weight: 600, tracking: 0.017em))
        block(above: 12.4pt - 0.2 * 9.35pt - 0.8 * 11.05pt, below: 0pt,
          caps(e.title, size: 11.05pt, weight: 600, tracking: 0.015em))
        prev = "part"
      } else {
        let from = if prev == "first" { 0.8 * size + descent } else if prev == "part" { 15.8pt } else if e.kind == "top" and prev == "chapter" { 20.5pt } else { 13.75pt }
        row(if e.kind == "sub" { e.number } else { none }, e.title, e.id, from, descent)
        prev = if e.kind == "sub" { "chapter" } else { "top" }
      }
    }
  })
}

// ------------------------------------------------------------------ body

// A paragraph set a hair tighter or looser so a line moves, for the
// production check (print.yaml `adjust`, scripts/check_layout.py fix).
#let adjusted(how, body) = {
  let (tracking, spacing) = (
    tighten: (-0.06pt, 96%), tighter: (-0.12pt, 92%),
    loosen: (0.06pt, 104%), looser: (0.12pt, 108%),
  ).at(how, default: (0pt, 100%))
  set text(tracking: tracking, spacing: spacing)
  body
}

// A blank line. As a block (not spacing), so the next paragraph starts
// flush left, as in Vellum.
#let space-break() = block(above: gap, below: gap, height: body-size)

// "* * *" in the manuscript: the ornament, three asterisks or a blank line
#let scene-break() = if scene-style == "asterisks" {
  block(above: gap, below: gap, width: 100%, height: body-size, align(center, text(tracking: 0.6em, "*  *  *")))
} else if scene-style == "space" {
  space-break()
} else {
  on-grid(image("/images/print/ornament.png", width: 1.43in))
}

// The first paragraph of a chapter, when the design asks for its first
// line in small caps or a large first letter. filters/print.lua passes the
// paragraph's opening plain words (up to the first note, link or other
// markup) and the rest as content.
#let body-small-caps(s) = s.clusters().map(c => if c != upper(c) { text(size: 0.8em, upper(c)) } else { c }).join()

#let first-paragraph(words: (), italic: false, gap-after: true, rest: []) = context {
  let style(x) = if italic { emph(x) } else { x }
  let tail = if gap-after and rest != [] { [ ] + rest } else { rest }
  let n = words.len()
  if n == 0 or first-line == "plain" {
    par(style(words.join(" ")) + tail)
  } else if first-line == "small-caps" {
    // the most opening words whose small caps fit on the first line, then
    // letterspacing (up to 0.04 em) and the justified break fill it
    let track = 0.04em.to-absolute()
    let w(k) = measure(style(text(tracking: track, body-small-caps(words.slice(0, k).join(" "))))).width
    let fit = 0
    for k in range(1, n + 1) {
      if w(k) <= measure-w { fit = k } else { break }
    }
    if fit == 0 { fit = 1 }
    let lead = style(text(tracking: track, body-small-caps(words.slice(0, fit).join(" "))))
    if fit == n {
      par(lead + tail)
    } else {
      par(lead + linebreak(justify: true) + style(words.slice(fit).join(" ")) + tail)
    }
  } else {
    // a first letter three lines tall, in the title font, its top level
    // with the first line's capitals and its foot on the third baseline
    let lines = 3
    let first = words.at(0).clusters()
    let k = if first.at(0) in ("“", "‘", "\"", "'") and first.len() > 1 { 2 } else { 1 }
    let letter = first.slice(0, k).join()
    let words = (first.slice(k).join(),) + words.slice(1)
    let cap-of(f, s) = measure(text(font: f, size: s, top-edge: "cap-height", bottom-edge: "baseline", "H")).height
    let body-cap = cap-of(serif, body-size)
    let size = 100pt * (((lines - 1) * line-pitch + body-cap) / cap-of(display, 100pt))
    let cap = text(font: display, weight: 600, size: size, top-edge: "cap-height", bottom-edge: "baseline", letter)
    let cap-w = measure(cap).width + 3pt
    let narrow = measure-w - cap-w
    let height-of(k) = measure(block(width: narrow, par(justify: true, first-line-indent: 0pt,
      style(words.slice(0, k).join(" ")))), width: narrow).height
    let max-h = (lines - 1) * line-pitch + body-size + 0.5pt
    let fit = 1
    for j in range(1, words.len() + 1) {
      if height-of(j) <= max-h { fit = j } else { break }
    }
    let beside = style(words.slice(0, fit).join(" "))
    block(above: gap, below: gap, grid(columns: (cap-w, 1fr),
      move(dy: 0.8 * body-size - body-cap, cap),
      par(justify: true, first-line-indent: 0pt,
        if fit < words.len() { beside + linebreak(justify: true) } else { beside + tail })))
    if fit < words.len() {
      par(first-line-indent: 0pt, style(words.slice(fit).join(" ")) + tail)
    }
  }
}

#let centered(body) = {
  set par(first-line-indent: 0pt)
  align(center, body)
}

#let inline-image(path, width: auto) = on-grid(image(path, width: width))

// A quotation set off in the text gets Vellum's large gray quote mark.
#let pull-quote(body) = block(above: gap + line-pitch, below: gap + line-pitch, {
  let size = 12.07pt
  set text(size: size)
  set par(leading: line-pitch - size, spacing: line-pitch - size)
  pad(left: 29.1pt, right: 17.2pt, {
    place(top + left, dx: -27.8pt, dy: -1.6pt,
      text(font: display, weight: 600, size: 54pt, fill: luma(81%), top-edge: "cap-height", "“"))
    body
  })
})

// Quotations with a name under them: epigraphs, quote collections and
// closing passages. Distances from the Vellum book: 24.7 pt
// from the last line to the name, 41.3 pt from the name to the next quote.
#let quote-text(body) = pad(x: 17.25pt, {
  set par(first-line-indent: 0pt)
  body
})
#let quotation(body) = block(above: 32.4pt - 0.2 * 12pt - 0.8 * body-size,
  below: 41.3pt - 0.2 * 10.12pt - 0.8 * body-size, quote-text(body))
#let epigraph(body) = block(above: 0pt,
  below: 41.3pt - 0.2 * 10.12pt - 0.8 * body-size, quote-text(body))

#let attribution(body) = block(
  above: 24.7pt - 0.2 * body-size - 0.8 * 10.12pt, below: 0pt, width: 100%, {
    set par(justify: false)
    align(right, text(font: display, weight: 500, size: 10.12pt, tracking: 0.03em, upper[— #body]))
  })

#let subhead(s) = block(above: 41.8pt - 0.2 * body-size - 0.8 * 12pt,
  below: 32.4pt - 0.2 * 12pt - 0.8 * body-size,
  caps(s, size: 12pt, tracking: 0.027em))

// ----------------------------------------------------------------- notes

#let notes-group(title) = block(above: 34pt - 0.2 * 9.2pt - 0.8 * 12.5pt,
  below: 20pt - 0.2 * 12.5pt - 0.8 * 9.2pt, width: 100%,
  align(center, caps(title, size: 12.5pt, tracking: 0.02em)))

#let endnote(n, body) = {
  set text(size: 9.2pt)
  set par(leading: 12pt - 9.2pt, spacing: 12pt - 9.2pt, first-line-indent: 0pt)
  block(above: 12pt - 9.2pt, below: 12pt - 9.2pt, pad(right: 9pt, grid(
    columns: (13.8pt, 1fr), column-gutter: 4.6pt,
    align(right, n + "."), body)))
}
