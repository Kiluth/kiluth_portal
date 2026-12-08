"""Find glyphs drawn on top of each other in a PDF: on one text line, a glyph that
starts more than `tol` pt before the one to its left ends. Uses each glyph's
advance box (pdfplumber x0/x1), so it measures where the PDF places the glyphs,
not their ink. Thai marks that sit above or below a letter (Unicode category Mn)
are left out: they are meant to share the letter's space.

	python3 kiluth_portal/tests/pdf_overlaps.py a.pdf b.pdf ...

Needs pdfplumber (in the bench env). Written for the Thai/Latin boundary bug
(SAL-QTN-2026-00008, 9 Dec 2026: "9 (ส" drawn on top of each other).
"""

import os
import sys
import unicodedata


def _lines(chars, gap=1.0):
	"""Group glyphs by baseline (the y of the text matrix), so a Thai run and a
	Latin run with different ascents still count as one line."""
	rows = []
	for c in sorted(chars, key=lambda c: (-c["matrix"][5], c["x0"])):
		y = c["matrix"][5]
		if rows and abs(rows[-1][0] - y) <= gap:
			rows[-1][1].append(c)
		else:
			rows.append((y, [c]))
	return [sorted(r, key=lambda c: c["x0"]) for _, r in rows]


FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public", "fonts")
FONT_FILES = {"Theinhardt-Regular": "theinhardt-regular-webfont.ttf", "IBMPlexSansThai-Regular": "IBMPlexSansThai-Regular.ttf"}


class Kerning:
	"""The font's own pair kerning (GPOS pair adjustment), in em, for a pair of
	characters. Unknown fonts kern nothing, so every overlap in them counts."""

	def __init__(self):
		self.fonts = {}

	def _load(self, name):
		from fontTools.ttLib import TTFont

		f = FONT_FILES.get(name)
		if not f:
			return None
		t = TTFont(os.path.join(FONTS, f))
		cmap, upm, pairs, classes = t.getBestCmap(), t["head"].unitsPerEm, {}, []
		for lookup in t["GPOS"].table.LookupList.Lookup:
			for st in lookup.SubTable:
				st = st.ExtSubTable if lookup.LookupType == 9 else st
				if getattr(st, "LookupType", lookup.LookupType) != 2:
					continue
				if st.Format == 1:
					for g1, ps in zip(st.Coverage.glyphs, st.PairSet):
						for pv in ps.PairValueRecord:
							pairs.setdefault((g1, pv.SecondGlyph), getattr(pv.Value1, "XAdvance", 0) or 0)
				else:
					classes.append(st)
		return cmap, upm, pairs, classes

	def em(self, fontname, left, right):
		name = fontname.split("+")[-1]
		if name not in self.fonts:
			self.fonts[name] = self._load(name)
		font = self.fonts[name]
		if not font:
			return 0.0
		cmap, upm, pairs, classes = font
		g1, g2 = cmap.get(ord(left[0])), cmap.get(ord(right[0]))
		if (g1, g2) in pairs:
			return pairs[(g1, g2)] / upm
		for st in classes:
			if g1 in st.Coverage.glyphs:
				c1 = st.ClassDef1.classDefs.get(g1, 0)
				c2 = st.ClassDef2.classDefs.get(g2, 0)
				v = getattr(st.Class1Record[c1].Class2Record[c2].Value1, "XAdvance", 0) or 0
				if v:
					return v / upm
		return 0.0


def overlaps(path, tol=0.5):
	"""[(page, overlap_pt, left_char, right_char, x, y, line_text)] for one PDF.

	Two glyphs overlap when the right one starts more than `tol` pt before the
	left one ends. Inside one font a pair like "Ta" or "AY" is set closer on
	purpose (the font's kerning, up to 0.23 em in Theinhardt), so that amount is
	allowed for that pair; where the font changes, nothing is."""
	import pdfplumber

	kern = Kerning()
	found = []
	with pdfplumber.open(path) as pdf:
		for n, page in enumerate(pdf.pages, 1):
			chars = [c for c in page.chars if c["text"].strip() and unicodedata.category(c["text"][0]) not in ("Mn", "Me")]
			for line in _lines(chars):
				for a, b in zip(line, line[1:]):
					over = a["x1"] - b["x0"]
					if a["fontname"] == b["fontname"]:
						over += kern.em(a["fontname"], a["text"], b["text"]) * a["size"]
					if over > tol:
						text = "".join(c["text"] for c in line)
						found.append((n, round(over, 2), a["text"], b["text"], round(b["x0"], 1), round(b["top"], 1), text))
	return found


def glyphs(path):
	"""[(page, text, fontname, x0, top)] in drawing order, to compare two renders."""
	import pdfplumber

	with pdfplumber.open(path) as pdf:
		return [(n, c["text"], c["fontname"].split("+")[-1], c["x0"], c["top"])
			for n, page in enumerate(pdf.pages, 1) for c in page.chars]


if __name__ == "__main__":
	total = 0
	for f in sys.argv[1:]:
		found = overlaps(f)
		total += len(found)
		print(f"{f}: {len(found)} overlaps")
		for o in found:
			print("  ", o)
	sys.exit(1 if total else 0)
