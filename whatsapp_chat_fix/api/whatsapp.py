"""WhatsApp in the CRM v16 frontend, on frappe_whatsapp.

CRM 16.10 moved its WhatsApp tab onto the `whatsapp` app (WA Message). For sites that stay
on frappe_whatsapp, this module brings back what CRM 1.92 did with `WhatsApp Message`:
messages are linked to their Lead or Deal, assigned agents are notified, and the CRM Form
Scripts that whatsapp_chat_fix installs (see whatsapp_chat_fix.install) read and send the conversation here.
"""

import json
from urllib.parse import quote

import frappe
from frappe import _

ALLOWED_ROLES = ("System Manager", "Sales Manager", "Sales User")
CRM_DOCTYPES = ("CRM Lead", "CRM Deal")
REALTIME_EVENT = "whatsapp_chat_fix_message"
MESSAGE = "WhatsApp Message"
TEMPLATE = "WhatsApp Templates"
# frappe_whatsapp saves every webhook payload here, Meta's "failed" statuses with their errors too
WEBHOOK_LOG = "WhatsApp Notification Log"
MAX_FAILURES_LOOKED_UP = 20

MESSAGE_FIELDS = [
	"name",
	"type",
	"to",
	"from",
	"content_type",
	"message_type",
	"attach",
	"template",
	"use_template",
	"message_id",
	"is_reply",
	"reply_to_message_id",
	"creation",
	"message",
	"status",
	"reference_doctype",
	"reference_name",
	"template_parameters",
	"template_header_parameters",
]


def _ready() -> bool:
	"""CRM and frappe_whatsapp are both on the site."""
	installed = frappe.get_installed_apps()
	return "crm" in installed and "frappe_whatsapp" in installed


def validate_access(reference_doctype=None, reference_name=None, permtype="read"):
	"""Only sales roles use WhatsApp from CRM, and only on records they may read."""
	if not any(role in ALLOWED_ROLES for role in frappe.get_roles()):
		frappe.throw(_("Only sales users can access WhatsApp features."), frappe.PermissionError)

	if not (reference_doctype and reference_name):
		return None

	if reference_doctype not in CRM_DOCTYPES:
		frappe.throw(_("WhatsApp is available only on CRM Leads and Deals."), frappe.PermissionError)
	if not frappe.db.exists(reference_doctype, reference_name):
		frappe.throw(
			_("Reference document {0} {1} does not exist.").format(reference_doctype, reference_name),
			frappe.DoesNotExistError,
		)
	reference_doc = frappe.get_doc(reference_doctype, reference_name)
	if not reference_doc.has_permission(permtype):
		frappe.throw(
			_("Not permitted to access reference document {0} {1}.").format(reference_doctype, reference_name),
			frappe.PermissionError,
		)
	return reference_doc


# --- WhatsApp Message doc events -------------------------------------------------------


def link_reference(doc, method=None):
	"""Link a message without a reference to the Deal or Lead with the customer's number.

	Messages from the webhook, the chatbot and the Desk bubble carry no reference. Ones sent
	from CRM already name their Lead or Deal, and other references are left as they are.
	"""
	if not _ready() or doc.reference_doctype or doc.reference_name:
		return

	number = doc.get("from") if doc.type == "Incoming" else doc.get("to")
	if not number:
		return

	try:
		name, doctype = _find_lead_or_deal(number)
	except Exception:
		frappe.log_error(title="whatsapp_chat_fix: could not link WhatsApp message to CRM")
		return

	if doctype in CRM_DOCTYPES and name:
		doc.reference_doctype = doctype
		doc.reference_name = name


def _find_lead_or_deal(number: str):
	try:
		# CRM 16: server-side lookup, deals first, then open leads; skips Contacts.
		from crm.integrations.api import find_lead_or_deal_from_number
	except ImportError:
		# CRM 1.x
		from crm.integrations.api import get_contact_lead_or_deal_from_number as find_lead_or_deal_from_number

	return find_lead_or_deal_from_number(number)


