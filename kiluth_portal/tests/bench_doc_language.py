"""The document Language on a LOCAL THROWAWAY bench: pre-fill on save, a set value
kept, copy-through quotation -> sales order -> invoice -> payment, the migration,
one quotation printed in each language, and a Language change after submit (allowed,
noted in the timeline, totals/lines/ledger untouched). Makes up a company, customers and documents,
then rolls everything back. Never run this against portal.kiluth.com.

	bench --site notify.localhost execute kiluth_portal.tests.bench_doc_language.run

PDFs go to /tmp/doc-language/ in the container. wkhtmltopdf fetches print.bundle.css
from host_name, so run `bench serve --port 8000` first. The bench has no chart of
accounts, so ERPNext's own controller steps are switched off (as in bench_no_vat);
Frappe's save and the doc_events hooks still run, which is where the rule lives.
"""

import os
import re

import frappe

from kiluth_portal.patches.v2026 import set_doc_language as patch

COMPANY, ABBR = "E2E Lang Co", "E2EL"
TICKED, PLAIN = "E2E Lang Thai Client", "E2E Lang Client"
F = "custom_doc_language"
OUT = "/tmp/doc-language"
STEPS = ("before_validate", "validate", "before_insert", "before_save", "on_update", "after_insert",
         "before_submit", "on_submit", "before_cancel", "on_cancel", "on_update_after_submit",
         "before_update_after_submit", "set_missing_values")
TH = {"item_code": "SOFTWARE", "item_name": "ค่าบริการออกแบบเว็บไซต์", "description": "<p>ออกแบบหน้าจอ 5 หน้า</p>"}
EN = {"item_code": "SOFTWARE", "item_name": "Website design", "description": "<p>Five screens</p>"}


def _controllers():
	from erpnext.accounts.doctype.payment_entry.payment_entry import PaymentEntry
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice
	from erpnext.selling.doctype.quotation.quotation import Quotation
	from erpnext.selling.doctype.sales_order.sales_order import SalesOrder
	return Quotation, SalesOrder, SalesInvoice, PaymentEntry


def _line(base, rate=1000, **extra):
	return {**base, "qty": 1, "rate": rate, "amount": rate, "uom": "Nos", **extra}


def _fields(doctype, lines, customer=PLAIN, **extra):
	d = {"doctype": doctype, "company": COMPANY, "currency": "THB", "conversion_rate": 1, "items": lines}
	if doctype == "Quotation":
		d.update(quotation_to="Customer", party_name=customer, transaction_date="2026-12-08", valid_till="2027-01-07")
	elif doctype == "Sales Order":
		d.update(customer=customer, transaction_date="2026-12-08", delivery_date="2026-12-31")
	elif doctype == "Sales Invoice":
		d.update(customer=customer, posting_date="2026-12-08", due_date="2026-12-15")
	d.update(extra)
	return d


def _loose(doc):
	doc.flags.ignore_links = doc.flags.ignore_mandatory = doc.flags.ignore_permissions = True
	return doc


def _new(fields):
	doc = _loose(frappe.get_doc(fields))
	doc.insert()
	return doc


def _write(fields, docstatus):
	"""An old document, written straight to the database as it sits on the live Portal."""
	doc = frappe.get_doc(fields)
	doc.docstatus = docstatus
	doc.set_new_name()
	doc.db_insert()
	for i, row in enumerate(doc.get_all_children(), 1):
		row.name, row.parent, row.docstatus, row.idx = frappe.generate_hash(length=10), doc.name, docstatus, i
		row.db_insert()
	return doc.name


def _pdf(doc, name):
	from frappe.utils.pdf import get_pdf

	html = frappe.get_print(doc.doctype, doc.name, "Quotation Print", doc=doc)
	# The bench's "Redesign" print style points its unused @font-face rules at the live
	# Portal's /files/; drop them so the bench never calls the Portal. The layout's own
	# fonts are inline (money_docs.fonts_css).
	html = re.sub(r"@font-face\s*{[^}]*https://portal\.kiluth\.com/[^}]*}", "", html)
	open(f"{OUT}/{name}.html", "w").write(html)
	pdf = get_pdf(html)
	open(f"{OUT}/{name}.pdf", "wb").write(pdf)
	return len(pdf)


