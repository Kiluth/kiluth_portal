"""Checks for the quotation, invoice and receipt layout values. No Frappe, no network:

	python3 kiluth_portal/tests/test_money_docs.py

Cases come from the Pharmdelo samples (TASK-2026-00157): receipt ACC-PAY-2026-01145
paid ฿9,350 over invoices ACC-SINV-2026-00228 (฿9,000, installment 2 of 3) and
ACC-SINV-2026-00229 (฿350 card fee).
"""

import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", ".."))

import json  # noqa: E402

from kiluth_portal.utils.money_docs import (  # noqa: E402
	LANGUAGES,
	TITLES,
	WORDS,
	backfill_language,
	baht_words_en,
	baht_words_th,
	build,
	clean_description,
	date_th,
	detect_language,
	installment,
	language_change_note,
	method,
	pick_language,
	terms_html,
	tax_id,
	thai_spans,
	thai_clusters,
	wrap_spans,
)

WORDS_TH = {
	0: "ศูนย์บาทถ้วน",
	1: "หนึ่งบาทถ้วน",
	11: "สิบเอ็ดบาทถ้วน",
	21: "ยี่สิบเอ็ดบาทถ้วน",
	101: "หนึ่งร้อยเอ็ดบาทถ้วน",
	350: "สามร้อยห้าสิบบาทถ้วน",
	9000: "เก้าพันบาทถ้วน",
	9350: "เก้าพันสามร้อยห้าสิบบาทถ้วน",
	72546: "เจ็ดหมื่นสองพันห้าร้อยสี่สิบหกบาทถ้วน",
	889000: "แปดแสนแปดหมื่นเก้าพันบาทถ้วน",
	1000000: "หนึ่งล้านบาทถ้วน",
	1000001: "หนึ่งล้านเอ็ดบาทถ้วน",
	21000000: "ยี่สิบเอ็ดล้านบาทถ้วน",
	48524.5: "สี่หมื่นแปดพันห้าร้อยยี่สิบสี่บาทห้าสิบสตางค์",
	0.25: "ยี่สิบห้าสตางค์",
}

WORDS_EN = {
	9350: "Nine thousand three hundred fifty baht",
	72546: "Seventy-two thousand five hundred forty-six baht",
	48524.5: "Forty-eight thousand five hundred twenty-four baht and fifty satang",
	1000000: "One million baht",
}

QUILL = ('<div class="ql-editor read-mode"><p>1.Core Feature\t</p><p><strong>1.1 Role &amp; Membership</strong> Add roles</p>'
	'<p><br></p><p>2.Standard\t</p></div>')

INV_228 = {"doctype": "Sales Invoice", "name": "ACC-SINV-2026-00228", "docstatus": 1, "customer": "Pharmdelo",
	"customer_name": "Pharmdelo", "posting_date": "2026-11-09", "due_date": "2026-11-16", "total": 9000, "grand_total": 9000,
	"items": [{"item_name": "Software Development Service", "qty": 1, "rate": 9000, "amount": 9000, "sales_order": "SAL-ORD-2026-00002",
		"description": "Pharmdelo AI Assistant: installment 2 of 3 (30%), due after design approval"}], "taxes": []}
INV_229 = {"doctype": "Sales Invoice", "name": "ACC-SINV-2026-00229", "total": 350, "grand_total": 350,
	"items": [{"item_name": "Software Development Service", "qty": 1, "rate": 350, "amount": 350,
		"description": "Pharmdelo AI Assistant: card payment fee for installment 2"}], "taxes": []}
PAY_1145 = {"doctype": "Payment Entry", "name": "ACC-PAY-2026-01145", "docstatus": 1, "party_type": "Customer",
	"party": "Pharmdelo", "party_name": "Pharmdelo", "posting_date": "2026-11-10", "mode_of_payment": "Credit Card",
	"paid_amount": 9350, "reference_no": "ch_3Ua861HiyA1OUNd91zq6MP3w", "deductions": []}

failures = []


def check(name, got, want):
	if got != want:
		failures.append(f"{name}: got {got!r}, want {want!r}")


for amount, want in WORDS_TH.items():
	check(f"th {amount}", baht_words_th(amount), want)
for amount, want in WORDS_EN.items():
	check(f"en {amount}", baht_words_en(amount), want)

