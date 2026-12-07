# Build the book from the Markdown in manuscript/.
#   make epub    -> build/book.epub
#   make check   -> compare the built text with a reference EPUB in reference/ (an earlier edition)
#   make kobo    -> build/book.kepub.epub (Kobo's enhanced format, via kepubify)
#   make pdf     -> build/book-print-kdp.pdf and build/book-print-ingram.pdf (same line and page breaks)
#   make check-pdf -> page size, fonts, pictures, PDF/X and words of both PDFs, then the production check
#   make check-layout -> the production check alone: widows, orphans, split words and more
#   make studio  -> the visual editor at http://127.0.0.1:8795
#   make clean

FILES := $(addprefix manuscript/,$(shell grep -v '^\#' manuscript/order.txt))
# Sections marked editions="ebook" or editions="print" go only into that edition.
EBOOK_FILES := $(addprefix manuscript/,$(shell python3 -I scripts/sections.py ebook))
PRINT_FILES := $(addprefix manuscript/,$(shell python3 -I scripts/sections.py print))
EPUB  := build/book.epub
# An earlier edition to compare against: the first EPUB in reference/, if any
REF   := $(firstword $(wildcard reference/*.epub))
# The design setting in book.yaml: title font and case, chapter numbers,
# first lines and scene breaks (scripts/design.py)
DESIGN_CSS := build/design.css
TITLE_FONTS := $(shell python3 -I scripts/design.py files)

PANDOC_EPUB = pandoc --metadata-file=book.yaml $(EBOOK_FILES) \
	--from=markdown-smart-implicit_figures \
	--lua-filter=filters/book.lua \
	--css=styles/epub.css --css=$(DESIGN_CSS) \
	$(addprefix --epub-embed-font=,$(TITLE_FONTS)) \
	--epub-cover-image=images/cover.jpg \
	--epub-title-page=false \
	--split-level=2 --toc-depth=2 \
	--resource-path=.

PANDOC_PRINT = pandoc --metadata-file=book.yaml --metadata-file=print.yaml $(PRINT_FILES) \
	--from=markdown-smart-implicit_figures \
	--lua-filter=filters/book.lua \
	--lua-filter=filters/print.lua \
	--template=styles/print-pandoc.typ \
	--to=typst-smart

TYPST = typst compile --root . --font-path fonts
PRINT_IMAGES := $(wildcard images/print/*.png)

.PHONY: epub check clean studio kobo pdf pdf-kdp pdf-ingram check-pdf check-layout

epub: $(EPUB)

$(EPUB): $(FILES) book.yaml filters/book.lua styles/epub.css $(DESIGN_CSS) manuscript/order.txt
	@mkdir -p build
	$(PANDOC_EPUB) -o $@
	@echo "Built $@"

$(DESIGN_CSS): book.yaml scripts/design.py $(wildcard fonts/*)
	@mkdir -p build
	python3 -I scripts/design.py css > $@

KOBO := build/book.kepub.epub

kobo: $(KOBO)

$(KOBO): $(EPUB)
	kepubify -o $(KOBO) $(EPUB) >/dev/null
	@echo "Built $@"

# Print interior: Markdown -> Typst (build/print/book.typ) -> PDF.
# Typst lays out each file; Ghostscript then writes it as PDF/X-1a:2001 with
# every color turned to plain gray (black text prints as 100% K).
# The IngramSpark file keeps every line and page break of the KDP file and
# moves the text, running heads and page numbers at least 0.5 in inside the
# trim, as IngramSpark's guide asks (`--input target=ingram`).
pdf: pdf-kdp pdf-ingram
pdf-kdp: build/book-print-kdp.pdf
pdf-ingram: build/book-print-ingram.pdf

build/print/book.typ: $(FILES) book.yaml print.yaml filters/book.lua filters/print.lua styles/print-pandoc.typ manuscript/order.txt Makefile
	@mkdir -p build/print
	$(PANDOC_PRINT) -o $@

# keep the Typst PDFs (make would delete them as intermediate files)
.PRECIOUS: build/print/typst-%.pdf

build/print/typst-%.pdf: build/print/book.typ styles/print.typ $(PRINT_IMAGES)
	$(TYPST) --input target=$* $< $@

build/book-print-%.pdf: build/print/typst-%.pdf scripts/pdfx.sh scripts/pdfx/PDFX_def.ps scripts/finish_pdfx.py
	sh scripts/pdfx.sh $< $@
	@echo "Built $@"

check-pdf: build/book-print-kdp.pdf build/book-print-ingram.pdf $(EPUB)
	python3 -I scripts/check_print.py build/book-print-kdp.pdf build/book-print-ingram.pdf --epub $(EPUB)
	python3 -I scripts/check_layout.py build/print/typst-kdp.pdf

# Production check of the print interior (scripts/check_layout.py): pages
# left with a line or two, widows, orphans, words split across a page turn,
# stranded subheads, runts, hyphen ladders, loose lines. The report goes to
# build/layout.json; `check_layout.py fix ID` and `ignore ID` act on one.
check-layout: build/print/typst-kdp.pdf
	python3 -I scripts/check_layout.py

check: $(EPUB)
	@test -n "$(REF)" || { echo "No reference EPUB: put an earlier edition in reference/ to compare against."; exit 1; }
	python3 -I scripts/compare_text.py $(REF) $(EPUB)

studio:
	python3 studio/server.py --port 8795 --open

clean:
	rm -rf build
