"""Long lines wrap inside their column on the quotation, invoice and receipt, on a
LOCAL THROWAWAY bench (Poom, 9 Dec 2026: "for the quotation and other document
layouts, if a line is too long, just cut to the new line"). Never run against
portal.kiluth.com.

	docker cp money_doc_main.html <bench>:/tmp/long-lines/   (the layout before the fix)
	docker cp live.json <bench>:/tmp/long-lines/             (optional: real documents, read from the Portal)
	bench --site notify.localhost execute kiluth_portal.tests.bench_long_lines.run

Part 1, long text: quotation, invoice and receipt in English and Thai, twice (Thai-heavy
and Latin-heavy), with very long text in every printed field: customer name, branch,
address lines, tax ID, item names, descriptions (one long English word, a long URL, a
40-digit number, a long Thai run with no spaces, document IDs and amounts), payment
method, reference, a tax row, a discount, a nine-digit total (long amount in words).
Each PDF must pass:
- column: every glyph lies inside the box of its own column (cell or block). The bench
  colours each column's text and background with its own id; colour changes no layout;
- page: every column box lies inside the .kd box, and the .kd box is as wide as in a
  short document (no overflow past the margin, no shrink-to-fit);
- overlaps: pdf_overlaps finds none;
- numbers: every number, amount and document ID (each <span class="nb">) prints on one line;
- Thai: each line of the long Thai run starts and ends at a word boundary of the words
  it was made from (wkhtmltopdf breaks Thai with libthai).
Part 2, old vs new: the same documents rendered with the layout before the fix
(money_doc_main.html, inlined into a print format) and after. A print passes when its
glyphs are the same and in the same place (0.1 pt); or, if it changed, the old print
broke a column rule (a line that was too long) and the new one doesn't. "Same": same text,
each glyph on the same page, none moved more than TOL (1 pt; a no-break hyphen or space
rounds a word's width differently at 300 dpi, measured up to ~0.7 pt).
Print formats are inserted as "LL ..." copies and rolled back; documents are never saved.
wkhtmltopdf fetches print.bundle.css from host_name: run `bench serve --port 8000` first.
"""

import json
import os
import re
import unicodedata

import frappe

from kiluth_portal.tests.pdf_overlaps import _lines, glyphs, overlaps

D = "/tmp/long-lines"
OUT = f"{D}/out"
TOL = 1.0
FORMATS = {"Quotation": "Quotation Print", "Sales Invoice": "Invoice Print", "Payment Entry": "Receipt"}

# Column roles: CSS selector -> id. The id is the text's red channel and the
# background's blue channel, so a glyph can be matched to its own column box.
ROLES = [
	(".kd-title td.meta", 1), ("div.kd-title", 2), (".kd-amount", 3),
	(".kd-parties td:first-child", 4), (".kd-parties td + td", 5),
	(".kd-items td:first-child", 6), (".kd-items td.m", 7),
	(".kd-tot td:first-child", 8), (".kd-tot td + td", 9), (".kd-tot td[colspan]", 10),
	(".kd-block", 11), (".kd-block td:first-child", 12), (".kd-block td + td", 13), (".kd-block td + td + td", 14),
]
KD = 99


def check_css():
	css = [f".kd {{ background-color: rgb(250,250,{KD}) !important; }}"]
	for sel, rid in ROLES:
		css.append(f"{sel} {{ background-color: rgb(250,250,{rid}) !important; background-clip: content-box !important; }}")
		css.append(f"{sel}, {sel} * {{ color: rgb({rid},0,0) !important; }}")
	return "<style>" + "\n".join(css) + "</style>"


# ─── Long content ───────────────────────────────────────────────────────────

# Common Thai words, joined with no spaces; the check knows where each word ends.
TH_WORDS = ["บริษัท", "พัฒนา", "ระบบ", "งาน", "บริการ", "ลูกค้า", "สำหรับ", "องค์กร", "ขนาด", "ใหญ่", "ทั่ว", "ประเทศ",
	"และ", "ต่าง", "ประเทศ", "ด้วย", "ความ", "ร่วมมือ", "กับ", "หน่วย", "งาน", "ราชการ", "เพื่อ", "การ", "ศึกษา",
	"วิจัย", "ข้อมูล", "ตลาด", "สินค้า", "ใหม่", "ทุก", "เดือน", "ตลอด", "ทั้ง", "ปี"]