check("date th", date_th("2026-11-10"), "10 พ.ย. 2569")
check("tax id grouped", tax_id("0105568200199"), "0105 5682 0019 9")
check("tax id as typed", tax_id("12345"), "12345")
check("installment en", installment("installment 2 of 3 (30%)"), (2, 3))
check("installment th", installment("งวดที่ 1/3"), (1, 3))
check("no installment", installment("card payment fee"), None)
check("method card", method("Credit Card"), ("บัตรเครดิต", "Credit card"))
check("quill", clean_description(QUILL), "<p>1.Core Feature </p><p><strong>1.1 Role &amp; Membership</strong> Add roles</p><p>2.Standard </p>")

inv = build(INV_228)
check("invoice english by default", (inv["lang"], inv["title"]), ("en", "Invoice"))
check("invoice headline is the total, never due or paid", inv["headline"], "฿9,000.00")
check("invoice due date and installment", inv["sub"], ["Due 16 Nov 2026", "Installment 2 of 3"])
check("invoice one total, no rows", (inv["totals"], inv["total_label"], inv["total"]), ([], "Total due", "9,000.00"))
check("invoice bank", inv["blocks"][0]["rows"][0][0], "Kasikornbank (KBank), account 219-1-59161-8")
check("missing buyer lines left out", (inv["buyer"]["name"], inv["buyer"]["branch"], inv["buyer"]["address"], inv["buyer"]["tax_id"]),
	("Pharmdelo", "", [], ""))
check("seller tax id once", inv["seller"]["tax_id"], "Tax ID 0105 5682 0019 9 (Head office)")

rc = build(PAY_1145, invoices=[INV_228, INV_229])
check("receipt title", rc["title"], "Receipt")
check("receipt headline", rc["headline"], "฿9,350.00 received")
check("receipt paid by and ref", rc["sub"], ["Paid by card on 10 Nov 2026", "Ref ch_3Ua861HiyA1OUNd91zq6MP3w"])
check("receipt items from both invoices", [i["amount"] for i in rc["lines"]], ["9,000.00", "350.00"])
check("receipt one total", (rc["totals"], rc["total_label"]), ([], "Total received"))
check("receipt words", rc["words"], "Nine thousand three hundred fifty baht")

wht = build({**PAY_1145, "paid_amount": 8730, "deductions": [{"account": "Withholding Tax Receivable - K", "amount": 270}]},
	invoices=[INV_228])
check("withholding totals", [t[0] for t in wht["totals"]], ["Withholding tax"])
check("withholding settles full fee", wht["total"], "9,000.00")

short = build({**PAY_1145, "paid_amount": 48524}, invoices=[{**INV_228, "grand_total": 48524.5, "total": 48524.5}])
check("paid differs from invoices", [t[0] for t in short["totals"]], ["Invoice total"])

QTN = {"doctype": "Quotation", "name": "SAL-QTN-2026-00004", "docstatus": 1, "party_name": "Pharmdelo",
	"transaction_date": "2026-06-01", "valid_till": "2026-06-30", "grand_total": 107000,
	"items": [{"item_name": "Build", "qty": 2, "rate": 50000, "amount": 100000}],
	"taxes": [{"account_head": "VAT - K", "description": "VAT 7%", "tax_amount": 7000}],
	"payment_schedule": [{"invoice_portion": 50, "payment_amount": 53500, "due_date": "2026-06-15"},
		{"invoice_portion": 50, "payment_amount": 53500, "due_date": "2026-07-15"}]}
q = build(QTN)
check("old quote keeps its VAT row", q["totals"], [("Subtotal", "100,000.00"), ("VAT", "7,000.00")])
check("quote valid until", q["sub"], ["Valid until 30 Jun 2026"])
check("quote terms", q["blocks"][0]["rows"][1], ("Installment 2 of 2", "50% · ฿53,500.00", "Due 15 Jul 2026"))
check("quantity shows only when not 1", (q["lines"][0]["qty"], inv["lines"][0]["qty"]), ("2 × ฿50,000.00", ""))

FULL = {"custom_legal_name": "บริษัท ฟาร์มเดโล จำกัด", "custom_branch": "สำนักงานใหญ่", "tax_id": "0105567169999"}
ADDR = {"address_line1": "1 ถนนสุขุมวิท", "city": "กรุงเทพมหานคร", "pincode": "10110"}
legal = build(INV_228, customer=FULL, address=ADDR)
check("full buyer", (legal["buyer"]["name"], legal["buyer"]["branch"], legal["buyer"]["address"], legal["buyer"]["tax_id"]),
	("บริษัท ฟาร์มเดโล จำกัด", "สำนักงานใหญ่", ["1 ถนนสุขุมวิท", "กรุงเทพมหานคร 10110"], "Tax ID 0105 5671 6999 9"))

