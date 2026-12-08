"""wkhtmltopdf at 300 dpi for the money layout (quotation, invoice, receipt).

wkhtmltopdf lays a line out with glyph widths rounded to whole pixels at its
default 96 dpi, then draws each text run at the font's true widths. A Latin run
so ends up to 2 pt past the spot where the next run (a Thai span) starts:
"0105 5682 0019 9 (" ran into "สำนักงานใหญ่" (SAL-QTN-2026-00008, 9 Dec 2026).
At 300 dpi the rounding is too small to see (bench_thai_boundary: 0 overlaps).

Frappe's get_pdf has no dpi setting, and Frappe 16 turns off pdfkit's
<meta name="pdfkit-..."> options on purpose (FrappePDFKit), so HTML can't pass
wkhtmltopdf options. This wraps frappe.utils.pdf.prepare_options instead: when
the HTML carries MARK, it adds dpi=300 and nothing else. The marker has no
value, so text in a document can at most switch that one setting on.
`kiluth_money_dpi()` (utils/jinja.py) installs the wrapper and prints the
marker in the same call, so a page with the marker always has the wrapper in
its process. Other prints don't carry the marker and are unchanged.
"""

import re

DPI = "300"
MARK = '<meta name="kiluth-pdf-dpi">'
_MARK = re.compile(r"<meta\s[^>]*name=[\"']kiluth-pdf-dpi[\"']")


def wants_dpi(html) -> bool:
	return bool(_MARK.search(html or ""))


def install():
	"""Wrap frappe.utils.pdf.prepare_options once per process."""
	from frappe.utils import pdf

	if getattr(pdf.prepare_options, "kiluth_dpi", False):
		return
	original = pdf.prepare_options

	def prepare_options(html, options):
		html, options = original(html, options)
		if wants_dpi(html):
			options["dpi"] = DPI
		return html, options

	prepare_options.kiluth_dpi = True
	pdf.prepare_options = prepare_options


def marker() -> str:
	install()
	return MARK
