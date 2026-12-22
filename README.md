## WhatsApp Chat Fix

Frappe v16 fixes for WhatsApp on sites that use `frappe_whatsapp`:

- shows the `whatsapp_chat` chat bubble on every Desk page;
- brings WhatsApp back to Frappe CRM 16 Leads and Deals as a dialog.

Owned and maintained by **Toshal Infotech**. Author: **Krunal Jariwala** (krunal@toshalinfotech.com).

### Why this app exists

- **Desk chat bubble.** Frappe v16 Desk has no top navbar. `whatsapp_chat` puts its chat icon in that
  navbar and hides its floating bubble on Desk, so Desk shows no way into the chat. WhatsApp Chat Fix adds a
  stylesheet that shows the floating bubble on every Desk page.
- **CRM WhatsApp.** CRM 16.10 moved its WhatsApp tab onto the separate `whatsapp` app (`WA Message`).
  Sites that stay on `frappe_whatsapp` (`WhatsApp Message`) lost the tab. WhatsApp Chat Fix brings back what
  CRM 1.92 did with `frappe_whatsapp` and adds a **WhatsApp** button to Lead and Deal pages.

### Features

On the CRM Lead and Deal pages, the **WhatsApp** button opens the conversation in a dialog:

- the message thread: text, templates, images, files, replies and reactions;
- status badges: **Sent**, **Delivered**, **Read** and **Failed**;
- on a **Failed** badge, Meta's error text and a link to it in Desk: the webhook log entry for
  System Managers, the WhatsApp Message for other users;
- **Send** for text and **Send template** for approved templates; `frappe_whatsapp` fills the
  template variables from the record;
- with more than one active WhatsApp Account, a **From** picker. It starts on the account the
  customer last wrote to, since WhatsApp's 24-hour window is per business number. The template list
  shows only that account's templates, and each message shows the account it went through;
- live refresh when a message for the record arrives;
- a warning when the customer has not written in 24 hours, since WhatsApp then accepts only a template.

On the server:

- every `WhatsApp Message` without a reference is linked to the Deal or Lead with the customer's
  number (messages from the webhook, the chatbot and the Desk bubble);
- assigned agents get a CRM notification for each incoming message;
- the Sales Manager and Sales User roles get access to `WhatsApp Message` and `WhatsApp Templates`.

With [frappe_whatsapp_chatbot](https://github.com/shridarpatil/frappe_whatsapp_chatbot) and its AI
reply enabled:

- Anthropic replies work with current Claude models. The chatbot app read only the first block of
  the answer, which is a thinking block on those models, so every AI reply failed and the customer
  got the Default Response. WhatsApp Chat Fix reads the text blocks, asks for low effort on models
  that support it, and installs the `anthropic` package.
- When the AI reply fails, a number gets the Default Response at most once every 6 hours. Set
  `whatsapp_chat_fix_fallback_hours` in `site_config.json` to change the window.
- Each time that fallback is sent, every enabled Sales Manager gets a Desk notification with the
  number and the message, so a person replies.

With the AI reply enabled, the Default Response is sent only when the AI fails. Write it as an
"our team will get back to you" message.

### Requirements

- Frappe v16
- [whatsapp_chat](https://github.com/shridarpatil/whatsapp_chat), which needs
  [frappe_whatsapp](https://github.com/shridarpatil/frappe_whatsapp). `required_apps` in `hooks.py`
  names it, so the site refuses to install WhatsApp Chat Fix without it.
- Frappe CRM 16, for the CRM dialog. Without CRM, only the Desk bubble fix applies.

The CRM dialog is for sites that do **not** use the `whatsapp` app. With the `whatsapp` app
installed, CRM shows its own WhatsApp tab.

### Installation

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/shridarpatil/frappe_whatsapp
bench get-app https://github.com/shridarpatil/whatsapp_chat
bench get-app $URL_OF_THIS_REPO --branch version-16
bench --site $SITE install-app frappe_whatsapp whatsapp_chat whatsapp_chat_fix
bench --site $SITE clear-cache
```

On Frappe Cloud, add `frappe_whatsapp`, `whatsapp_chat` and this repository to the bench, deploy,
then install them on the site in that order.

Upgrading from the app's old name `chat_fix`: uninstall `chat_fix` from the site, then install
`whatsapp_chat_fix`. Installing removes the old `chat_fix WhatsApp (CRM Lead)` and
`chat_fix WhatsApp (CRM Deal)` Form Scripts.

Installing creates two CRM Form Scripts, `WhatsApp Chat Fix (CRM Lead)` and
`WhatsApp Chat Fix (CRM Deal)`. Every `bench migrate` rewrites their code from
`whatsapp_chat_fix/form_scripts/whatsapp_dialog.js` and leaves their **Enabled** setting alone:

- to switch the dialog off, untick **Enabled** on those Form Scripts;
- to customise it, copy the script into a new Form Script and disable the `whatsapp_chat_fix` one.

### How to check it works

1. Hard-reload a Desk page (`/app`). The chat bubble shows at the bottom right.
2. Open a CRM Lead that has a mobile number and click **WhatsApp**. The conversation loads.
3. Send a text. It reaches the phone and gets a **Sent** badge, then **Delivered** and **Read**.
4. Reply from the phone. The reply shows in the open dialog without a reload.

### Limits

- `/crm` is CRM's own frontend and does not load Desk apps, so the chat bubble does not show there.
  Use the **WhatsApp** button on the Lead or Deal.
- CRM's mobile layout hides header buttons, so the **WhatsApp** button does not show on phones.
- Messages received after the CRM 16 upgrade and before WhatsApp Chat Fix was installed are not linked to a
  Lead or Deal, so the dialog does not show them.
- The error lookup searches the webhook log for each failed message, the newest 20 per
  conversation. On a very large log it slows the dialog.

### Contributing

This app uses `pre-commit` for code formatting and linting. [Install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/whatsapp_chat_fix
pre-commit install
```

Pre-commit runs ruff, eslint, prettier and pyupgrade.

### License

MIT. Copyright (c) 2026 Toshal Infotech. See [license.txt](license.txt).