# The document's Language picks the print language; the customer no longer does.
th = build({**PAY_1145, "custom_doc_language": "Thai"}, customer=FULL, invoices=[INV_228, INV_229])
check("thai language", (th["lang"], th["title"], th["headline"]), ("th", "ใบเสร็จรับเงิน", "รับชำระ ฿9,350.00"))
th_inv = build({**INV_228, "custom_doc_language": "Thai"}, customer=FULL)
check("thai invoice headline and due date", (th_inv["headline"], th_inv["sub"][0]), ("฿9,000.00", "ครบกำหนดชำระ 16 พ.ย. 2569"))
check("thai date and method", th["sub"][0], "ชำระด้วยบัตรเครดิต วันที่ 10 พ.ย. 2569")
check("thai words", th["words"], "เก้าพันสามร้อยห้าสิบบาทถ้วน")
check("thai buyer tax id", th["buyer"]["tax_id"], "เลขประจำตัวผู้เสียภาษี 0105 5671 6999 9")

# ─── Language per document ──────────────────────────────────────────────────

THAI_LINE = {"item_name": "ค่าบริการออกแบบ", "description": "<p>ออกแบบหน้าจอ 5 หน้า</p>"}
EN_LINE = {"item_name": "Design service", "description": "<p>Five screens</p>"}
check("pre-fill: thai lines -> Thai", detect_language(["ค่าบริการ", "<p>ออกแบบ</p>"]), "Thai")
check("pre-fill: english lines -> English", detect_language(["Design service", "<p>Five screens</p>"]), "English")
check("pre-fill: mixed lines -> Thai", detect_language(["Design service", "ออกแบบ"]), "Thai")
check("pre-fill: no lines -> English", detect_language([]), "English")
check("pre-fill: set value kept (Thai lines, English set)", pick_language("English", None, ["ออกแบบ"]), "English")
check("pre-fill: set value kept (source differs)", pick_language("Thai", "English", []), "Thai")
check("pre-fill: copy from source before content", pick_language(None, "Thai", ["Design"]), "Thai")
check("pre-fill: unknown source ignored", pick_language("", "Klingon", ["Design"]), "English")

QTN_TH = {**QTN, "taxes": [], "items": [{**THAI_LINE, "qty": 1, "rate": 107000, "amount": 107000}]}
qt = build(QTN_TH)
check("empty Language prints by its lines", (qt["lang"], qt["title"]), ("th", "ใบเสนอราคา"))
qe = build({**QTN_TH, "custom_doc_language": "English"})
check("English set on Thai lines: labels English, content as typed",
	(qe["lang"], qe["title"], qe["lines"][0]["title"], qe["words"]), ("en", "Quotation", "ค่าบริการออกแบบ", "One hundred seven thousand baht"))
qth = build({**QTN, "custom_doc_language": "Thai"})
check("Thai set on English lines: labels, dates, words Thai",
	(qth["title"], qth["sub"], qth["words"], qth["lines"][0]["title"]),
	("ใบเสนอราคา", ["ยืนราคาถึง 30 มิ.ย. 2569"], "หนึ่งแสนเจ็ดพันบาทถ้วน", "Build"))
check("receipt with no Language follows its invoices' lines",
	build(PAY_1145, invoices=[{**INV_228, "items": [{**THAI_LINE, "qty": 1, "amount": 9000}]}])["lang"], "th")
check("customer tick no longer switches", build(INV_228, customer={**FULL, "custom_thai_documents": 1})["lang"], "en")

# Old documents print as before: the migration gives them the language the tick gave.
check("backfill: ticked customer -> Thai", (backfill_language(True, 1), backfill_language(True, 0)), ("Thai", "Thai"))
check("backfill: submitted/cancelled -> English", (backfill_language(False, 1), backfill_language(False, 2)), ("English", "English"))
check("backfill: untouched draft stays empty", backfill_language(False, 0), None)
for doc, inv_list in ((INV_228, None), (PAY_1145, [INV_228, INV_229]), (QTN, None)):
	before_en = build(doc, invoices=inv_list, lang="en")
	before_th = build(doc, customer=FULL, invoices=inv_list, lang="th")
	check(f"{doc['name']} English output unchanged", build({**doc, "custom_doc_language": backfill_language(False, 1)},
		invoices=inv_list), before_en)
	check(f"{doc['name']} Thai output unchanged", build({**doc, "custom_doc_language": backfill_language(True, 1)},
		customer=FULL, invoices=inv_list), before_th)

