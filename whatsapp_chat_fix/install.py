"""Set up whatsapp_chat_fix's CRM WhatsApp dialog on install and on every migrate."""

from pathlib import Path

import frappe
from frappe.permissions import add_permission, update_permission_property

FORM_SCRIPT_SOURCE = Path(__file__).parent / "form_scripts" / "whatsapp_dialog.js"
FORM_SCRIPTS = {
	# CRM Form Script name: (DocType, class name CRM looks for)
	"WhatsApp Chat Fix (CRM Lead)": ("CRM Lead", "CRMLead"),
	"WhatsApp Chat Fix (CRM Deal)": ("CRM Deal", "CRMDeal"),
}
# Created by this app while it was named chat_fix. Their code calls chat_fix.api, which is gone.
LEGACY_FORM_SCRIPTS = ("chat_fix WhatsApp (CRM Lead)", "chat_fix WhatsApp (CRM Deal)")
SALES_ROLES = ("Sales Manager", "Sales User")
WHATSAPP_DOCTYPES = ("WhatsApp Message", "WhatsApp Templates")


def after_install():
	setup_crm_whatsapp()


def after_migrate():
	setup_crm_whatsapp()


def after_app_install(app_name):
	if app_name in ("crm", "frappe_whatsapp"):
		setup_crm_whatsapp()


def before_uninstall():
	"""Remove this app's Form Scripts: CRM Form Scripts belong to no module, so uninstall keeps them."""
	_delete_form_scripts(list(FORM_SCRIPTS) + list(LEGACY_FORM_SCRIPTS))


def _delete_form_scripts(names):
	if not frappe.db.exists("DocType", "CRM Form Script"):
		return
	for name in names:
		if frappe.db.exists("CRM Form Script", name):
			frappe.delete_doc("CRM Form Script", name, ignore_permissions=True, force=True)


def setup_crm_whatsapp():
	installed = frappe.get_installed_apps()
	if "crm" not in installed or "frappe_whatsapp" not in installed:
		return
	sync_form_scripts()
	add_sales_roles()


def sync_form_scripts():
	"""Create the Lead and Deal Form Scripts, and keep their code current.

	The `enabled` flag is left as the site has it, so an admin can switch the dialog off.
	"""
	if not frappe.db.exists("DocType", "CRM Form Script"):
		return

	_delete_form_scripts(LEGACY_FORM_SCRIPTS)
	source = FORM_SCRIPT_SOURCE.read_text()
	for name, (doctype, class_name) in FORM_SCRIPTS.items():
		script = source.replace("__CLASS__", class_name).replace("__DOCTYPE__", doctype)
		if frappe.db.exists("CRM Form Script", name):
			if frappe.db.get_value("CRM Form Script", name, "script") != script:
				frappe.db.set_value("CRM Form Script", name, "script", script)
			continue

		frappe.get_doc(
			{
				"doctype": "CRM Form Script",
				"dt": doctype,
				"view": "Form",
				"enabled": 1,
				"is_standard": 0,
				"script": script,
			}
		).insert(ignore_permissions=True, set_name=name)


def add_sales_roles():
	"""Sales roles read and send WhatsApp messages, as CRM 1.92 set up for frappe_whatsapp."""
	for doctype in WHATSAPP_DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in SALES_ROLES:
			if not frappe.db.exists("Role", role):
				continue
			if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role}):
				continue
			add_permission(doctype, role, 0, "read")
			if doctype == "WhatsApp Message":
				update_permission_property(doctype, role, 0, "write", 1)
				update_permission_property(doctype, role, 0, "create", 1)
