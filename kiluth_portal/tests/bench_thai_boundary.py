"""Glyphs drawn on top of each other at Thai/Latin boundaries, on a LOCAL THROWAWAY
bench. Prints a quotation, an invoice and a receipt in English and in Thai, with
Thai names and addresses next to brackets, digits, "/", "-", ",", "฿", plus
SAL-QTN-2026-00008 as saved on the Portal (read only, GET /api/resource). Each
print goes through wkhtmltopdf twice: as the layout is now (with its
<meta name="kiluth-pdf-dpi"> marker, utils/pdf_dpi.py: 300 dpi) and with the
marker taken out (the old 96 dpi output).
Then pdf_overlaps checks every line of every new PDF (must be 0) and lists
where the glyphs moved between old and new. Never run against portal.kiluth.com.

	docker cp qtn.json cust.json <bench>:/tmp/thai-boundary/   (SAL-QTN-2026-00008, optional)
	bench --site notify.localhost execute kiluth_portal.tests.bench_thai_boundary.run

PDFs go to /tmp/thai-boundary/out/. As in bench_money_docs: the money print
formats are inserted as "TB ..." copies and rolled back, the documents are
never saved, and wkhtmltopdf fetches print.bundle.css from host_name, so run
`bench serve --port 8000` first.
"""

import json
import os
import re

import frappe

from kiluth_portal.tests.pdf_overlaps import glyphs, overlaps

D = "/tmp/thai-boundary"
OUT = f"{D}/out"
DPI_META = re.compile(r"<meta[^>]*kiluth-pdf-dpi[^>]*>")
FORMATS = {"Quotation": "TB Quotation Print", "Sales Invoice": "TB Invoice Print", "Payment Entry": "TB Receipt"}

CUSTOMER = {
	"th": ({"custom_legal_name": "บริษัท ทดสอบ (ประเทศไทย) จำกัด", "custom_branch": "สาขา 00001", "tax_id": "0105599999999",
		"customer_primary_address": "TB-TH"},
		{"address_line1": "99/12 อาคาร A-1 (ชั้น 12), ถนนสุขุมวิท 21/3", "address_line2": "แขวงคลองเตยเหนือ",
		"city": "เขตวัฒนา", "state": "กรุงเทพมหานคร", "pincode": "10110"}),
	"en": ({"custom_legal_name": "Test (Thailand) Co., Ltd. / บริษัท ทดสอบ", "custom_branch": "Head Office",
		"tax_id": "0105599999999", "customer_primary_address": "TB-EN"},
		{"address_line1": "99/12 Building A-1 (12th Floor), Sukhumvit 21/3 Road", "address_line2": "Khlong Toei Nuea",
		"city": "Watthana, Bangkok", "state": None, "pincode": "10110"}),
}
# The July Wellness address as printed on Poom's PDF (the swarm user can't read Address).
Q8_ADDRESS = {"address_line1": "31/121 ซอยพุทธมณฑลสาย 2 ซอย 21", "address_line2": "แขวงศาลาธรรมสพน์",
	"city": "เขตทวีวัฒนา", "state": "กรุงเทพมหานคร", "pincode": "10170"}

ITEMS = [
	{"item_name": "ค่างานตั้งระบบ (ฟอร์ม) + กันสแปม", "qty": 3, "rate": 1350, "amount": 4050,
		"description": "<p>ตั้งระบบ 3 ชั่วโมง x 1,350 บาท (อ้างอิงสัญญา AGR-00003), งวดที่ 1/3 - 50%</p>"},
	{"item_name": "Website design (ออกแบบ) 5 หน้า/เดือน", "qty": 1, "rate": 6000, "amount": 6000,
		"description": "<p>ค่าโดเมน subithailand.com 1 ปี, ฿1,000/ปี; \"ทดสอบ\" [ทดสอบ] {ทดสอบ} 12:30น. 7%,ภาษี</p>"},
	{"item_name": "Maintenance Plan 1 ปี", "qty": 1, "rate": 1000, "amount": 1000,
		"description": "<p>บริการดูแล 1 ปี เริ่มหลังหมดประกัน 3 เดือน (Q1-Q4/2570), ส่วนลด-10%</p>"},
]


def _quotation(lang, name):
	return {"doctype": "Quotation", "name": name, "docstatus": 1, "quotation_to": "Customer", "party_name": "TB Customer",
		"transaction_date": "2026-12-09", "valid_till": "2027-01-08", "grand_total": 11050, "total": 11050,
		"custom_doc_language": lang, "items": ITEMS,
		"payment_schedule": [{"invoice_portion": 50, "payment_amount": 5525, "due_date": "2026-12-15"},
			{"invoice_portion": 50, "payment_amount": 5525, "due_date": "2027-01-15"}]}


def _invoice(lang, name):
	return {"doctype": "Sales Invoice", "name": name, "docstatus": 1, "customer": "TB Customer", "customer_name": "TB Customer",
		"posting_date": "2026-12-09", "due_date": "2026-12-16", "total": 11050, "grand_total": 11050,
		"custom_doc_language": lang, "items": ITEMS, "taxes": []}


