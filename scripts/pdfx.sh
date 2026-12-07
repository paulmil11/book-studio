#!/bin/sh
# Rewrite a Typst PDF as a print-ready PDF/X-1a:2001 file.
#   sh scripts/pdfx.sh build/print/typst-kdp.pdf build/book-print-kdp.pdf
#
# Ghostscript turns every color into gray (black text prints as 100% K),
# drops link annotations (PDF/X allows none on the page),
# keeps pictures lossless at their own 300 dpi, embeds every font, and adds
# the PDF/X output intent from scripts/pdfx/PDFX_def.ps. Then finish_pdfx.py
# puts back the copy-and-search text of ligatures and sets each page's
# TrimBox.
# Needs Ghostscript 10 or later (brew install ghostscript) and pypdf and
# PyMuPDF (pip install pypdf pymupdf).
set -e
in="$1"; out="$2"
here=$(cd "$(dirname "$0")" && pwd)

# Ghostscript's own SWOP profile, wherever Ghostscript is installed
gsver=$(gs --version)
profile=""
for dir in /opt/homebrew/share/ghostscript /usr/local/share/ghostscript /usr/share/ghostscript; do
  if [ -f "$dir/$gsver/iccprofiles/default_cmyk.icc" ]; then
    profile="$dir/$gsver/iccprofiles/default_cmyk.icc"; break
  fi
done
if [ -z "$profile" ]; then
  echo "pdfx.sh: can't find Ghostscript's iccprofiles/default_cmyk.icc" >&2; exit 1
fi

gs -q -dBATCH -dNOPAUSE -dSAFER --permit-file-read="$profile" \
  -sDEVICE=pdfwrite -dPDFX=1 -dCompatibilityLevel=1.3 \
  -sColorConversionStrategy=Gray -sProcessColorModel=DeviceGray \
  -dEmbedAllFonts=true -dSubsetFonts=true -dPreserveAnnots=false \
  -dDownsampleGrayImages=false -dDownsampleMonoImages=false -dDownsampleColorImages=false \
  -dAutoFilterGrayImages=false -dGrayImageFilter=/FlateEncode \
  -dAutoFilterColorImages=false -dColorImageFilter=/FlateEncode \
  -sPDFXProfile="$profile" \
  -o "$out" "$here/pdfx/PDFX_def.ps" "$in"

# Put back the text of ligatures (fi, ff, ffi), which Ghostscript drops,
# and give every page a TrimBox
python3 "$here/finish_pdfx.py" "$in" "$out"
