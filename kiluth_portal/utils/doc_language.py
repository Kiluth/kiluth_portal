"""Pre-fill the "Language" dropdown on money documents (doc_events validate).

Quotation, Sales Order, Sales Invoice and Payment Entry each carry
`custom_doc_language`; the print (utils/money_docs.py) prints in it. On save, an
empty value is filled: first from the document it was made from (quotation ->
sales order -> invoice -> receipt), else from its lines (money_docs.pick_language).
A value a person set is never changed.

Language is print-only, so it may change after submit (allow_on_submit on the
field). Each such change writes a timeline comment: who, from, to
(on_update_after_submit). It cannot be cleared on a submitted document.
"""

import frappe

from frappe import _

from kiluth_portal.utils.money_docs import item_texts, language_change_note, pick_language

FIELD = "custom_doc_language"


def _language(doctype, name):
	if not name or not frappe.db.exists(doctype, name):
		return None
	return frappe.db.get_value(doctype, name, FIELD)


def source_language(doc):
	"""The Language of the document this one was made from, if any."""
	kind = doc.doctype
	if kind == "Payment Entry":
		for ref in doc.get("references") or []:
			if ref.reference_doctype in ("Sales Invoice", "Sales Order", "Quotation"):
				found = _language(ref.reference_doctype, ref.reference_name)
				if found:
					return found
		return None
	for row in doc.get("items") or []:
		if kind == "Sales Invoice" and row.get("sales_order"):
			found = _language("Sales Order", row.sales_order)
		elif kind == "Sales Order" and row.get("prevdoc_docname"):
			found = _language("Quotation", row.prevdoc_docname)
		else:
			found = None
		if found:
			return found
	return None


def _texts(doc):
	if doc.doctype != "Payment Entry":
		return item_texts(doc.get("items"))
	rows = []
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Sales Invoice" and frappe.db.exists("Sales Invoice", ref.reference_name):
			rows += frappe.get_all("Sales Invoice Item", filters={"parent": ref.reference_name},
				fields=["item_name", "description"])
	return item_texts(rows)


def set_language(doc, method=None):
	"""Validate: fill an empty Language; never overwrite a set one."""
	if doc.get(FIELD):
		return
	doc.set(FIELD, pick_language(None, source_language(doc), _texts(doc)))


def _before(doc):
	before = doc.get_doc_before_save()
	return before.get(FIELD) if before else frappe.db.get_value(doc.doctype, doc.name, FIELD)


def keep_set(doc, method=None):
	"""before_update_after_submit: a submitted document keeps a Language (pick
	English or Thai; never clear it)."""
	if not doc.get(FIELD) and _before(doc):
		frappe.throw(_("Pick a Language (English or Thai). It cannot be empty on a submitted document."))


def note_change(doc, method=None):
	"""on_update_after_submit: write who changed the Language, from and to, to the timeline."""
	note = language_change_note(_before(doc), doc.get(FIELD))
	if note:
		doc.add_comment("Info", note)