TH_LONG = "".join(TH_WORDS)
# Thai that libthai can't split (a name it doesn't know, repeated): it gets cluster break points.
TH_UNKNOWN = "แมรีแมนูแฟ็คเจอริง" * 6
EN_WORD = "Supercalifragilisticexpialidociousconsultingservicesincorporatedandpartners"
WIDE = EN_WORD * 2  # wider than the page: the old layout ran off it
URL = "https://subithailand.com/landing/campaign/2026/december/very-long-path-with-many-segments/index.html?utm=abc"
DIGITS = "1234567890" * 4
WIDE_DIGITS = "1234567890" * 12
NUMBERS = "AGR-00003, SAL-QTN-2026-00008, ฿1,234,567.89, 0105 5682 0019 9, KB-2569/12-001, 12:30, -10%"

TH_SET = {
	"customer": {"custom_legal_name": "บริษัท " + TH_LONG + " " + TH_UNKNOWN + " จำกัด (มหาชน)", "custom_branch": "สาขา" + TH_LONG,
		"tax_id": "0105599999999", "customer_primary_address": "LL-TH"},
	"address": {"address_line1": "99/12 อาคาร" + TH_LONG + " ชั้น 12 ถนนสุขุมวิท 21/3", "address_line2": "แขวง" + TH_LONG + "แขวง" + TH_LONG,
		"city": "เขต" + TH_LONG, "state": "กรุงเทพมหานคร", "pincode": "10110"},
	"items": [
		{"item_name": "ค่า" + TH_LONG + " " + TH_UNKNOWN, "qty": 3, "rate": 41152263.29, "amount": 123456789.87,
			"description": f"<p>{TH_LONG} {NUMBERS} {DIGITS}</p><p>{URL}</p><p>{WIDE_DIGITS}</p>"},
		{"item_name": "งานออกแบบ " + EN_WORD, "qty": 1, "rate": 1000, "amount": 1000,
			"description": "<p>" + "บริการดูแลระบบตลอดทั้งปีหลังหมดประกันสามเดือน" * 4 + "</p>"},
	],
	"tax_row": "ค่าธรรมเนียม" + TH_LONG,
	"mode": "โอนเงินผ่านธนาคาร" + TH_LONG,
	"reference": "เลขอ้างอิง" + TH_LONG + " KB-2569/12-001 " + WIDE_DIGITS,
}
EN_SET = {
	"customer": {"custom_legal_name": "The " + WIDE + " International Holdings (Thailand) Public Company Limited",
		"custom_branch": "Branch " + EN_WORD, "tax_id": "TAX-0105-5999-9999-9/VAT-" + DIGITS, "customer_primary_address": "LL-EN"},
	"address": {"address_line1": "99/12 " + EN_WORD + " Tower (12th Floor), Sukhumvit 21/3 Road", "address_line2": URL,
		"city": "Watthana " + EN_WORD, "state": "Bangkok Metropolitan Region " + EN_WORD, "pincode": "10110"},
	"items": [
		{"item_name": WIDE, "qty": 3, "rate": 41152263.29, "amount": 123456789.87,
			"description": f"<p>{EN_WORD} {URL} {DIGITS} {NUMBERS}</p><p>{TH_LONG}</p>"},
		{"item_name": "Website design for " + URL, "qty": 1, "rate": 1000, "amount": 1000,
			"description": "<p>" + "Yearly maintenance after the warranty ends, with monthly reports " * 4 + "</p>"},
	],
	"tax_row": "Service charge " + EN_WORD,
	"mode": "Wire transfer through " + EN_WORD,
	"reference": "REF-" + EN_WORD + " " + DIGITS,
}


def _long_docs(code, lang, s):
	total = sum(i["amount"] for i in s["items"])
	q = {"doctype": "Quotation", "name": f"LL-QTN-{code}", "docstatus": 1, "quotation_to": "Customer", "party_name": "LL Customer",
		"transaction_date": "2026-12-09", "valid_till": "2027-01-08", "total": total, "discount_amount": 1000.5,
		"grand_total": total - 1000.5, "custom_doc_language": lang, "items": s["items"],
		"payment_schedule": [{"invoice_portion": 33.33, "payment_amount": 41148596.46, "due_date": "2026-12-15"},
			{"invoice_portion": 33.33, "payment_amount": 41148596.46, "due_date": "2027-01-15"},
			{"invoice_portion": 33.34, "payment_amount": 41160596.45, "due_date": "2027-02-15"}]}
	inv = {"doctype": "Sales Invoice", "name": f"LL-SINV-{code}", "docstatus": 1, "customer": "LL Customer",
		"customer_name": "LL Customer", "posting_date": "2026-12-09", "due_date": "2026-12-16", "total": total,
		"grand_total": total + 250, "custom_doc_language": lang, "items": s["items"],
		"taxes": [{"account_head": "Service Charge - K", "description": s["tax_row"], "tax_amount": 250}]}
	pe = {"doctype": "Payment Entry", "name": f"LL-PAY-{code}", "docstatus": 1, "payment_type": "Receive", "party_type": "Customer",
		"party": "LL Customer", "party_name": "LL Customer", "posting_date": "2026-12-09", "mode_of_payment": s["mode"],
		"paid_amount": total + 250 - 3703711.20, "reference_no": s["reference"], "custom_doc_language": lang,
		"deductions": [{"account": "Withholding Tax Receivable - K", "amount": 3703711.20}],
		"references": [{"reference_doctype": "Sales Invoice", "reference_name": inv["name"], "allocated_amount": total + 250}]}
	return [q, inv, pe], {inv["name"]: inv}


