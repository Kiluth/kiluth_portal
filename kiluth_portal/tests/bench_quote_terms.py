"""Terms and Conditions print on the quotation (SAL-QTN-2026-00009, Poom 10 Dec 2026),
on a LOCAL THROWAWAY bench. Never run against portal.kiluth.com.

	docker cp live.json <bench>:/tmp/quote-terms/   ({"doc": quotation, "customer": {...}, "address": {...}|null},
	                                                  read from the Portal)
	bench --site notify.localhost execute kiluth_portal.tests.bench_quote_terms.run

Prints the quotation four ways with the shipped "Quotation Print" format (inserted as a
"QT " copy, rolled back; documents are never saved): as read (Thai), in English, with
the terms empty, and with editor HTML terms. Each PDF must pass:
- the terms label and text print when terms is filled, and neither prints when empty;
- pdf_overlaps finds no overlapping glyphs (a letter over itself is synthetic bold).
wkhtmltopdf fetches print.bundle.css from host_name: run `bench serve --port 8000` first.
"""

import json
import os
import re
import unicodedata

import frappe

from kiluth_portal.tests.pdf_overlaps import glyphs, overlaps
from kiluth_portal.utils.money_docs import WORDS

D = "/tmp/quote-terms"
OUT = f"{D}/out"


def _norm(t):
	# pdfplumber gives sara am as nikhahit + sara aa; NFKC makes both sides the same.
	return re.sub(r"\s+", "", unicodedata.normalize("NFKC", t))


def _text(path):
	return _norm("".join(g[1] for g in glyphs(path)))


def _real_overlaps(path):
	# One weight per typeface is loaded, so wkhtmltopdf draws <strong> twice, a hair
	# apart: the same letter over itself is bold, not an overlap.
	return [o for o in overlaps(path) if o[2] != o[3]]


def run():
	from frappe.utils.pdf import get_pdf

	frappe.set_user("Administrator")
	frappe.clear_cache()
	frappe.local.conf.host_name = "http://notify.localhost:8000"
	os.makedirs(OUT, exist_ok=True)
	live = json.load(open(f"{D}/live.json", encoding="utf-8"))
	real_get_value = frappe.db.get_value

	def get_value(doctype, *args, **kw):
		if doctype == "Customer" and args:
			return frappe._dict(live["customer"]) if live["customer"] else None
		if doctype == "Address" and args:
			return frappe._dict(live["address"]) if live["address"] else None
		return real_get_value(doctype, *args, **kw)

	rows = json.load(open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "print_format.json")))
	fmt = next(r for r in rows if r["name"] == "Quotation Print")
	base = live["doc"]
	cases = [
		("th", {**base}, True),
		("en", {**base, "custom_doc_language": "English"}, True),
		("empty", {**base, "terms": None}, False),
		("html", {**base, "custom_doc_language": "English",
			"terms": '<div class="ql-editor read-mode"><p>Hosting is paid <strong>before</strong> go-live.</p>'
				"<ul><li>Maintenance Plan: optional, ฿6,000 a year</li><li>See kiluth.com/terms</li></ul></div>"}, True),
	]
	report = []
	frappe.db.get_value = get_value
	try:
		x = {**fmt, "name": "QT " + fmt["name"], "module": None, "standard": "No"}
		x.pop("modified", None)
		if frappe.db.exists("Print Format", x["name"]):
			frappe.delete_doc("Print Format", x["name"], force=True)
		frappe.get_doc(x).insert(ignore_permissions=True)
		for tag, data, want in cases:
			doc = frappe.get_doc(data)
			h = frappe.get_print(doc.doctype, doc.name, x["name"], doc=doc)
			h = re.sub(r"@font-face\s*{[^}]*https://portal\.kiluth\.com/[^}]*}", "", h)
			path = f"{OUT}/{doc.name}-{tag}.pdf"
			open(path, "wb").write(get_pdf(h))
			lang = "th" if (data.get("custom_doc_language") == "Thai") else "en"
			label = WORDS[lang]["conditions"]
			text = _text(path)
			has_label = _norm(label) in text or _norm(label).upper() in text
			has_terms = "kiluth.com/terms" in text
			report.append({"case": tag, "pdf": path, "pages": glyphs(path)[-1][0] if glyphs(path) else 0,
				"label": has_label, "terms_text": has_terms, "overlaps": len(_real_overlaps(path)),
				"pass": has_label == want and has_terms == want and not _real_overlaps(path)})
	finally:
		frappe.db.get_value = real_get_value
		frappe.db.rollback()
	print(json.dumps(report, ensure_ascii=False, indent=1))
	print("quote terms:", "PASS" if all(r["pass"] for r in report) else "FAIL")
