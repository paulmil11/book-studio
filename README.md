# Book Studio

Write, review, design and publish a book from plain text files, on your own computer.

Each chapter is a Markdown file, so every change is a saved version you can read, compare and undo. Book Studio is a page in your browser that shows each chapter set the way it will be printed, and you type straight into it. When the book is ready, one click builds an EPUB that every major store accepts and print-ready PDFs for Amazon KDP and IngramSpark. Before either goes anywhere, it checks them the way the stores and a careful typesetter would.

It was built for [Paul Millerd](https://pmillerd.com)'s book *Good Work*, to replace Vellum. This repository is the tool with a short sample book in place of his, so you can try everything on the first day and then swap in your own chapters.

![Book Studio with a chapter open, and a comment and a suggested edit in the Review panel](docs/studio.png)

![Two facing pages of the sample book's paperback, as the print build lays them out](docs/paperback.png)

## What it does

- **Edit on the page.** Click any paragraph and type. Bold, italics, links, source notes and scene breaks are in the toolbar. Changes save to the Markdown files as you type.
- **House style as you type.** Straight quotes become curly, "..." becomes …, and a hyphen between spaces becomes a spaced en dash. Anything else the house style rules catch, like a number under one hundred written as digits, is underlined; click it to fix it or keep it.
- **Review.** Comments and suggested edits sit on the page, from an editor or from an AI assistant, and nothing changes until you accept it. Each has a type: a proofread has one right answer, a copy edit is a judgment call, a comment is a question. Go through them in a full-screen pile, one at a time.
- **Find and replace** across one chapter or the whole book, with every match listed before anything changes.
- **History.** Every saved version of the whole book: who made it, which chapters changed, word-by-word differences, restoring a chapter, and naming a version ("Sent to my editor").
- **Design.** Title font, capitals or small caps, how chapter numbers read, a large first letter or small caps on each chapter's first line, scene-break style, and for print the body font and page size. The page changes as you choose, and both editions follow.
- **Organize.** Drag chapters to reorder them. Add any section a book needs: title page, copyright, dedication, contents, parts, epigraph pages, chapters, epilogue, acknowledgments, notes and more. Keep a passage in the ebook only or the print book only.
- **Preview.** The ebook paginated like a phone, a Kindle or an iPad, and the paperback as facing pages.
- **Publish.** Four steps, each showing where it stands: finish the words, build and check the ebook, build and check the paperback, then send each store its file and record which version it got.

## The production check

Every print build is checked twice. First against the printers' rules: page size, PDF/X-1a, embedded fonts, picture resolution, gray-only color, margins, and an even page count. Then the way a proofreader marks page proofs:

| Problem | |
|---|---|
| A chapter's last page holding only a line or two | fix |
| A widow or an orphan | fix |
| A word split across a page turn | fix |
| A subhead or scene break stranded at the foot of a page | fix |
| A word split between facing pages | look |
| A runt (one short word alone on a paragraph's last line) | look |
| Three or more lines in a row ending in a hyphen | look |
| A line with word gaps far wider than the rest of the book | look |
| The same word starting or ending three lines in a row | look |

For each one the Publish page shows the spread with the spot boxed in red. **Fix it** sets that paragraph, or a few around it, a hair tighter or looser until the line moves, rebuilds, and keeps the change only if the book has fewer problems after it. It never changes a word. **Fine as is** stops it coming back.

The sample book's first build has one problem to fix, a scene break stranded at the foot of a page, so you can try it.

## Get started

You need Python 3, [Pandoc](https://pandoc.org), [Typst](https://typst.app), Ghostscript, [EPUBCheck](https://www.w3.org/publishing/epubcheck/), and three Python libraries for the print checks. On a Mac with Homebrew:

```bash
brew install pandoc typst ghostscript epubcheck kepubify
```

```bash
pip3 install pypdf pymupdf numpy
```

`kepubify` is only for the Kobo file. If the Python that has these libraries isn't the first `python3` on your path, set `BOOK_PYTHON` to it.

Then:

```bash
make studio
```

This opens the studio at http://127.0.0.1:8795. It listens only on your own computer. The studio itself needs nothing beyond Python's standard library.

From the command line:

```bash
make epub
```

```bash
make pdf
```

```bash
make check-pdf
```

`make epub` writes `build/book.epub` and `make kobo` writes `build/book.kepub.epub`. `make pdf` writes `build/book-print-kdp.pdf` and `build/book-print-ingram.pdf`. The two print files have the same lines on the same pages; the IngramSpark one keeps everything 0.5 in inside the trim, as IngramSpark asks. `make check-pdf` runs both checks above. Put an earlier edition's EPUB in `reference/` and `make check` lists every word that changed since.

## Make it your book

1. Replace the files in `manuscript/` with your chapters, and list them in reading order in `manuscript/order.txt`. Or start from the sample and use **Add section** in the studio.
2. Set the title, author, publisher and ISBN in `book.yaml`, and the look under `design:` (or in the studio's Design panel).
3. Put pictures in `images/`, a 300 dpi grayscale copy of each in `images/print/`, and list the print sizes in `print.yaml`. Replace `images/cover.jpg` with your ebook cover.
4. Start a fresh history: `rm -rf .git && git init`, then save your first version.

### Writing in these files

- Italics are `*like this*` and bold is `**like this**`.
- A chapter starts with `## Chapter Title {.chapter number="3"}` and a part with `# Part Title {.part number="I" label="Part One"}`. Type titles in title case; capitals and small caps are a design setting.
- A source note goes right after the sentence, `like this.[^ch03-1]`, with the note itself at the bottom of the chapter file: `[^ch03-1]: Author, Title, Publisher, 2024.` The build numbers notes per chapter and gathers them in the Notes section.
- An aside at the foot of the page is `^\*^` in the text, plus a `::: chapter-footnote` block at the end of the chapter.
- A scene break is `* * *`.
- To keep a passage in one edition, wrap it in `::: ebook-only` or `::: print-only` and close it with `:::`.

## Working with an AI assistant

Review notes live in `review/<chapter>.json` next to the manuscript, so they're saved with every version. An assistant such as Claude Code adds them with `studio/review.py`, and they appear in the studio within a few seconds:

```bash
python3 studio/review.py comment ch02 --quote "a whole round of edits" --text "Is this true for a long book?"
python3 studio/review.py suggest ch02 --quote "recieve" --replace "receive" --type proofread --text "Typo."
python3 studio/review.py list --answered
```

Quotes are the text as a reader sees it. `list --answered` shows the items you've replied to, so the assistant can make the changes you asked for. A round of edits made on a git branch can become suggestions instead of being merged: `python3 studio/diff_review.py main my-edits --write`. `CLAUDE.md` has the conventions an assistant should follow.

## Where things are

| Path | What it holds |
|---|---|
| `manuscript/` | The book, one file per section; `order.txt` sets the reading order |
| `review/` | Comments and suggested edits for each chapter |
| `book.yaml` | Title, author and the other book details, the design settings, ebook picture sizes |
| `print.yaml` | Print picture sizes, section page settings, and the production check's adjustments |
| `images/`, `fonts/` | Pictures, and the three open-licensed fonts (see `fonts/README.md`) |
| `styles/epub.css`, `filters/book.lua` | The ebook's design, and the filter both builds run |
| `styles/print.typ`, `filters/print.lua` | The paperback's page design, and its Typst conversion |
| `scripts/` | Design settings, the printers' check, the production check, the PDF/X step, the word compare |
| `studio/` | The studio: `server.py`, the review and production tools, and the page in `static/` |

## License

The code and the sample book are under the MIT License. The fonts are under the SIL Open Font License 1.1, which allows using them in books you sell.