# The dropdown lists exactly the languages the label table has.
with open(os.path.join(here, "..", "fixtures", "custom_field.json"), encoding="utf-8") as f:
	fields = {r["name"]: r for r in json.load(f)}
for dt in ("Quotation", "Sales Order", "Sales Invoice", "Payment Entry"):
	opts = [o for o in fields[f"{dt}-custom_doc_language"]["options"].split("\n") if o]
	check(f"{dt} dropdown = label table", opts, list(LANGUAGES))
check("thai tick retired", fields["Customer-custom_thai_documents"].get("hidden"), 1)
# Language is print-only, so it may change after submit (Reaw, SAL-QTN-2026-00008, 9 Dec).
for dt in ("Quotation", "Sales Order", "Sales Invoice", "Payment Entry"):
	check(f"{dt} Language can change after submit", fields[f"{dt}-custom_doc_language"].get("allow_on_submit"), 1)
check("after-submit note: from, to", language_change_note("English", "Thai"),
	"Changed the print Language after submit, from English to Thai. Print only: amounts and ledger are unchanged.")
check("after-submit note: from empty", language_change_note(None, "Thai"),
	"Changed the print Language after submit, from (empty) to Thai. Print only: amounts and ledger are unchanged.")
check("after-submit note: no change, no note", language_change_note("Thai", "Thai"), None)
# Migration keeps old output: a submitted document with Thai lines and no tick gets English
# (SAL-QTN-2026-00008 too; a person sets it to Thai after the deploy).
check("backfill: submitted, Thai lines, no tick -> English", backfill_language(False, 1), "English")
for code in LANGUAGES.values():
	check(f"labels complete for {code}", set(WORDS[code]) == set(WORDS["en"]) and all(code in t for t in TITLES.values()), True)

with open(os.path.join(here, "..", "templates", "print", "money_doc.html"), encoding="utf-8") as f:
	text = repr([inv, rc, wht, q, th]) + f.read()
check("never says tax invoice in Thai", "ใบกำกับภาษี" in text, False)
check("no placeholders", "not in the Portal" in text or "[to confirm]" in text, False)

check("thai spans", thai_spans('<p class="x">ใบเสร็จรับเงิน / Receipt ฿9,350</p><style>.a{}</style>'),
	'<p class="x"><span class="kt">ใบเสร็จรับเงิน </span>/ Receipt <span class="kt">฿</span>9,350</p><style>.a{}</style>')
check("thai spans keep spaces inside a run", thai_spans("บริษัท คิลุธ จำกัด"), '<span class="kt">บริษัท คิลุธ จำกัด</span>')

# Long lines wrap inside their column; a number never splits (Poom, 9 Dec: "if a line is too
# long, just cut to the new line"). Inside a number, amount or document ID a space becomes a
# no-break space and a hyphen a no-break hyphen: same glyph, same width, and no new text run
# (a <span> moved glyphs by up to 2.5 pt at 300 dpi). Amounts like ฿1,234.00 never break anyway.
NB, NH = "\u00a0", "\u2011"
check("wrap: tax ID in one piece", wrap_spans("Tax ID 0105 5682 0019 9 (Head office)"), f"Tax ID 0105{NB}5682{NB}0019{NB}9 (Head office)")
check("wrap: doc IDs", wrap_spans("No. SAL-QTN-2026-00008, ref KB-2569/12-001 (x)"),
	f"No. SAL{NH}QTN{NH}2026{NH}00008, ref KB{NH}2569/12{NH}001 (x)")
check("wrap: amount unchanged", wrap_spans("รวม ฿1,234,567.89"), '<span class="kt">รวม ฿</span>1,234,567.89')
check("wrap: words without digits stay breakable", wrap_spans("subithailand.com Q-plan well-known"), "subithailand.com Q-plan well-known")
check("wrap: a minus sign is not joined", wrap_spans("ส่วนลด -10% 12:30"), '<span class="kt">ส่วนลด </span>-10% 12:30')
check("wrap: range kept whole", wrap_spans("Q1-Q4/2570"), f"Q1{NH}Q4/2570")
check("wrap: entities untouched", wrap_spans("it&#39;s &amp; 5 - 6"), "it&#39;s &amp; 5 - 6")
check("wrap: tags and style untouched", wrap_spans('<td class="m-2" style="width:32 mm">1 2</td><style>.a-1{width:3 mm}</style>'),
	f'<td class="m-2" style="width:32 mm">1{NB}2</td><style>.a-1{{width:3 mm}}</style>')
