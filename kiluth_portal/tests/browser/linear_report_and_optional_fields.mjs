// Browser test: "Report a problem" and "optional fields hidden until set" (Poom, 2026-11-28, from the
// Linear study, proposal items 1 and 2: departments/technology/artifacts/kiluth-tasks-linear-proposal-2026-11-28.md).
//
// Runs against a TEST Portal only (a local bench), signed in as Administrator. It creates its own test tasks.
//
//   PORTAL_URL=http://notify.localhost:8017 PORTAL_PW=<test admin password> \
//     node kiluth_portal/tests/browser/linear_report_and_optional_fields.mjs [--shots dir]
//
// Needs the test Portal to have PROJ-0001 (no customer) and a project that has a customer (CLIENT_PROJECT,
// default PROJ-0030). Needs `playwright` or `playwright-core` and Chrome (CHROME_PATH to change it).
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { mkdirSync } from "node:fs";

const here = dirname(fileURLToPath(import.meta.url));
const URL_BASE = process.env.PORTAL_URL || "http://notify.localhost:8017";
const PW = process.env.PORTAL_PW;
const CLIENT_PROJECT = process.env.CLIENT_PROJECT || "PROJ-0030";
if (!PW) throw new Error("set PORTAL_PW to the test Portal's Administrator password");
if (!/^https?:\/\/([^/]*\.)?(localhost|127\.0\.0\.1)(:|\/|$)/.test(URL_BASE)) throw new Error("test Portals on localhost only");
const shotIdx = process.argv.indexOf("--shots");
const shots = shotIdx > 0 ? process.argv[shotIdx + 1] : null;
if (shots) mkdirSync(shots, { recursive: true });

const { chromium } = await import("playwright").catch(() => import("playwright-core")).catch(() => import(process.env.PLAYWRIGHT_CORE_PATH || "playwright-core"));
const CHROME = process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch(process.env.CHROME_PATH === "none" ? {} : { executablePath: CHROME });

let failed = 0;
const check = (name, ok, detail = "") => {
	if (!ok) failed++;
	console.log(`${ok ? "PASS" : "FAIL"}  ${name}${ok ? "" : `  <- ${detail}`}`);
};

