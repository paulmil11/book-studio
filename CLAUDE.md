# Book Studio

This repository is a book: the manuscript in `manuscript/` is the source of truth, and everything in `build/` is made from it. Edit the Markdown, never the build output.

## The studio

The author edits in Book Studio (`make studio`, http://127.0.0.1:8795; code in `studio/`). It writes the same Markdown files, so edits from you and from the studio mix freely. `studio/static/markdown.js` must read and write every manuscript file byte for byte. If you change the Markdown conventions, update it and run `node studio/test_roundtrip.mjs`.

## Reviewing

When asked to review, proofread, copy edit, comment on or suggest edits to a chapter, leave review items with `studio/review.py` rather than editing the text, so the author can accept or reject each one in the studio. Read the author's replies with `python3 studio/review.py list --all` before a new round, and `list --answered` for the ones waiting on you to make a change.

- `--type proofread` for errors with one right answer (typos, punctuation, quote marks); the default copy edit for judgment calls (style, wording, consistency, sources); `comment` for questions.
- This is the author's voice. Copy edits fix errors and consistency only. Don't rephrase or tighten sentences unless asked.
- A rejected suggestion is a decision. Don't suggest the same kind of change again.
- For a big round, make the edits on a branch, one kind of change per commit with the kind in the subject ("Proofread: fix typos"), then run `python3 studio/diff_review.py main <branch> --write` to turn them into suggestions. Don't merge the branch.

## House style (the defaults in studio/production.py)

- Curly quotes and apostrophes only.
- Dashes: a spaced en dash ( – ). Leave dashes inside other people's quotes alone.
- Ellipsis character: …
- Numbers: words up to one hundred, except money, percentages, ages and dates.
- Titles in Chicago title case, never typed in capitals. Capitals and small caps are the `design` setting in `book.yaml`.

## After any edit

Run `make epub && epubcheck build/book.epub`. Before a paperback goes to a printer, run `make pdf && make check-pdf`; both files should meet every check, and the production check lists layout problems with `python3 scripts/check_layout.py fix ID` to fix one without changing words.
