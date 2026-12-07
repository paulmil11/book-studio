#!/usr/bin/env python3
"""Print the manuscript files for one edition, in reading order.

  python3 scripts/sections.py ebook     # files for the EPUB
  python3 scripts/sections.py print     # files for the paperback

A section whose heading has editions="ebook" or editions="print" is left out
of the other edition, like Vellum's "include in ebook / print" switches.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'studio'))
import structure

edition = sys.argv[1]
out = []
for name in structure.order():
    _, _, _, attrs = structure.heading(structure.read(name))
    only = structure.get_kv(attrs, 'editions')
    if only in (None, '', edition):
        out.append(name)
print(' '.join(out))