# ─── Checks ─────────────────────────────────────────────────────────────────

def _rid(color, channel):
	if not color or len(color) < 3:
		return None
	return int(round(color[channel] * 255))


def _page_items(path):
	"""Per page: glyphs (role id from the red channel) and column boxes (role id from
	the blue channel of rgb(250,250,id))."""
	import pdfplumber

	pages = []
	with pdfplumber.open(path) as pdf:
		for n, page in enumerate(pdf.pages, 1):
			boxes = {}
			for r in page.rects:
				c = r.get("non_stroking_color")
				if c and len(c) >= 3 and abs(c[0] - 250 / 255) < 0.003 and abs(c[1] - 250 / 255) < 0.003:
					boxes.setdefault(_rid(c, 2), []).append((r["x0"], r["top"], r["x1"], r["bottom"]))
			chars = [c for c in page.chars if c["text"].strip() and unicodedata.category(c["text"][0]) not in ("Mn", "Me")]
			pages.append((n, page.width, chars, boxes))
	return pages


def column_faults(path, tol=0.5):
	"""Glyphs outside their own column box, and column boxes outside the .kd box."""
	faults, kd_width = [], None
	for n, width, chars, boxes in _page_items(path):
		kd = boxes.get(KD) or []
		if kd:
			kd_width = max(b[2] - b[0] for b in kd)
		for c in chars:
			rid = _rid(c.get("non_stroking_color"), 0)
			own = boxes.get(rid)
			if not own:
				continue
			if not any(b[0] - tol <= c["x0"] and c["x1"] <= b[2] + tol for b in own):
				faults.append({"page": n, "role": rid, "char": c["text"], "x0": round(c["x0"], 1), "x1": round(c["x1"], 1),
					"top": round(c["top"], 1), "boxes": [(round(b[0], 1), round(b[2], 1)) for b in own][:3]})
			if kd and not any(b[0] - tol <= c["x0"] and c["x1"] <= b[2] + tol for b in kd):
				faults.append({"page": n, "role": "page", "char": c["text"], "x0": round(c["x0"], 1), "x1": round(c["x1"], 1)})
		for rid, bs in boxes.items():
			for b in bs:
				if rid != KD and kd and not any(k[0] - tol <= b[0] and b[2] <= k[2] + tol for k in kd):
					faults.append({"page": n, "role": rid, "box_outside_page": (round(b[0], 1), round(b[2], 1))})
	return faults, kd_width


def _role_lines(path):
	"""{role: [line text, ...]} in reading order, glyphs in drawing order."""
	import pdfplumber

	out = {}
	with pdfplumber.open(path) as pdf:
		for page in pdf.pages:
			by_role = {}
			for c in page.chars:
				if c["text"].strip():
					by_role.setdefault(_rid(c.get("non_stroking_color"), 0), []).append(c)
			for rid, chars in by_role.items():
				rows = []
				for c in chars:
					y = c["matrix"][5]
					for row in rows:
						if abs(row[0] - y) <= 1.0:
							row[1].append(c)
							break
					else:
						rows.append((y, [c]))
				for y, row in sorted(rows, key=lambda r: -r[0]):
					out.setdefault(rid, []).append("".join(c["text"] for c in row))
	return out


def _norm(t):
	return re.sub(r"\s", "", t.replace("\u2011", "-"))


def number_faults(html, path):
	"""Each number, amount and document ID (money_docs._NUMBER, up to NUMBER_MAX) must sit
	on one line of the PDF."""
	import html as _html

	from kiluth_portal.utils.money_docs import _NUMBER, _TAG, NUMBER_MAX

	body = html[html.find('<div class="kd">'):] if '<div class="kd">' in html else html
	body = re.sub(r"<style.*?</style>|<script.*?</script>", "", body, flags=re.S | re.I)
	text = " ".join(_html.unescape(p) for p in _TAG.split(body) if not p.startswith("<"))
	tokens = {m.group(0) for m in _NUMBER.finditer(text) if re.search(r"[0-9]", m.group(0)) and len(m.group(0)) <= NUMBER_MAX}
	lines = [_norm(t) for ls in _role_lines(path).values() for t in ls]
	return sorted(t for t in tokens if not any(_norm(t) in line for line in lines))


