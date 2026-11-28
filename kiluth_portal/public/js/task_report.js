// Report a problem (Poom, 2026-11-28, from the Linear study): one tap from the screen where
// the problem is seen to a small task on PROJ-0001 Operations. Fixing a small thing counts
// as much as building a big one, so logging it has to cost almost nothing.
//
// The task is a normal task: the title starts with [Technology] (Operations rule), "Done when"
// is a line in the description (house rule), and it has one assignee, the reporter, set through
// hand-over like the Add task form does. Nobody else is assigned: that needs Poom's yes.
frappe.provide("kiluth.tasks");

(() => {
	if (kiluth.tasks.report_problem) return;

	const PROJECT = "PROJ-0001";
	const PREFIX = "[Technology] ";

	/** Where the person is, without anything personal: the page path and the screen size. */
	function where() {
		return `${location.pathname}${location.search}${location.hash}`.slice(0, 300);
	}

	kiluth.tasks.report_problem = function () {
		const here = where();
		const size = `${window.innerWidth} x ${window.innerHeight}`;
		const dialog = new frappe.ui.Dialog({
			title: __("Report a problem"),
			fields: [
				{ fieldname: "subject", fieldtype: "Data", label: __("Subject"), reqd: 1, default: PREFIX },
				{ fieldname: "done_when", fieldtype: "Small Text", label: __("Done when"), reqd: 1, max_height: "96px" },
				{
					fieldtype: "HTML",
					options: `<p class="text-muted small kt-report-note">${__("Added to {0} Operations and assigned to you. It records this page and your screen size.", [PROJECT])}</p>`,
				},
			],
			primary_action_label: __("Add task"),
			primary_action(values) {
				const subject = (values.subject || "").trim();
				const done = (values.done_when || "").trim().replace(/\s+/g, " ");
				if (!subject.replace(/^\[[^\]]*\]\s*/, "") || !done) {
					frappe.show_alert({ message: __("Say what is wrong and what done means"), indicator: "orange" });
					return;
				}
				dialog.disable_primary_action();
				const description =
					`<p>${__("Done when")}: ${frappe.utils.escape_html(done)}</p>` +
					`<p>${__("Reported from")}: ${frappe.utils.escape_html(here)} (${__("screen")} ${size})</p>`;
				frappe
					.xcall("frappe.client.save", { doc: { doctype: "Task", subject, project: PROJECT, description } })
					.then((doc) =>
						frappe
							.xcall("kiluth_portal.utils.task_page.hand_over", { task: doc.name, to_user: frappe.session.user })
							.catch(() => frappe.show_alert({ message: __("Task added, but not assigned"), indicator: "orange" }))
							.then(() => doc)
					)
					.then((doc) => {
						dialog.hide();
						frappe.show_alert({
							message: `${__("Added")} <a href="${frappe.utils.get_form_link("Task", doc.name)}">${frappe.utils.escape_html(doc.name)}</a>`,
							indicator: "green",
						});
						window.cur_list?.doctype === "Task" && cur_list.refresh();
					})
					.catch(() => dialog.enable_primary_action()); // Frappe already showed why
			},
		});
		dialog.show();
		// iPhones zoom the page when a field under 16px takes focus.
		dialog.$wrapper.find(".form-control").css("font-size", "16px");
		// The cursor goes to the end of the prefix, ready to type.
		const input = dialog.get_field("subject").$input;
		setTimeout(() => {
			input.trigger("focus");
			const end = input.val().length;
			input[0].setSelectionRange?.(end, end);
		}, 150);
	};

	/** The menu entry, on any page that has a menu. Safe to call twice. */
	kiluth.tasks.add_report_menu = function (page) {
		if (page.kt_report_menu) return;
		page.kt_report_menu = true;
		page.add_menu_item(__("Report a problem"), () => kiluth.tasks.report_problem(), false);
	};
})();