long = "-".join(["1234567890"] * 3)
check("wrap: a number longer than any column may still break", wrap_spans(long), long)
check("wrap: dates keep the month breakable", wrap_spans("15 Dec 2026"), "15 Dec 2026")
word = "Supercalifragilisticexpialidocious"
check("wrap: a word too long for a column gets break points", wrap_spans(f"a {word} b"), f"a {'<wbr>'.join(word)} b")
check("wrap: a word up to 25 letters is left alone", wrap_spans("Internationalization abc"), "Internationalization abc")
check("wrap: a URL breaks only in its long pieces", wrap_spans("https://x.com/" + "a" * 30 + "/b"),
	"https://x.com/" + "<wbr>".join("a" * 30 + "/") + "b")
check("wrap: an entity stays one piece", wrap_spans("&amp;" + "x" * 30)[:16], "&amp;<wbr>x<wbr>")
check("wrap: no break points inside tags", wrap_spans('<img src="data:image/png;base64,' + "A" * 60 + '">'),
	'<img src="data:image/png;base64,' + "A" * 60 + '">')
th_word = "แมรีแมนูแฟ็คเจอริง"
check("thai clusters: marks and vowels stay with their letter", thai_clusters(th_word),
	"แม<wbr>รี<wbr>แม<wbr>นู<wbr>แฟ็<wbr>ค<wbr>เจ<wbr>อ<wbr>ริ<wbr>ง")
no_breaks = lambda text: []  # noqa: E731
check("wrap: Thai the breaker can't split gets cluster break points",
	wrap_spans(th_word * 2, breaks=no_breaks), '<span class="kt">' + "</span><wbr><span class=\"kt\">".join(
		thai_clusters(th_word * 2).split("<wbr>")) + "</span>")
dict_words = lambda text: [6, 11, 20, 23, 32]  # noqa: E731  libthai on the sentence below
sentence = "บริษัทพัฒนาซอฟต์แวร์และที่ปรึกษาด้าน"
check("wrap: Thai the breaker splits into words is left alone", wrap_spans(sentence, breaks=dict_words),
	f'<span class="kt">{sentence}</span>')
check("wrap: short Thai is left alone", wrap_spans(th_word, breaks=no_breaks), f'<span class="kt">{th_word}</span>')

# ─── Terms and Conditions on a quotation (SAL-QTN-2026-00009, Poom 10 Dec 2026) ─

TERMS_9 = "รายการเสริม (ไม่บังคับ): Maintenance Plan 1 ปี 6,000 บาท / ชำระค่าบริการก่อนเปิดใช้งานเว็บไซต์ / อ้างอิงเงื่อนไขที่ kiluth.com/terms"
t9 = build({**QTN_TH, "custom_doc_language": "Thai", "terms": TERMS_9})
check("terms block after payment terms, Thai label", [b["label"] for b in t9["blocks"]], ["เงื่อนไขการชำระเงิน", "ข้อกำหนดและเงื่อนไข"])
check("terms text as typed", t9["blocks"][1]["html"], TERMS_9)
t9e = build({**QTN, "terms": "Pay before go-live."})
check("terms English label", (t9e["blocks"][1]["label"], t9e["blocks"][1]["html"]), ("Terms and conditions", "Pay before go-live."))
for empty in (None, "", "  ", "<div class=\"ql-editor read-mode\"><p><br></p></div>"):
	check(f"no terms block when terms is {empty!r}", len(build({**QTN, "terms": empty})["blocks"]), 1)
check("terms: editor HTML keeps paragraphs and lists",
	terms_html('<div class="ql-editor read-mode"><p>Pay <strong>before</strong> go-live.</p><ul><li>Hosting</li></ul></div>'),
	"<p>Pay <strong>before</strong> go-live.</p><ul><li>Hosting</li></ul>")
check("terms: plain text keeps line breaks, escapes", terms_html("A & B\n\nC < D"), "A &amp; B<br>C &lt; D")
check("invoice prints no terms block", [b["label"] for b in build({**INV_228, "terms": "x"})["blocks"]], ["Pay by bank transfer"])

if failures:
	print("\n".join(failures))
	sys.exit(1)
print("money docs: all checks passed")