def _receipt(lang, name, invoice):
	return {"doctype": "Payment Entry", "name": name, "docstatus": 1, "payment_type": "Receive", "party_type": "Customer",
		"party": "TB Customer", "party_name": "TB Customer", "posting_date": "2026-12-09", "mode_of_payment": "Bank Draft",
		"paid_amount": 11050, "reference_no": "KB-2569/12-001 (โอน)", "custom_doc_language": lang, "deductions": [],
		"references": [{"reference_doctype": "Sales Invoice", "reference_name": invoice, "allocated_amount": 11050}]}


def _moved(old, new):
	"""Where the glyphs moved between the old and the new render: the largest
	shift, and whether the text drawn is the same, glyph for glyph."""
	same_text = [g[1] for g in old] == [g[1] for g in new]
	pages = (max((g[0] for g in old), default=0), max((g[0] for g in new), default=0))
	if not same_text:
		return {"same_text_order": False, "pages": pages}
	dx = [abs(a[3] - b[3]) for a, b in zip(old, new)]
	dy = [abs(a[4] - b[4]) for a, b in zip(old, new)]
	return {"same_text_order": True, "pages": pages, "max_dx_pt": round(max(dx, default=0), 2),
		"max_dy_pt": round(max(dy, default=0), 2), "glyphs_moved_over_0.5pt": sum(1 for x in dx if x > 0.5)}


def run():
	from frappe.utils.pdf import get_pdf

	frappe.set_user("Administrator")
	frappe.clear_cache()
	frappe.local.conf.host_name = "http://notify.localhost:8000"
	os.makedirs(OUT, exist_ok=True)
	real_get_doc, real_get_value = frappe.get_doc, frappe.db.get_value
	now = {"customer": None, "address": None}
	invoices = {}

	def get_doc(*args, **kw):
		if len(args) == 2 and args[0] == "Sales Invoice" and args[1] in invoices:
			return real_get_doc(invoices[args[1]])
		return real_get_doc(*args, **kw)

	def get_value(doctype, *args, **kw):
		if doctype == "Customer" and args:
			return frappe._dict(now["customer"]) if now["customer"] else None
		if doctype == "Address" and args:
			return frappe._dict(now["address"]) if now["address"] else None
		return real_get_value(doctype, *args, **kw)

	jobs = []
	for code, lang in (("en", "English"), ("th", "Thai")):
		inv = _invoice(lang, f"TB-SINV-{code}")
		invoices[inv["name"]] = inv
		for doc in (_quotation(lang, f"TB-QTN-{code}"), inv, _receipt(lang, f"TB-PAY-{code}", inv["name"])):
			jobs.append((doc["name"], doc, *CUSTOMER[code]))
	if os.path.exists(f"{D}/qtn.json"):
		q8 = json.load(open(f"{D}/qtn.json"))["data"]
		cust = json.load(open(f"{D}/cust.json"))["data"]
		jobs.append(("SAL-QTN-2026-00008", q8, cust, Q8_ADDRESS))
		jobs.append(("SAL-QTN-2026-00008-english", {**q8, "custom_doc_language": "English"}, cust, Q8_ADDRESS))

	frappe.get_doc, frappe.db.get_value = get_doc, get_value
	rows = json.load(open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "print_format.json")))
	report = []
	try:
		for r in rows:
			r = {**r, "name": "TB " + r["name"], "module": None, "standard": "No"}
			r.pop("modified", None)
			if frappe.db.exists("Print Format", r["name"]):
				frappe.delete_doc("Print Format", r["name"], force=True)
			real_get_doc(r).insert(ignore_permissions=True)
		for out, data, customer, address in jobs:
			now["customer"], now["address"] = customer, address
			doc = real_get_doc(data)
			html = frappe.get_print(doc.doctype, doc.name, FORMATS[doc.doctype], doc=doc)
			# The bench's "Redesign" print style points unused @font-face rules at the live Portal.
			html = re.sub(r"@font-face\s*{[^}]*https://portal\.kiluth\.com/[^}]*}", "", html)
			has_meta = bool(DPI_META.search(html))
			for kind, page in (("new", html), ("old", DPI_META.sub("", html))):
				open(f"{OUT}/{out}-{kind}.pdf", "wb").write(get_pdf(page))
			new, old = f"{OUT}/{out}-new.pdf", f"{OUT}/{out}-old.pdf"
			found_new, found_old = overlaps(new), overlaps(old)
			report.append({"doc": out, "language": data.get("custom_doc_language"), "dpi_meta": has_meta,
				"overlaps_new": len(found_new), "overlaps_old": len(found_old), "new_detail": found_new,
				"old_detail": [o[:6] for o in found_old], "moved": _moved(glyphs(old), glyphs(new))})
	finally:
		frappe.get_doc, frappe.db.get_value = real_get_doc, real_get_value
		frappe.db.rollback()

	json.dump(report, open(f"{OUT}/report.json", "w"), ensure_ascii=False, indent=1)
	for r in report:
		print(f"{r['doc']:<28} {r['language']:<8} meta={r['dpi_meta']} overlaps old={r['overlaps_old']} new={r['overlaps_new']} moved={r['moved']}")
		for o in r["new_detail"]:
			print("   NEW OVERLAP", o)
	bad = sum(r["overlaps_new"] for r in report) + sum(1 for r in report if not r["dpi_meta"])
	print("RESULT", "PASS" if not bad else "FAIL", f"{len(report)} prints, {sum(r['overlaps_new'] for r in report)} overlaps in the new PDFs")
	return "PASS" if not bad else "FAIL"