def on_update(doc, method=None):
	"""Tell open CRM dialogs to reload, and notify the record's agents of incoming messages."""
	if not _ready() or doc.reference_doctype not in CRM_DOCTYPES or not doc.reference_name:
		return

	frappe.publish_realtime(
		REALTIME_EVENT,
		{"reference_doctype": doc.reference_doctype, "reference_name": doc.reference_name},
		after_commit=True,
	)
	if doc.type == "Incoming":
		_notify_agents(doc)


def _notify_agents(doc):
	try:
		from crm.api.doc import get_assignees
		from crm.fcrm.doctype.crm_notification.crm_notification import notify_user
	except ImportError:
		return

	label = doc.reference_doctype[4:].lower()
	safe_name = frappe.utils.escape_html(doc.reference_name)
	notification_text = f"""
		<div class="mb-2 leading-5 text-ink-gray-5">
			<span class="font-medium text-ink-gray-9">{_("You")}</span>
			<span>{_("received a whatsapp message in {0}").format(label)}</span>
			<span class="font-medium text-ink-gray-9">{safe_name}</span>
		</div>
	"""
	for user in get_assignees(doc.reference_doctype, doc.reference_name):
		notify_user(
			{
				"owner": doc.owner,
				"assigned_to": user,
				"notification_type": "WhatsApp",
				"message": doc.message,
				"notification_text": notification_text,
				"reference_doctype": MESSAGE,
				"reference_docname": doc.name,
				"redirect_to_doctype": doc.reference_doctype,
				"redirect_to_docname": doc.reference_name,
			}
		)


# --- API for the CRM Form Script dialog ----------------------------------------------------


@frappe.whitelist()
def is_enabled() -> bool:
	"""frappe_whatsapp has an active default outgoing account."""
	if not _ready() or not frappe.db.exists("DocType", "WhatsApp Account"):
		return False
	if not any(role in ALLOWED_ROLES for role in frappe.get_roles()):
		return False
	return bool(frappe.db.exists("WhatsApp Account", {"status": "Active", "is_default_outgoing": 1}))


@frappe.whitelist()
def get_conversation(reference_doctype: str, reference_name: str) -> dict:
	"""The record's messages, oldest first, and the number replies go to.

	A Deal also shows the messages of the Lead it came from, as CRM 1.92 did.
	"""
	reference_doc = validate_access(reference_doctype, reference_name)
	references = [(reference_doctype, reference_name)]
	if reference_doctype == "CRM Deal" and reference_doc.get("lead"):
		lead = reference_doc.get("lead")
		if frappe.db.exists("CRM Lead", lead) and frappe.has_permission("CRM Lead", "read", lead):
			references.insert(0, ("CRM Lead", lead))

	messages = []
	for doctype, name in references:
		messages += frappe.get_all(
			MESSAGE,
			filters={"reference_doctype": doctype, "reference_name": name},
			fields=MESSAGE_FIELDS,
			order_by="creation asc",
		)
	messages.sort(key=lambda m: m["creation"])

	_add_template_text(messages)
	_add_reactions(messages)
	_add_failures(messages)
	names = {}
	for message in messages:
		message["from_name"] = _from_name(message, names) if message["from"] else _("You")
	_add_replies(messages)

	last_incoming = next((m["creation"] for m in reversed(messages) if m["type"] == "Incoming"), None)
	return {
		"messages": [m for m in messages if m["content_type"] != "reaction"],
		"to": get_recipient(reference_doc),
		"references": [list(r) for r in references],
		"last_incoming": last_incoming,
	}


@frappe.whitelist()
def get_templates() -> list[dict]:
	"""Approved templates for the template picker."""
	validate_access()
	return frappe.get_all(
		TEMPLATE,
		filters={"status": "APPROVED"},
		fields=["name", "template_name", "language_code", "template", "header", "footer"],
		order_by="template_name asc",
	)