def thai_faults(path):
	"""Lines that cut the long Thai run inside a word, and lines that start with a Thai
	mark or following vowel or end with a leading vowel (a cut inside a cluster)."""
	from kiluth_portal.utils.money_docs import _TH_FOLLOW, _TH_LEAD, _TH_MARK

	ends = set()
	pos = 0
	for w in TH_WORDS:
		pos += len(w)
		ends.add(pos)
	starts = {0} | ends
	bad = []
	thai = re.compile(r"[\u0E00-\u0E7F]+")
	for lines in _role_lines(path).values():
		for line in lines:
			body = "".join(ch for ch in line if ch not in _TH_MARK)
			if body and (body[0] in _TH_FOLLOW or body[-1] in _TH_LEAD):
				bad.append("cluster: " + line[:20])
			for run in thai.findall(line):
				if len(run) < 12 or run not in TH_LONG:
					continue
				i = TH_LONG.find(run)
				j = i + len(run)
				# A run inside the line (not at its edge) ends where the text ends, not at a break.
				at_start, at_end = line.find(run) == 0, line.endswith(run)
				if (at_start and i not in starts) or (at_end and j not in ends and j != len(TH_LONG)):
					bad.append(run)
	return bad


def headline_size(path):
	"""Font size of the big amount line (role 3): shrink-to-fit would make it smaller."""
	sizes = [c["size"] for _, _, chars, _ in _page_items(path) for c in chars if _rid(c.get("non_stroking_color"), 0) == 3]
	return round(max(sizes), 2) if sizes else None


def _same(old, new, tol=0.1):
	"""Same glyphs in the same place. A no-break hyphen counts as "-" (same outline)."""
	return _moved(old, new) is not None and _moved(old, new) <= tol


def _moved(old, new):
	"""The largest move of one glyph between two renders, in pt; None when the text,
	its order or a glyph's page differs."""
	if [_norm(g[1]) for g in old] != [_norm(g[1]) for g in new] or any(a[0] != b[0] for a, b in zip(old, new)):
		return None
	return max((max(abs(a[3] - b[3]), abs(a[4] - b[4])) for a, b in zip(old, new)), default=0.0)


