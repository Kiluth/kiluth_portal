"""Give existing money documents their print Language (custom_doc_language).

Before 2026-12, a customer's "Thai documents" tick chose Thai for all their
quotations, invoices and receipts. Now each document has its own Language. So
that no existing document prints differently:
- a document whose customer had the tick gets Thai;
- a submitted or cancelled document without the tick gets English (as before),
  even when its lines have Thai script: the patch keeps old output and never
  switches a document to Thai on its own. Language is print-only and may change
  after submit, so a person sets Thai where wanted (SAL-QTN-2026-00008, 9 Dec);
- a draft without the tick stays empty: it pre-fills on its next save, and
  until then prints by the same rule (utils/money_docs.pick_language).
Only empty values are written, without touching `modified`. Prints the counts.

Patches run before fixtures sync, so the four Language fields are made here
from their fixture rows first (only those: a full fixture sync in a patch can
trip on unrelated records).
"""

import json
import os


import frappe

from kiluth_portal.utils.money_docs import backfill_language

FIELD = "custom_doc_language"
# doctype -> (party field, condition that the party is a Customer)
PARTY = {
	"Quotation": ("party_name", "quotation_to = 'Customer'"),
	"Sales Order": ("customer", "1=1"),
	"Sales Invoice": ("customer", "1=1"),
	"Payment Entry": ("party", "party_type = 'Customer'"),
}


def _make_fields():
	path = os.path.join(frappe.get_app_path("kiluth_portal"), "fixtures", "custom_field.json")
	with open(path, encoding="utf-8") as f:
		rows = [r for r in json.load(f) if r.get("fieldname") == FIELD and r.get("dt") in PARTY]
	for r in rows:
		if not frappe.db.exists("Custom Field", r["name"]):
			frappe.get_doc({k: v for k, v in r.items() if k != "modified"}).insert(ignore_permissions=True)


def execute():
	_make_fields()
	ticked = set()
	if frappe.db.has_column("Customer", "custom_thai_documents"):
		ticked = set(frappe.get_all("Customer", filters={"custom_thai_documents": 1}, pluck="name"))
	report = {}
	for doctype, (party, is_customer) in PARTY.items():
		if not frappe.db.has_column(doctype, FIELD):
			continue
		rows = frappe.db.sql(
			f"""select name, docstatus, {party} as party, ({is_customer}) as is_customer
			from `tab{doctype}` where ifnull({FIELD}, '') = ''""", as_dict=True)
		counts = {"Thai": 0, "English": 0, "draft left empty": 0}
		for r in rows:
			value = backfill_language(bool(r.is_customer and r.party in ticked), r.docstatus)
			if not value:
				counts["draft left empty"] += 1
				continue
			frappe.db.set_value(doctype, r.name, FIELD, value, update_modified=False)
			counts[value] += 1
		report[doctype] = counts
	frappe.db.commit()
	print(f"set_doc_language: {len(ticked)} customers had Thai documents ticked; {report}")