@frappe.whitelist()
def send_message(
	reference_doctype: str,
	reference_name: str,
	message: str | None = None,
	attach: str | None = None,
	reply_to: str | None = None,
	content_type: str = "text",
	to: str | None = None,
) -> str:
	"""Send a text or media message from a Lead or Deal; returns the WhatsApp Message name."""
	reference_doc = validate_access(reference_doctype, reference_name)
	to = to or get_recipient(reference_doc)
	if not to:
		frappe.throw(_("This record has no mobile number to send WhatsApp messages to."))
	if not (message or attach):
		frappe.throw(_("Type a message first."))

	doc = frappe.new_doc(MESSAGE)
	if reply_to:
		reply_doc = _readable_message(reply_to)
		doc.update({"is_reply": 1, "reply_to_message_id": reply_doc.message_id})

	doc.update(
		{
			"type": "Outgoing",
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"message": message or attach,
			"to": to,
			"attach": attach,
			"content_type": content_type,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


@frappe.whitelist()
def send_template(reference_doctype: str, reference_name: str, template: str, to: str | None = None) -> str:
	"""Send an approved template; frappe_whatsapp fills its variables from the record."""
	reference_doc = validate_access(reference_doctype, reference_name)
	to = to or get_recipient(reference_doc)
	if not to:
		frappe.throw(_("This record has no mobile number to send WhatsApp messages to."))
	if frappe.db.get_value(TEMPLATE, template, "status") != "APPROVED":
		frappe.throw(_("Template {0} is not approved.").format(template))

	doc = frappe.new_doc(MESSAGE)
	doc.update(
		{
			"type": "Outgoing",
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"message_type": "Template",
			"message": "Template message",
			"content_type": "text",
			"use_template": 1,
			"template": template,
			"to": to,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


@frappe.whitelist()
def react(emoji: str, reply_to: str) -> str:
	"""React to a message with an emoji."""
	reply_doc = _readable_message(reply_to)
	to = (reply_doc.type == "Incoming" and reply_doc.get("from")) or reply_doc.to
	doc = frappe.new_doc(MESSAGE)
	doc.update(
		{
			"type": "Outgoing",
			"reference_doctype": reply_doc.reference_doctype,
			"reference_name": reply_doc.reference_name,
			"message": emoji,
			"to": to,
			"reply_to_message_id": reply_doc.message_id,
			"content_type": "reaction",
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def get_recipient(reference_doc) -> str | None:
	"""The Lead's mobile number; for a Deal, its primary contact's, then the Deal's own."""
	if reference_doc.doctype == "CRM Deal":
		for contact in reference_doc.get("contacts") or []:
			if contact.get("is_primary") and contact.get("contact"):
				mobile_no = frappe.db.get_value("Contact", contact.contact, "mobile_no")
				if mobile_no:
					return mobile_no
	return reference_doc.get("mobile_no")


def _readable_message(name: str):
	validate_access()
	if not frappe.db.exists(MESSAGE, name):
		frappe.throw(_("Referenced WhatsApp message does not exist."), frappe.DoesNotExistError)
	doc = frappe.get_doc(MESSAGE, name)
	validate_access(doc.reference_doctype, doc.reference_name)
	return doc


def _add_template_text(messages):
	"""Put each template message's rendered body, header and footer on it."""
	templates = {}
	for message in messages:
		if message["message_type"] != "Template" or not message["template"]:
			continue
		if message["template"] not in templates:
			templates[message["template"]] = (
				frappe.db.get_value(
					TEMPLATE,
					message["template"],
					["template_name", "template", "header", "footer"],
					as_dict=True,
				)
				or False
			)
		template = templates[message["template"]]
		if not template:
			continue
		message["template_name"] = template.template_name
		message["template"] = _fill(template.template, message["template_parameters"])
		message["header"] = _fill(template.header, message["template_header_parameters"])
		message["footer"] = template.footer


def _fill(text, parameters):
	if not text or not parameters:
		return text or ""
	try:
		values = json.loads(parameters)
	except ValueError:
		return text
	if isinstance(values, dict):
		values = list(values.values())
	for i, value in enumerate(values or [], start=1):
		text = text.replace("{{" + str(i) + "}}", str(value))
	return text


def _add_reactions(messages):
	by_id = {m["message_id"]: m for m in messages if m["message_id"]}
	for reaction in messages:
		if reaction["content_type"] == "reaction":
			target = by_id.get(reaction["reply_to_message_id"])
			if target:
				target["reaction"] = reaction["message"]


def _add_failures(messages):
	"""Put Meta's error and a Desk link on each failed outgoing message.

	frappe_whatsapp keeps only the status "failed"; the reason is in the webhook payload it
	logged. The link opens that log entry for users who may read it (System Managers), and
	the WhatsApp Message itself for everyone else.
	"""
	failed = [m for m in messages if m["type"] == "Outgoing" and (m["status"] or "").lower() == "failed"]
	if not failed:
		return

	can_read_log = frappe.db.exists("DocType", WEBHOOK_LOG) and frappe.has_permission(WEBHOOK_LOG, "read")
	for message in failed:
		message["error_link"] = _desk_url(MESSAGE, message["name"])

	if not frappe.db.exists("DocType", WEBHOOK_LOG):
		return

	# Newest first: the failures an agent looks at are the recent ones.
	for message in failed[::-1][:MAX_FAILURES_LOOKED_UP]:
		if not message["message_id"]:
			continue
		entries = frappe.get_all(
			WEBHOOK_LOG,
			filters={"template": "Webhook", "meta_data": ["like", f"%{message['message_id']}%"]},
			fields=["name", "meta_data"],
			order_by="creation desc",
			limit=5,
		)
		for entry in entries:
			error = _failed_status_error(entry.meta_data, message["message_id"])
			if error is None:
				continue
			message["error"] = error or _("WhatsApp did not deliver this message.")
			if can_read_log:
				message["error_link"] = _desk_url(WEBHOOK_LOG, entry.name)
			break


def _failed_status_error(meta_data, message_id):
	"""Meta's error text for message_id's "failed" status in one webhook payload.

	None when the payload has no such status, "" when it has one without error details.
	"""
	try:
		payload = json.loads(meta_data or "{}")
	except ValueError:
		return None

	entries = payload.get("entry") if isinstance(payload, dict) else None
	if isinstance(entries, dict):
		entries = [entries]
	for entry in entries or []:
		for change in entry.get("changes") or []:
			for status in (change.get("value") or {}).get("statuses") or []:
				if status.get("id") != message_id or status.get("status") != "failed":
					continue
				parts = []
				for error in status.get("errors") or []:
					detail = (error.get("error_data") or {}).get("details") or error.get("message") or ""
					title = error.get("title") or ""
					code = f" ({error['code']})" if error.get("code") else ""
					parts.append(": ".join(p for p in [f"{title}{code}".strip(), detail] if p))
				return "; ".join(parts)
	return None


def _desk_url(doctype: str, name: str) -> str:
	return f"/app/{frappe.scrub(doctype).replace('_', '-')}/{quote(str(name), safe='')}"


def _add_replies(messages):
	by_id = {m["message_id"]: m for m in messages if m["message_id"]}
	for message in messages:
		if not message["is_reply"]:
			continue
		replied = by_id.get(message["reply_to_message_id"])
		if not replied:
			continue
		text = replied["template"] if replied["message_type"] == "Template" else replied["message"]
		message["reply_message"] = text
		message["reply_to"] = replied["name"]
		message["reply_to_type"] = replied["type"]
		message["reply_to_from"] = replied["from_name"]


def _from_name(message, cache) -> str:
	key = (message["reference_doctype"], message["reference_name"])
	if key in cache:
		return cache[key]

	name = ""
	if key[0] in CRM_DOCTYPES and key[1] and frappe.db.exists(*key):
		doc = frappe.get_doc(*key)
		if key[0] == "CRM Deal":
			primary = next((c for c in doc.get("contacts") or [] if c.get("is_primary")), None)
			name = (primary and (primary.get("full_name") or primary.get("mobile_no"))) or doc.get("lead_name")
		else:
			name = " ".join(n for n in [doc.get("first_name"), doc.get("last_name")] if n)
	cache[key] = name or message["from"]
	return cache[key]
