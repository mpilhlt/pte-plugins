/**
 * Upload form of the GROBID training data import (#68).
 *
 * Requests to /api/plugins/ are authenticated by the plugin session cookie, which the server
 * sets when the application opens this page. Texts in the locale of the page: window.pteI18n of the
 * sandbox client.
 */

/**
 * @typedef {object} ImportReport
 * @property {number} documents - Documents with at least one imported annotation
 * @property {number} files_imported - PDFs and annotations stored
 * @property {{name: string, reason: string}[]} skipped - Skipped documents with reasons
 * @property {string[]} warnings - Warnings
 * @property {{name: string, reason: ServerMessage}[]} [skipped_details] - `skipped` with translatable reasons
 * @property {ServerMessage[]} [warning_details] - `warnings` as translatable messages
 */

/**
 * A message from the server with its code, for the translation in the browser
 * @typedef {{code: string, params?: Record<string, unknown>, message: string}} ServerMessage
 */

await pteI18n.ready
const { t, translateServerMessage } = pteI18n

/**
 * Shows the upload instructions in the page's locale, with the file name patterns as code.
 */
function translateUploadText () {
  const element = /** @type {HTMLElement} */ (document.getElementById('upload'))
  const patterns = Array.from(element.querySelectorAll('code'))
  const text = t('plugin.grobid:import.page.upload', { annotations: '\u0000', features: '\u0000' })
  if (patterns.length !== 2 || text.split('\u0000').length !== 3) return
  const [before, between, after] = text.split('\u0000')
  element.replaceChildren(before ?? '', /** @type {HTMLElement} */ (patterns[0]), between ?? '', /** @type {HTMLElement} */ (patterns[1]), after ?? '')
}
translateUploadText()

const form = /** @type {HTMLFormElement} */ (document.getElementById('importForm'))
const statusEl = /** @type {HTMLDivElement} */ (document.getElementById('status'))
const submitBtn = /** @type {HTMLButtonElement} */ (document.getElementById('submitBtn'))
const collectionSelect = /** @type {HTMLSelectElement} */ (document.getElementById('collection'))

if (collectionSelect.options.length === 0) {
  /** @type {HTMLDivElement} */ (document.getElementById('noCollections')).hidden = false
  submitBtn.disabled = true
}

/**
 * Show a status message.
 * @param {string} type - "info", "success" or "error"
 * @param {string} message - Text of the message
 * @param {string[]} [items] - Lines listed below the message
 */
function setStatus (type, message, items = []) {
  statusEl.className = 'status ' + type
  statusEl.textContent = message
  if (items.length) {
    const list = document.createElement('ul')
    for (const item of items) {
      const li = document.createElement('li')
      li.textContent = item
      list.append(li)
    }
    statusEl.append(list)
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault()
  const formData = new FormData(form)
  submitBtn.disabled = true
  setStatus('info', t('plugin.grobid:import.page.importing'))
  try {
    const response = await fetch('/api/plugins/grobid/import-training', { method: 'POST', body: formData })
    const result = await response.json()
    if (!response.ok) {
      setStatus('error', translateServerMessage(result.detail) || t('plugin.grobid:import.page.failed_status', { status: response.status }))
      return
    }
    const report = /** @type {ImportReport} */ (result)
    const skipped = report.skipped_details ?? report.skipped
    const warnings = report.warning_details ?? report.warnings
    const lines = [
      ...skipped.map(s => t('plugin.grobid:import.page.skipped_document', { name: s.name, reason: translateServerMessage(s.reason) })),
      ...warnings.map(w => translateServerMessage(w))
    ]
    setStatus(report.documents ? 'success' : 'error',
      t('plugin.grobid:import.page.result', { count: report.documents, files: report.files_imported, skipped: report.skipped.length }), lines)
  } catch (error) {
    setStatus('error', t('plugin.grobid:import.page.failed', { error: String(error) }))
  } finally {
    submitBtn.disabled = false
  }
})