async function signed_in(viewport, touch) {
	const ctx = await browser.newContext({ viewport, isMobile: touch, hasTouch: touch, deviceScaleFactor: touch ? 2 : 1 });
	const page = await ctx.newPage();
	await page.goto(`${URL_BASE}/login`);
	const ok = await page.evaluate(async (pw) => (await fetch("/api/method/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ usr: "Administrator", pwd: pw }) })).ok, PW);
	if (!ok) throw new Error("test sign-in failed");
	await page.goto(`${URL_BASE}/desk/task/view/list`);
	await page.waitForFunction(() => window.frappe?.csrf_token && window.kiluth?.tasks?.report_problem, null, { timeout: 60000 });
	return { ctx, page };
}

const api = (page, method, args) => page.evaluate(async ([m, a]) => {
	const r = await fetch(`/api/method/${m}`, { method: "POST", headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": frappe.csrf_token }, body: JSON.stringify(a) });
	return { ok: r.ok, body: await r.json() };
}, [method, args]);

const make = async (page, subject, project, extra = {}) => {
	const r = await api(page, "frappe.client.save", { doc: { doctype: "Task", subject, project, description: "<p>Done when: the test passes</p>", ...extra } });
	if (!r.ok) throw new Error(`could not create ${subject}: ${JSON.stringify(r.body).slice(0, 200)}`);
	return r.body.message;
};

async function open_task(page, name) {
	await page.goto(`${URL_BASE}/desk/task/${name}`);
	await page.waitForSelector(".kt-facts", { timeout: 30000 });
	await page.waitForFunction(() => document.querySelector(".kt-done")?.disabled === false, null, { timeout: 30000 }); // edits are switched on
}
const labels = (page) => page.$$eval(".kt-facts dt", (els) => els.map((e) => e.textContent.trim()));
const adds = (page) => page.$$eval(".kt-adds button", (els) => els.map((e) => e.textContent.trim()));
const shot = async (page, name) => shots && (await page.screenshot({ path: join(shots, name) }));

async function run(label, viewport, touch) {
	console.log(`\n== ${label} ==`);
	const { ctx, page } = await signed_in(viewport, touch);
	const tag = Math.random().toString(36).slice(2, 8);
	const plain = await make(page, `[Technology] Linear test ${tag}: plain task`, "PROJ-0001", { priority: "Medium" });
	const client = await make(page, `Linear test ${tag}: client task`, CLIENT_PROJECT, { priority: "Medium" });
	const dated = await make(page, `[Technology] Linear test ${tag}: dated and urgent`, "PROJ-0001", { priority: "High", exp_end_date: "2026-12-05" });

	// ITEM 2, Task page
	await open_task(page, plain.name);
	let l = await labels(page);
	check("2a plain task (no date, Medium): no Due row and no Priority row", !l.includes("Due") && !l.includes("Priority"), l.join());
	check("2b plain task: '+ Add due date' and '+ Set priority' are offered", JSON.stringify(await adds(page)) === JSON.stringify(["+ Add due date", "+ Set priority"]), (await adds(page)).join());
	await shot(page, `${label}-1-task-plain.png`);
	await page.click(".kt-add-due");
	await page.waitForSelector(".modal.show [data-fieldname=value]");
	check("2c tapping '+ Add due date' opens the Due dialog", (await page.textContent(".modal.show .modal-title")).includes("Change due"));
	await shot(page, `${label}-2-add-due-dialog.png`);
	await page.keyboard.press("Escape");
	await page.waitForSelector(".modal.show", { state: "detached" }).catch(() => {});

	await open_task(page, client.name);
	l = await labels(page);
	check("2d client-project task with no date: Due row stays visible", l.includes("Due"), l.join());
	check("2e client-project task: no '+ Add due date'", !(await adds(page)).includes("+ Add due date"), (await adds(page)).join());
	await shot(page, `${label}-3-task-client.png`);

	await open_task(page, dated.name);
	l = await labels(page);
	check("2f dated High task: Due and Priority rows visible, nothing to add", l.includes("Due") && l.includes("Priority") && (await adds(page)).length === 0, `${l.join()} / ${(await adds(page)).join()}`);
	await shot(page, `${label}-4-task-dated.png`);

	// ITEM 2, Add task form
	await page.goto(`${URL_BASE}/desk/task/view/list`);
	await page.waitForFunction(() => window.kiluth?.tasks?.report_problem && frappe.ui.form.TaskQuickEntryForm);
	await page.evaluate(() => frappe.new_doc("Task"));
	await page.waitForSelector(".modal.show [data-fieldname=subject]");
	const vis = (sel) => page.locator(`.modal.show ${sel}`).first().isVisible();
	check("2g Add task: Due field is hidden at first", !(await vis("[data-fieldname=due]")));
	check("2h Add task: '+ Add due date' link is shown", await vis(".kt-add-due-link"));
	await shot(page, `${label}-5-add-task-closed.png`);
	await page.click(".modal.show .kt-add-due-link");
	check("2i tapping the link shows the Due field", await vis("[data-fieldname=due]"));
	await page.keyboard.press("Escape");
	await page.waitForSelector(".modal.show", { state: "detached" }).catch(() => {});
	await page.evaluate(() => frappe.new_doc("Task"));
	await page.waitForSelector(".modal.show [data-fieldname=project]");
	await page.evaluate((p) => (window.cur_dialog || frappe.quick_entry.dialog).set_value("project", p), CLIENT_PROJECT);
	await page.waitForTimeout(1500);
	check("2j picking a client project shows the Due field at once", await vis("[data-fieldname=due]"));
	await shot(page, `${label}-6-add-task-client-project.png`);
	await page.keyboard.press("Escape");
	await page.waitForSelector(".modal.show", { state: "detached" }).catch(() => {});

	// ITEM 1, the entry points
	await open_task(page, plain.name);
	check("1a Task page has a visible 'Report a problem' button", (await page.locator(".kt-report").count()) === 1);
	await page.goto(`${URL_BASE}/desk/task/view/list`);
	await page.waitForFunction(() => window.cur_list?.page?.kt_report_menu, null, { timeout: 30000 });
	check("1b Task list has the menu entry", true);
	await page.goto(`${URL_BASE}/desk/task/view/kanban/Tasks`);
	await page.waitForFunction(() => window.cur_list?.page?.kt_report_menu, null, { timeout: 30000 });
	check("1c Task Board has the menu entry", true);
	await page.evaluate(() => $(".menu-btn-group .dropdown-toggle, .menu-btn-group button").first().trigger("click"));
	await shot(page, `${label}-7-board-menu.png`);
	await page.keyboard.press("Escape");

	// ITEM 1, the dialog and the task it makes
	await open_task(page, plain.name);
	await page.click(".kt-report");
	await page.waitForSelector(".modal.show [data-fieldname=subject]");
	const prefilled = await page.inputValue(".modal.show input[data-fieldname=subject]");
	check("1d dialog opens with '[Technology] ' in the subject", prefilled === "[Technology] ", JSON.stringify(prefilled));
	await page.waitForTimeout(400);
	const caret = await page.evaluate(() => { const i = document.querySelector(".modal.show input[data-fieldname=subject]"); return [document.activeElement === i, i.selectionStart, i.value.length]; });
	check("1e cursor is in the subject, after the prefix", caret[0] && caret[1] === caret[2], JSON.stringify(caret));
	await page.click(".modal.show .modal-footer .btn-primary");
	await page.waitForSelector(".msgprint-dialog.show, .modal.show >> text=Missing Values", { timeout: 5000 }).catch(() => {});
	const refused = await page.locator(".modal.show >> text=Missing Values").count();
	check("1f prefix alone is refused (Frappe lists the missing 'Done when')", refused > 0, "no refusal shown");
	await page.locator(".modal.show", { hasText: "Missing Values" }).locator(".btn-modal-close").first().click(); // closes Frappe's message only
	await page.waitForTimeout(500);
	check("1f2 the report dialog is still open after the refusal", (await page.locator(".modal.show input[data-fieldname=subject]").count()) === 1);
	const subject = `[Technology] Linear test ${tag}: board card is cut off`;
	await page.fill(".modal.show input[data-fieldname=subject]", subject);
	await page.fill(".modal.show textarea[data-fieldname=done_when]", "the card shows its whole title on a phone");
	await shot(page, `${label}-8-report-dialog.png`);
	await page.click(".modal.show .modal-footer .btn-primary");
	await page.waitForSelector(".modal.show", { state: "detached", timeout: 10000 });
	await page.waitForTimeout(800);
	const made = await page.evaluate(async (s) => {
		const q = new URLSearchParams({ filters: JSON.stringify([["subject", "=", s]]), fields: JSON.stringify(["name", "project", "description", "_assign", "status"]) });
		return (await (await fetch(`/api/resource/Task?${q}`)).json()).data;
	}, subject);
	check("1g exactly one task was made", made.length === 1, JSON.stringify(made));
	const t = made[0] || {};
	check("1h it is on PROJ-0001 Operations", t.project === "PROJ-0001", t.project);
	check("1i it has a 'Done when' line and a 'Reported from' line (page and screen size)", /Done when: the card shows/.test(t.description || "") && /Reported from: \/desk\/task\/.*screen \d+ x \d+/.test(t.description || ""), t.description);
	check("1j it has one assignee, the reporter", JSON.stringify(JSON.parse(t._assign || "[]")) === JSON.stringify(["Administrator"]), t._assign);
	await shot(page, `${label}-9-after-report.png`);
	await ctx.close();
}

try {
	await run("desktop", { width: 1280, height: 800 }, false);
	await run("phone", { width: 390, height: 844 }, true);
} finally {
	await browser.close();
}
console.log(failed ? `\n${failed} check(s) FAILED` : "\nall checks passed");
process.exit(failed ? 1 : 0);
