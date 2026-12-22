"""Fixes for the AI fallback of frappe_whatsapp_chatbot.

frappe_whatsapp_chatbot sends its Default Response whenever the AI reply fails. This module
patches the chatbot app at runtime:

1. Anthropic replies: read the first text block of the answer. Current Claude models return a
   thinking block first, so the chatbot app's `response.content[0].text` always failed.
2. Fallback throttle: when the AI is enabled but fails, send the Default Response to a number
   at most once per `whatsapp_chat_fix_fallback_hours` (site config, default 6 hours).
3. Alert: when that fallback is sent, notify every enabled Sales Manager, so a person replies.

`apply()` runs from the before_request and before_job hooks. It is safe to call many times.
"""

import frappe
from frappe import _

ALERT_ROLE = "Sales Manager"
FALLBACK_HOURS_DEFAULT = 6
HISTORY_TEXT_LIMIT = 200

# Models that accept output_config.effort. Low effort keeps FAQ answers fast and cheap.
EFFORT_MODEL_PREFIXES = (
	"claude-haiku-5",
	"claude-sonnet-5",
	"claude-opus-5",
	"claude-fable-5",
	"claude-opus-4-6",
	"claude-opus-4-7",
	"claude-opus-4-8",
	"claude-sonnet-4-6",
)

PATCH_MARK = "_whatsapp_chat_fix_patch"

# The chatbot app's own send_response, kept so the wrapper can call it.
_original = {}
_state = {"done": False}


def apply():
	"""Patch frappe_whatsapp_chatbot once per process. Does nothing if that app is missing."""
	if _state["done"]:
		return
	_state["done"] = True

	try:
		from frappe_whatsapp_chatbot.chatbot.ai_responder import AIResponder
		from frappe_whatsapp_chatbot.chatbot.processor import ChatbotProcessor
	except ImportError:
		return

	if not getattr(AIResponder.anthropic_response, PATCH_MARK, False):
		AIResponder.anthropic_response = anthropic_response

	if not getattr(ChatbotProcessor.send_response, PATCH_MARK, False):
		_original["send_response"] = ChatbotProcessor.send_response
		ChatbotProcessor.send_response = send_response


def anthropic_response(self, message, conversation_history):
	"""Replacement for AIResponder.anthropic_response: same prompt, reads the text blocks."""
	try:
		import anthropic
	except ImportError:
		frappe.log_error("Anthropic library not installed. Run: pip install anthropic")
		return None

	try:
		messages = []
		if self.include_history and conversation_history:
			for msg in conversation_history[-self.history_limit :]:
				text = (msg.get("message") or "").strip()[:HISTORY_TEXT_LIMIT]
				if not text:
					continue  # the API rejects empty text
				role = "user" if msg.get("direction") == "Incoming" else "assistant"
				if not messages and role == "assistant":
					continue  # the first message must come from the user
				messages.append({"role": role, "content": text})
		messages.append({"role": "user", "content": message})

		system = self.system_prompt
		context = self.build_context()
		if context:
			system += f"\n\nHere is relevant information you can use to answer questions:\n{context}"

		kwargs = {}
		if (self.model or "").startswith(EFFORT_MODEL_PREFIXES):
			# extra_body works on old SDK versions that have no output_config argument
			kwargs["extra_body"] = {"output_config": {"effort": "low"}}

		client = anthropic.Anthropic(api_key=self.api_key)
		response = client.messages.create(
			model=self.model,
			max_tokens=int(self.max_tokens),
			system=system,
			messages=messages,
			**kwargs,
		)

		text = "".join(block.text for block in response.content if block.type == "text").strip()
		if not text:
			frappe.log_error(f"Anthropic API returned no text (stop_reason: {response.stop_reason})")
			return None
		return text

	except Exception as e:
		frappe.log_error(f"Anthropic API error: {e!s}")
		return None


anthropic_response._whatsapp_chat_fix_patch = True


def send_response(self, response):
	"""Wrapper for ChatbotProcessor.send_response that throttles the AI-failure fallback."""
	original = _original["send_response"]
	if not _is_ai_fallback(self, response):
		return original(self, response)

	try:
		first = _claim_fallback(self.account, self.phone_number)
	except Exception:
		frappe.log_error("WhatsApp Chat Fix: fallback throttle failed")
		first = True  # without the cache, behave like the chatbot app

	if not first:
		return None  # the customer already has the fallback; a person replies

	result = original(self, response)
	_alert(self)
	return result


send_response._whatsapp_chat_fix_patch = True


def _is_ai_fallback(processor, response):
	"""True when the chatbot sends its Default Response because the AI reply failed."""
	if not isinstance(response, str) or "whatsapp_chat_fix" not in frappe.get_installed_apps():
		return False
	settings = processor.get_chatbot_settings()
	return bool(settings and settings.enable_ai and response == settings.default_response)


def _claim_fallback(account, phone_number):
	"""Return True for the first fallback to this number in the window, False afterwards."""
	hours = frappe.utils.cint(frappe.conf.get("whatsapp_chat_fix_fallback_hours")) or FALLBACK_HOURS_DEFAULT
	key = frappe.cache.make_key(f"whatsapp_chat_fix:fallback:{account}:{phone_number}")
	# SET NX is atomic, so two messages arriving together send only one fallback
	return bool(frappe.cache.set(key, 1, nx=True, ex=hours * 3600))


def _alert(processor):
	"""Notify Sales Managers that a customer got the fallback and needs a reply."""
	try:
		users = _role_users(ALERT_ROLE)
		if not users:
			frappe.log_error(f"WhatsApp Chat Fix: no enabled user has the {ALERT_ROLE} role to alert")
			return

		phone = frappe.utils.escape_html(processor.phone_number or "")
		text = frappe.utils.escape_html((processor.message_text or "")[:HISTORY_TEXT_LIMIT])
		subject = _("The WhatsApp chatbot could not answer {0}. Please reply to the customer.").format(phone)
		details = _(
			"The AI reply failed, so the customer got the Default Response. Check the Error Log for the cause."
		)

		from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

		enqueue_create_notification(
			users,
			{
				"type": "Alert",
				"document_type": "WhatsApp Message",
				"document_name": processor.message_name,
				"subject": subject,
				"email_content": f"<p>{subject}</p><p>{_('Message')}: {text}</p><p>{details}</p>",
			},
		)
	except Exception:
		frappe.log_error("WhatsApp Chat Fix: Sales Manager alert failed")


def _role_users(role):
	holders = frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent")
	if not holders:
		return []
	return frappe.get_all(
		"User",
		filters={"name": ["in", holders], "enabled": 1, "user_type": "System User"},
		pluck="name",
	)