def run():
	frappe.set_user("Administrator")
	frappe.local.conf.host_name = "http://notify.localhost:8000"
	os.makedirs(OUT, exist_ok=True)
	out = []
	saved = {c: {s: c.__dict__[s] for s in STEPS if s in c.__dict__} for c in _controllers()}
	for c in saved:
		for s in STEPS:
			setattr(c, s, lambda self, *a, **k: None)
	real_commit = frappe.db.commit
	frappe.db.commit = lambda *a, **k: None  # keep everything inside one rolled-back transaction
	try:
		c = frappe.new_doc("Company")
		c.name = c.company_name = COMPANY
		c.abbr, c.default_currency, c.country = ABBR, "THB", "Thailand"
		c.db_insert()
		for name, tick in ((TICKED, 1), (PLAIN, 0)):
			frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company",
				"custom_unique_email_id": f"{name.lower().replace(' ', '-')}@e2e.local"}).insert(ignore_permissions=True)
			frappe.db.set_value("Customer", name, "custom_thai_documents", tick)

		# 1. Pre-fill on save.
		q_th = _new(_fields("Quotation", [_line(TH)]))
		out.append(("Thai lines -> Thai", q_th.get(F) == "Thai", q_th.get(F)))
		q_en = _new(_fields("Quotation", [_line(EN)]))
		out.append(("English lines -> English", q_en.get(F) == "English", q_en.get(F)))
		q_mix = _new(_fields("Quotation", [_line(EN), _line(TH)]))
		out.append(("mixed lines -> Thai", q_mix.get(F) == "Thai", q_mix.get(F)))
		q_tick = _new(_fields("Quotation", [_line(EN)], customer=TICKED))
		out.append(("customer tick ignored for new docs", q_tick.get(F) == "English", q_tick.get(F)))

		# 2. A set value is never overwritten.
		q_set = _new(_fields("Quotation", [_line(TH)], **{F: "English"}))
		out.append(("English set on Thai lines is kept on insert", q_set.get(F) == "English", q_set.get(F)))
		q_en.set(F, "Thai")
		_loose(q_en).save()
		out.append(("changed to Thai, kept on save", frappe.db.get_value("Quotation", q_en.name, F) == "Thai", None))

		# 3. Copy-through: quotation (Thai) -> sales order -> invoice -> payment, all English lines.
		so = _new(_fields("Sales Order", [_line(EN, prevdoc_docname=q_th.name)]))
		out.append(("sales order copies its quotation", so.get(F) == "Thai", so.get(F)))
		si = _new(_fields("Sales Invoice", [_line(EN, sales_order=so.name, so_detail=so.items[0].name)]))
		out.append(("invoice copies its sales order", si.get(F) == "Thai", si.get(F)))
		pe = _new({"doctype": "Payment Entry", "payment_type": "Receive", "company": COMPANY, "party_type": "Customer",
			"party": PLAIN, "posting_date": "2026-12-09", "paid_amount": 1000, "received_amount": 1000,
			"references": [{"reference_doctype": "Sales Invoice", "reference_name": si.name, "allocated_amount": 1000}]})
		out.append(("payment copies its invoice", pe.get(F) == "Thai", pe.get(F)))
		pe_lines = _new({"doctype": "Payment Entry", "payment_type": "Receive", "company": COMPANY, "party_type": "Customer",
			"party": PLAIN, "posting_date": "2026-12-09", "paid_amount": 1000, "received_amount": 1000,
			"references": [{"reference_doctype": "Sales Invoice",
				"reference_name": _write(_fields("Sales Invoice", [_line(TH)]), 1), "allocated_amount": 1000}]})
		out.append(("payment of an invoice with no Language reads its lines", pe_lines.get(F) == "Thai", pe_lines.get(F)))
		# ERPNext's own "Create > Sales Order" mapping carries the field (same fieldname).
		from frappe.model.mapper import get_mapped_doc
		mapped = get_mapped_doc("Quotation", q_th.name, {"Quotation": {"doctype": "Sales Order"},
			"Quotation Item": {"doctype": "Sales Order Item", "field_map": {"parent": "prevdoc_docname"}}})
		out.append(("the mapper copies Language", mapped.get(F) == "Thai", mapped.get(F)))

		# 4. Migration: old documents keep their output.
		old = {
			"submitted, ticked customer": (_write(_fields("Sales Invoice", [_line(EN)], customer=TICKED), 1), "Sales Invoice", "Thai"),
			"submitted, plain customer": (_write(_fields("Sales Invoice", [_line(TH)]), 1), "Sales Invoice", "English"),
			"cancelled quotation, plain": (_write(_fields("Quotation", [_line(TH)]), 2), "Quotation", "English"),
			"draft, ticked customer": (_write(_fields("Quotation", [_line(EN)], customer=TICKED), 0), "Quotation", "Thai"),
			"draft, plain customer (left empty)": (_write(_fields("Quotation", [_line(TH)]), 0), "Quotation", None),
		}
		before = {k: frappe.db.get_value(dt, n, "modified") for k, (n, dt, _) in old.items()}
		patch.execute()
		for k, (n, dt, want) in old.items():
			got = frappe.db.get_value(dt, n, F) or None
			out.append((f"migration: {k} -> {want}", got == want, got))
			out.append((f"migration: {k} keeps modified", frappe.db.get_value(dt, n, "modified") == before[k], None))

		# 5. One quotation, printed in each language.
		lines = [_line(EN, rate=60000, item_name="Website design", description="<p>Design for 5 pages: home, about, services, blog, contact.</p>"),
			_line(TH, rate=25000, item_name="ระบบจองคิวออนไลน์", description="<p>ลูกค้าจองเวลาผ่านเว็บไซต์ พร้อมอีเมลยืนยัน</p>")]
		name = _write(_fields("Quotation", lines, customer=PLAIN, grand_total=85000, total=85000,
			payment_schedule=[{"invoice_portion": 50, "payment_amount": 42500, "due_date": "2026-12-15"},
				{"invoice_portion": 50, "payment_amount": 42500, "due_date": "2027-01-15"}]), 1)
		for lang in ("English", "Thai"):
			frappe.db.set_value("Quotation", name, F, lang)
			size = _pdf(frappe.get_doc("Quotation", name), f"quotation-{lang.lower()}")
			out.append((f"PDF in {lang}", size > 10000, size))
		# A script the fonts don't cover, for the note (not a deliverable).
		cjk = _write(_fields("Quotation", [_line(EN, item_name="ウェブサイト制作 网站设计", rate=1000)], grand_total=1000), 1)
		frappe.db.set_value("Quotation", cjk, F, "English")
		_pdf(frappe.get_doc("Quotation", cjk), "font-check-cjk")

		# 6. Change after submit (print only): allowed, noted in the timeline, nothing else moves.
		# ERPNext's own after-submit steps for the invoice and payment run for real here (they
		# decide whether to repost the ledger); the other controllers stay switched off.
		from erpnext.accounts.doctype.payment_entry.payment_entry import PaymentEntry
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice
		for cls in (SalesInvoice, PaymentEntry):
			for step in ("on_update_after_submit", "before_update_after_submit"):
				if step in saved[cls]:
					setattr(cls, step, saved[cls][step])
		skip = {F, "modified", "modified_by", "_seen"}  # _seen: Frappe's "viewed by" list, set on any open

		def snapshot(dt, name):
			meta = frappe.get_meta(dt)
			head = {k: v for k, v in frappe.db.get_value(dt, name, "*", as_dict=True).items() if k not in skip}
			kids = {t.options: [{k: v for k, v in r.items() if k not in skip}
				for r in frappe.get_all(t.options, filters={"parent": name, "parenttype": dt}, fields=["*"], order_by="idx")]
				for t in meta.get_table_fields()}
			ledger = {led: [{k: v for k, v in r.items() if k not in ("modified",)}
				for r in frappe.get_all(led, filters={"voucher_no": name}, fields=["*"], order_by="name")]
				for led in ("GL Entry", "Payment Ledger Entry")}
			return head, kids, ledger

		def ledger_rows(dt, name, amount):
			for led, extra in (("GL Entry", {"debit": amount, "credit": 0, "account": f"Debtors - {ABBR}",
					"party_type": "Customer", "party": PLAIN}),
				("Payment Ledger Entry", {"amount": amount, "account": f"Debtors - {ABBR}", "party_type": "Customer",
					"party": PLAIN, "against_voucher_type": dt, "against_voucher_no": name})):
				frappe.get_doc({"doctype": led, "company": COMPANY, "posting_date": "2026-12-08",
					"voucher_type": dt, "voucher_no": name, **extra}).db_insert()

		th_lines = [_line(TH, rate=11050)]
		subs = {
			"Quotation": _write(_fields("Quotation", th_lines, grand_total=11050, total=11050, **{F: "English"}), 1),
			"Sales Order": _write(_fields("Sales Order", th_lines, grand_total=11050, total=11050, **{F: "English"}), 1),
			"Sales Invoice": _write(_fields("Sales Invoice", th_lines, grand_total=11050, total=11050,
				outstanding_amount=11050, **{F: "English"}), 1),
			"Payment Entry": _write({"doctype": "Payment Entry", "payment_type": "Receive", "company": COMPANY,
				"party_type": "Customer", "party": PLAIN, "posting_date": "2026-12-09", "paid_amount": 11050,
				"received_amount": 11050, F: "English"}, 1),
		}
		for dt, name in subs.items():
			ledger_rows(dt, name, 11050)
		reposts = frappe.db.count("Repost Accounting Ledger")
		for dt, name in subs.items():
			before = snapshot(dt, name)
			doc = _loose(frappe.get_doc(dt, name))
			doc.set(F, "Thai")
			try:
				doc.save()
				err = None
			except Exception as e:  # noqa: BLE001 - report, don't stop the run
				err = repr(e)
			out.append((f"{dt} submitted: English -> Thai allowed", err is None and frappe.db.get_value(dt, name, F) == "Thai", err))
			notes = frappe.get_all("Comment", filters={"reference_doctype": dt, "reference_name": name, "comment_type": "Info"},
				fields=["content", "comment_email"])
			want = "Changed the print Language after submit, from English to Thai. Print only: amounts and ledger are unchanged."
			out.append((f"{dt} timeline note (who, from, to)", len(notes) == 1 and notes[0].content == want
				and notes[0].comment_email == "Administrator", notes))
			after = snapshot(dt, name)
			out.append((f"{dt} totals, lines and ledger untouched", before == after,
				None if before == after else {k: v for k, v in after[0].items() if before[0].get(k) != v}))
			doc = _loose(frappe.get_doc(dt, name))
			doc.save()
			out.append((f"{dt} save with no change: no new note", frappe.db.count("Comment",
				{"reference_doctype": dt, "reference_name": name, "comment_type": "Info"}) == 1, None))
			doc = _loose(frappe.get_doc(dt, name))
			doc.set(F, "")
			try:
				doc.save()
				cleared = True
			except frappe.ValidationError:
				cleared = False
			out.append((f"{dt} cannot clear Language after submit", not cleared and frappe.db.get_value(dt, name, F) == "Thai", None))
		out.append(("no ledger repost queued", frappe.db.count("Repost Accounting Ledger") == reposts, None))
		inv = _loose(frappe.get_doc("Sales Invoice", subs["Sales Invoice"]))
		inv.grand_total = 1
		try:
			inv.save()
			blocked = False
		except frappe.UpdateAfterSubmitError:
			blocked = True
		out.append(("other fields stay locked after submit (grand_total)", blocked, None))
	finally:
		frappe.db.commit = real_commit
		frappe.db.rollback()
		for c, steps in saved.items():
			for s in STEPS:
				if s in steps:
					setattr(c, s, steps[s])
				elif s in c.__dict__:
					delattr(c, s)
	bad = [o for o in out if not o[1]]
	for name, ok, detail in out:
		print("PASS" if ok else "FAIL", name, "" if ok or detail is None else f"(got {detail!r})")
	print(f"{len(out) - len(bad)}/{len(out)} passed")
