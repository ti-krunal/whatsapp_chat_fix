// WhatsApp conversation on the __DOCTYPE__ page, on frappe_whatsapp.
// Installed by the whatsapp_chat_fix app, which rewrites this script on every migrate:
// to customise it, copy it into a new CRM Form Script and disable this one.
const CFWA_API = 'whatsapp_chat_fix.api.whatsapp'
const CFWA_EVENT = 'whatsapp_chat_fix_message'
const CFWA_ACTION = 'WhatsApp'

function cfwaEscape(value) {
  const map = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
  return String(value ?? '').replace(/[&<>"']/g, (c) => map[c])
}

function cfwaSafeUrl(url) {
  url = String(url || '')
  return /^(\/files\/|\/private\/files\/|https?:\/\/)/.test(url) ? url : ''
}

function cfwaTime(value) {
  if (!value) return ''
  const date = new Date(String(value).replace(' ', 'T'))
  return isNaN(date) ? String(value) : date.toLocaleString()
}

function cfwaError(err) {
  const messages = err?.messages || err?.exc_type && [err.exc_type]
  return (messages && messages[0]) || err?.message || 'WhatsApp request failed'
}

function cfwaEl(id) {
  return window.document.getElementById(id)
}

function cfwaContent(m) {
  const url = cfwaSafeUrl(m.attach)
  const text = m.message_type === 'Template' ? m.template : m.message
  const caption = text && text !== m.attach ? `<div style="white-space:pre-wrap">${cfwaEscape(text)}</div>` : ''

  if (m.message_type === 'Template') {
    return [
      m.header ? `<div class="font-medium">${cfwaEscape(m.header)}</div>` : '',
      `<div style="white-space:pre-wrap">${cfwaEscape(m.template || m.template_name || m.message)}</div>`,
      m.footer ? `<div class="text-xs text-ink-gray-5">${cfwaEscape(m.footer)}</div>` : '',
    ].join('')
  }
  if (m.content_type === 'image' && url) {
    return `<a href="${cfwaEscape(url)}" target="_blank" rel="noopener"><img src="${cfwaEscape(url)}" style="max-width:240px;max-height:240px;border-radius:6px"></a>${caption}`
  }
  if (['document', 'video', 'audio'].includes(m.content_type) && url) {
    const file = url.split('/').pop()
    return `<a href="${cfwaEscape(url)}" target="_blank" rel="noopener" class="underline">📎 ${cfwaEscape(file)}</a>${caption}`
  }
  if (!text && m.content_type && m.content_type !== 'text') {
    return `<div class="text-ink-gray-5">[${cfwaEscape(m.content_type)}]</div>`
  }
  return `<div style="white-space:pre-wrap;word-break:break-word">${cfwaEscape(text)}</div>`
}

// frappe_whatsapp stores "Success" or "Failed" on send, then Meta's sent/delivered/read/failed.
// Only colour classes the CRM build already ships are used, so they follow its light/dark theme.
const CFWA_BADGE = 'inline-block rounded-full px-1.5 py-0.5 text-xs font-medium leading-4 whitespace-nowrap'
const CFWA_STATUS = {
  success: ['Sent', 'bg-surface-gray-2 text-ink-gray-6'],
  sent: ['Sent', 'bg-surface-gray-2 text-ink-gray-6'],
  delivered: ['Delivered', 'bg-surface-gray-3 text-ink-gray-8'],
  read: ['Read', 'bg-surface-green-2 text-ink-green-6'],
  failed: ['Failed', 'bg-surface-red-2 text-ink-red-5'],
}

function cfwaIsFailed(m) {
  return m.type === 'Outgoing' && String(m.status || '').toLowerCase() === 'failed'
}

function cfwaStatus(m) {
  if (m.type !== 'Outgoing' || !m.status) return ''
  const [label, colour] = CFWA_STATUS[String(m.status).toLowerCase()] || [m.status, 'bg-surface-gray-2 text-ink-gray-6']
  const link = cfwaIsFailed(m) && String(m.error_link || '').startsWith('/app/') ? m.error_link : ''
  if (link) {
    const title = m.error ? `${m.error} (click to open)` : 'Open the error'
    return `<a href="${cfwaEscape(link)}" target="_blank" rel="noopener" title="${cfwaEscape(title)}"
              class="${CFWA_BADGE} ${colour} hover:underline">${cfwaEscape(label)} ↗</a>`
  }
  return `<span class="${CFWA_BADGE} ${colour}">${cfwaEscape(label)}</span>`
}

function cfwaBubble(m) {
  const outgoing = m.type === 'Outgoing'
  const failed = cfwaIsFailed(m)
  const reply = m.reply_message
    ? `<div class="mb-1 rounded border-l-2 border-outline-gray-3 bg-surface-gray-1 px-2 py-1 text-xs text-ink-gray-6">
         <div class="font-medium">${cfwaEscape(m.reply_to_from || '')}</div>
         <div style="white-space:pre-wrap">${cfwaEscape(String(m.reply_message).slice(0, 200))}</div>
       </div>`
    : ''
  const status = cfwaStatus(m)
  const meta = cfwaEscape(cfwaTime(m.creation)) + (status ? ` ${status}` : '')
  const surface = failed
    ? 'bg-surface-gray-3 border border-outline-red-2'
    : outgoing
      ? 'bg-surface-gray-3'
      : 'bg-surface-gray-1 border border-outline-gray-2'
  return `
    <div style="display:flex;justify-content:${outgoing ? 'flex-end' : 'flex-start'}">
      <div class="${surface} rounded-lg px-3 py-2 text-ink-gray-8"
           style="max-width:75%">
        ${outgoing ? '' : `<div class="mb-0.5 text-xs font-medium text-ink-gray-6">${cfwaEscape(m.from_name || m.from)}</div>`}
        ${reply}
        ${cfwaContent(m)}
        <div class="mt-1 text-xs text-ink-gray-5" style="display:flex;justify-content:flex-end;align-items:center;gap:6px;flex-wrap:wrap">${meta}${m.reaction ? ` &nbsp;${cfwaEscape(m.reaction)}` : ''}</div>
        ${failed ? `<div class="mt-1 text-xs text-ink-red-5" style="text-align:right;white-space:pre-wrap">${cfwaEscape(m.error || 'Not delivered. Open the Failed badge for details.')}</div>` : ''}
      </div>
    </div>`
}

function cfwaBody(state) {
  let thread
  if (state.error) {
    thread = `<div class="text-ink-red-4">${cfwaEscape(state.error)}</div>`
  } else if (!state.loaded) {
    thread = '<div class="text-ink-gray-5">Loading…</div>'
  } else if (!state.messages.length) {
    thread = '<div class="text-ink-gray-5">No WhatsApp messages yet.</div>'
  } else {
    thread = state.messages.map(cfwaBubble).join('')
  }

  const lastIncoming = state.last_incoming ? new Date(String(state.last_incoming).replace(' ', 'T')) : null
  const windowClosed = !lastIncoming || Date.now() - lastIncoming.getTime() > 24 * 60 * 60 * 1000
  const hint = state.loaded && windowClosed
    ? '<div class="mt-2 text-xs text-ink-amber-6">No customer message in the last 24 hours: WhatsApp accepts only a template until the customer replies.</div>'
    : ''
  const options = state.templates
    .map((t) => `<option value="${cfwaEscape(t.name)}">${cfwaEscape(t.template_name || t.name)}${t.language_code ? ` (${cfwaEscape(t.language_code)})` : ''}</option>`)
    .join('')

  return `
    <div class="text-p-base">
      <div class="mb-2 text-xs text-ink-gray-5">To: ${cfwaEscape(state.to || 'no mobile number on this record')}</div>
      <div id="cfwa-thread" class="rounded border border-outline-gray-2 p-2"
           style="height:45vh;overflow-y:auto;display:flex;flex-direction:column;gap:8px">${thread}</div>
      ${hint}
      <textarea id="cfwa-input" rows="5" placeholder="Type a message"
        class="form-textarea mt-3 w-full rounded border border-outline-gray-2 bg-surface-white p-2 text-ink-gray-8"
        style="width:100%;height:auto;min-height:120px;resize:vertical"></textarea>
      <select id="cfwa-template"
        class="form-select mt-2 w-full rounded border border-outline-gray-2 bg-surface-white text-ink-gray-8"
        style="width:100%">
        <option value="">Choose a template to send…</option>${options}
      </select>
    </div>`
}

async function cfwaOpen(form, doctype) {
  const name = form.doc.name
  const state = { loaded: false, messages: [], templates: [], to: '', references: [[doctype, name]], error: '', busy: false }

  const dialog = createDialog({
    title: `WhatsApp · ${name}`,
    size: '3xl',
    html: cfwaBody(state),
    actions: [
      { label: 'Send template', variant: 'subtle', onClick: () => sendTemplate() },
      { label: 'Send', variant: 'solid', onClick: () => sendText() },
    ],
  })

  function render() {
    const input = cfwaEl('cfwa-input')
    const select = cfwaEl('cfwa-template')
    const text = input ? input.value : ''
    const template = select ? select.value : ''
    dialog.html = cfwaBody(state)
    setTimeout(() => {
      const newInput = cfwaEl('cfwa-input')
      const newSelect = cfwaEl('cfwa-template')
      const thread = cfwaEl('cfwa-thread')
      if (newInput) newInput.value = text
      if (newSelect) newSelect.value = template
      if (thread) thread.scrollTop = thread.scrollHeight
    }, 0)
  }

  async function refresh() {
    try {
      const data = await call(`${CFWA_API}.get_conversation`, { reference_doctype: doctype, reference_name: name })
      Object.assign(state, data, { loaded: true, error: '' })
    } catch (err) {
      state.error = cfwaError(err)
    }
    render()
  }

  async function sendText() {
    const input = cfwaEl('cfwa-input')
    const message = (input?.value || '').trim()
    if (!message) return toast.error('Type a message first')
    if (state.busy) return
    state.busy = true
    try {
      await call(`${CFWA_API}.send_message`, { reference_doctype: doctype, reference_name: name, message })
      if (input) input.value = ''
      await refresh()
    } catch (err) {
      toast.error(cfwaError(err))
    } finally {
      state.busy = false
    }
  }

  async function sendTemplate() {
    const template = cfwaEl('cfwa-template')?.value
    if (!template) return toast.error('Choose a template first')
    if (state.busy) return
    state.busy = true
    try {
      await call(`${CFWA_API}.send_template`, { reference_doctype: doctype, reference_name: name, template })
      toast.success('Template sent')
      await refresh()
    } catch (err) {
      toast.error(cfwaError(err))
    } finally {
      state.busy = false
    }
  }

  function onMessage(data) {
    if (state.loaded && !dialog.show) {
      socket.off(CFWA_EVENT, onMessage)
      return
    }
    const ours = state.references.some(([dt, dn]) => dt === data?.reference_doctype && dn === data?.reference_name)
    if (ours) refresh()
  }
  socket?.on(CFWA_EVENT, onMessage)

  call(`${CFWA_API}.get_templates`)
    .then((templates) => {
      state.templates = templates || []
      render()
    })
    .catch(() => {})
  await refresh()
}

async function cfwaSetup(form, doctype) {
  if (!form.doc?.name) return
  window.__cfwaEnabled = window.__cfwaEnabled || call(`${CFWA_API}.is_enabled`).catch(() => false)
  if (!(await window.__cfwaEnabled)) return

  const actions = (form.actions || []).filter((a) => a.label !== CFWA_ACTION)
  actions.push({ label: CFWA_ACTION, onClick: () => cfwaOpen(form, doctype) })
  form.actions = actions
}

class __CLASS__ {
  async onRender() {
    await cfwaSetup(this, '__DOCTYPE__')
  }
}