# ─── Run ────────────────────────────────────────────────────────────────────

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

	long_jobs = []
	for set_name, s in (("th", TH_SET), ("en", EN_SET)):
		for code, lang in (("en", "English"), ("th", "Thai")):
			docs, invs = _long_docs(f"{set_name}{code}", lang, s)
			invoices.update(invs)
			for d in docs:
				long_jobs.append((d["name"], d, s["customer"], s["address"]))

	old_jobs = list(long_jobs)
	if os.path.exists(f"{D}/live.json"):
		live = json.load(open(f"{D}/live.json"))
		invoices.update(live["invoices"])
		for d in live["docs"]:
			party = d.get("party_name") if d["doctype"] == "Quotation" else d.get("customer") if d["doctype"] == "Sales Invoice" else d.get("party")
			cust = live["customers"].get(party)
			addr = live["addresses"].get(d.get("customer_address") or (cust or {}).get("customer_primary_address"))
			old_jobs.append((d["name"], d, cust, addr))

	frappe.get_doc, frappe.db.get_value = get_doc, get_value
	rows = json.load(open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "print_format.json")))
	main_src = open(f"{D}/money_doc_main.html", encoding="utf-8").read()
	long_report, old_report = [], []
	try:
		for r in rows:
			for prefix, html in (("LL ", None), ("LL OLD ", main_src + "\n{{ page(kiluth_money_doc(doc)) }}")):
				x = {**r, "name": prefix + r["name"], "module": None, "standard": "No"}
				if html:
					x["html"] = html
				x.pop("modified", None)
				if frappe.db.exists("Print Format", x["name"]):
					frappe.delete_doc("Print Format", x["name"], force=True)
				real_get_doc(x).insert(ignore_permissions=True)

		def html_of(data, customer, address, prefix):
			now["customer"], now["address"] = customer, address
			doc = real_get_doc(data)
			h = frappe.get_print(doc.doctype, doc.name, prefix + FORMATS[doc.doctype], doc=doc)
			# The bench's "Redesign" print style points unused @font-face rules at the live Portal.
			return re.sub(r"@font-face\s*{[^}]*https://portal\.kiluth\.com/[^}]*}", "", h)

		def pdf(name, h, check=False):
			path = f"{OUT}/{name}.pdf"
			if check:
				h = h.replace("</head>", check_css() + "</head>") if "</head>" in h else check_css() + h
			open(path, "wb").write(get_pdf(h))
			return path

		short = None
		for name, data, customer, address in long_jobs:
			h = html_of(data, customer, address, "LL ")
			plain, checked = pdf(name, h), pdf(name + "-check", h, check=True)
			cols, kd_width = column_faults(checked)
			if short is None:
				# A short document to compare the page width and headline size with.
				sh = html_of({**data, "name": "LL-SHORT", "items": [{"item_name": "Website", "qty": 1, "rate": 1000, "amount": 1000}],
					"payment_schedule": []}, {"custom_legal_name": "Short Co., Ltd."}, None, "LL ")
				sp = pdf("LL-SHORT-check", sh, check=True)
				short = {"kd_width": column_faults(sp)[1], "headline": headline_size(sp)}
			same_layout = _same(glyphs(plain), glyphs(checked))
			long_report.append({"doc": name, "language": data["custom_doc_language"], "pages": glyphs(plain)[-1][0],
				"column_faults": cols[:20], "n_column_faults": len(cols),
				"kd_width": round(kd_width or 0, 2), "kd_width_short": round(short["kd_width"] or 0, 2),
				"headline": headline_size(checked), "headline_short": short["headline"],
				"overlaps": overlaps(plain), "numbers_split": number_faults(h, checked), "thai_cut": thai_faults(checked),
				"check_css_changes_nothing": same_layout})

		for name, data, customer, address in old_jobs:
			new_h, old_h = html_of(data, customer, address, "LL "), html_of(data, customer, address, "LL OLD ")
			new_p, old_p = pdf(name + "-new", new_h), pdf(name + "-old", old_h)
			moved = _moved(glyphs(old_p), glyphs(new_p))
			# Same text on the same lines and pages, nothing moved more than 1 pt (a no-break
			# hyphen or space rounds a word's width differently at 300 dpi: up to ~0.7 pt).
			same = moved is not None and moved <= TOL
			entry = {"doc": name, "same": same, "max_move_pt": None if moved is None else round(moved, 2)}
			if not same:
				oc = column_faults(pdf(name + "-old-check", old_h, check=True))[0]
				nc = column_faults(pdf(name + "-new-check", new_h, check=True))[0]
				entry.update({"old_column_faults": len(oc), "new_column_faults": len(nc)})
			old_report.append(entry)
	finally:
		frappe.get_doc, frappe.db.get_value = real_get_doc, real_get_value
		frappe.db.rollback()

	fails = []
	for r in long_report:
		why = []
		if r["n_column_faults"]:
			why.append(f"{r['n_column_faults']} glyphs outside their column")
		if abs(r["kd_width"] - r["kd_width_short"]) > 0.5:
			why.append(f"page width {r['kd_width']} vs {r['kd_width_short']}")
		if r["headline"] != r["headline_short"]:
			why.append(f"shrunk: headline {r['headline']} vs {r['headline_short']} pt")
		if r["overlaps"]:
			why.append(f"{len(r['overlaps'])} overlaps")
		if r["numbers_split"]:
			why.append(f"numbers split {r['numbers_split']}")
		if r["thai_cut"]:
			why.append(f"Thai cut inside a word {r['thai_cut'][:3]}")
		if not r["check_css_changes_nothing"]:
			why.append("check colours moved glyphs")
		r["fail"] = why
		print(f"LONG {r['doc']:<16} {r['language']:<8} pages={r['pages']} {'PASS' if not why else 'FAIL ' + '; '.join(why)}")
		if why:
			fails.append(r["doc"])
	for r in old_report:
		ok = r["same"] or (r.get("old_column_faults", 0) > 0 and r.get("new_column_faults", 1) == 0)
		r["pass"] = ok
		detail = f"same (max move {r['max_move_pt']} pt)" if r["same"] else f"changed; column faults old={r['old_column_faults']} new={r['new_column_faults']}"
		print(f"OLDNEW {r['doc']:<24} {'PASS' if ok else 'FAIL'} {detail}")
		if not ok:
			fails.append("oldnew " + r["doc"])
	json.dump({"long": long_report, "old_vs_new": old_report}, open(f"{OUT}/report.json", "w"), ensure_ascii=False, indent=1, default=str)
	print("RESULT", "PASS" if not fails else "FAIL", f"{len(long_report)} long prints, {len(old_report)} old-vs-new", fails)
	return "PASS" if not fails else "FAIL"
