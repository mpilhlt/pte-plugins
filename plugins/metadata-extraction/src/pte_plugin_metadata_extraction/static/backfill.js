/**
 * @file Options dialog of the collection metadata backfill.
 *
 * Reads the collection and session from the page URL, posts the backfill request and renders the
 * report returned by `POST /api/plugins/metadata-extraction/backfill`. Texts come from the plugin's
 * catalogs through `window.pteI18n` of the sandbox client script.
 */

/**
 * @typedef {object} FileResult
 * @property {string} stable_id
 * @property {Object<string, any>} filled - Added data points and their values
 * @property {string|null} language_source - Where an added language comes from
 * @property {boolean} locked
 * @property {string|null} error
 */

/**
 * @typedef {object} DocumentResult
 * @property {string} doc_id
 * @property {string|null} pdf_stable_id
 * @property {string|null} doi
 * @property {string[]} sources
 * @property {FileResult[]} files
 * @property {Object<string, any>} pdf_filled - Added doc_metadata keys and their values
 * @property {string[]} errors
 */

/**
 * @typedef {object} BackfillSummary
 * @property {number} documents
 * @property {number} documents_updated
 * @property {number} tei_files_updated
 * @property {number} tei_files_locked
 * @property {number} pdfs_updated
 * @property {number} errors
 */

/**
 * @typedef {object} BackfillReport
 * @property {string} collection
 * @property {boolean} dry_run
 * @property {boolean} grobid_available
 * @property {BackfillSummary} summary
 * @property {Object<string, number>} sources
 * @property {DocumentResult[]} documents
 */

/**
 * Translate a message (call after `pteI18n.ready`).
 * @param {string} key - Full key, `plugin.metadata-extraction:<key>` for the plugin's catalog
 * @param {Record<string, string|number>} [values]
 * @returns {string}
 */
function t(key, values) {
  // @ts-ignore - injected by the sandbox client script
  return window.pteI18n.t(key, values);
}

const params = new URLSearchParams(window.location.search);
const collection = params.get('collection') || '';

const startBtn = /** @type {HTMLButtonElement} */ (document.getElementById('startBtn'));
const closeBtn = /** @type {HTMLButtonElement} */ (document.getElementById('closeBtn'));
const dryRunInput = /** @type {HTMLInputElement} */ (document.getElementById('dryRun'));
const useGrobidInput = /** @type {HTMLInputElement} */ (document.getElementById('useGrobid'));
const downloadInput = /** @type {HTMLInputElement} */ (document.getElementById('downloadReport'));
const limitInput = /** @type {HTMLInputElement} */ (document.getElementById('limit'));
const statusEl = /** @type {HTMLDivElement} */ (document.getElementById('status'));
const resultsEl = /** @type {HTMLDivElement} */ (document.getElementById('results'));

/**
 * Show a status message.
 * @param {string} message
 * @param {'info'|'success'|'warning'|'error'} type
 */
function setStatus(message, type) {
  statusEl.hidden = false;
  statusEl.className = `status ${type}`;
  statusEl.textContent = message;
}

/**
 * Create an element with text content.
 * @param {string} tag
 * @param {string} text
 * @returns {HTMLElement}
 */
function el(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

/**
 * Label of an added data point; the language is shown with its value and source.
 * @param {FileResult} file
 * @param {string} name
 * @returns {string}
 */
function fieldLabel(file, name) {
  if (name !== 'language') {
    return name;
  }
  return `language=${file.filled.language}${file.language_source ? ` (${file.language_source})` : ''}`;
}

/**
 * Save the report as a JSON file on the user's computer.
 * @param {BackfillReport} report
 */
function downloadReport(report) {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const mode = report.dry_run ? 'dry-run' : 'applied';
  const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `metadata-backfill-${report.collection}-${mode}-${timestamp}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * Render the per-document results as a table.
 * @param {BackfillReport} report
 */
function renderReport(report) {
  resultsEl.replaceChildren();
  const { summary } = report;
  const sources = Object.entries(report.sources)
    .filter(([, count]) => count > 0)
    .map(([source, count]) => `${source}: ${count}`)
    .join(', ');
  const counts = { updated: summary.documents_updated, count: summary.documents, tei: summary.tei_files_updated, pdfs: summary.pdfs_updated };
  const lines = [
    report.dry_run ? t('plugin.metadata-extraction:backfill.summary.would_update', counts) : t('plugin.metadata-extraction:backfill.summary.updated', counts),
    sources ? t('plugin.metadata-extraction:backfill.summary.sources', { sources }) : t('plugin.metadata-extraction:backfill.summary.no_sources'),
  ];
  if (!report.grobid_available) {
    lines.push(t('plugin.metadata-extraction:backfill.summary.no_grobid'));
  }
  if (summary.tei_files_locked) {
    lines.push(t('plugin.metadata-extraction:backfill.summary.locked', { count: summary.tei_files_locked }));
  }
  if (summary.errors) {
    lines.push(t('plugin.metadata-extraction:backfill.summary.errors', { count: summary.errors }));
  }
  setStatus(lines.join(' '), summary.errors ? 'warning' : 'success');

  if (report.documents.length === 0) {
    return;
  }
  const table = document.createElement('table');
  const head = document.createElement('tr');
  const columns = [
    t('plugin.metadata-extraction:backfill.columns.document'),
    t('plugin.metadata-extraction:backfill.columns.sources'),
    t('plugin.metadata-extraction:backfill.columns.tei'),
    t('plugin.metadata-extraction:backfill.columns.pdf'),
    t('plugin.metadata-extraction:backfill.columns.problems'),
  ];
  for (const label of columns) {
    head.appendChild(el('th', label));
  }
  table.appendChild(head);
  for (const doc of report.documents) {
    const row = document.createElement('tr');
    row.appendChild(el('td', doc.doi || doc.doc_id));
    row.appendChild(el('td', doc.sources.join(', ')));
    const filled = doc.files
      .filter(f => Object.keys(f.filled).length > 0 && !f.locked)
      .map(f => `${f.stable_id}: ${Object.keys(f.filled).map(name => fieldLabel(f, name)).join(', ')}`);
    row.appendChild(el('td', filled.join('; ')));
    row.appendChild(el('td', Object.keys(doc.pdf_filled).join(', ')));
    const problems = [
      ...doc.errors,
      ...doc.files.filter(f => f.locked).map(f => t('plugin.metadata-extraction:backfill.locked_file', { file: f.stable_id })),
      ...doc.files.filter(f => f.error).map(f => `${f.stable_id}: ${f.error}`),
    ];
    const problemsCell = el('td', problems.join('; '));
    problemsCell.className = 'errors';
    row.appendChild(problemsCell);
    table.appendChild(row);
  }
  resultsEl.appendChild(table);
}

/**
 * The message of an error `detail`: a message with a code in the page's language, else its text.
 * @param {any} detail
 * @returns {string}
 */
function errorMessage(detail) {
  if (detail && typeof detail === 'object') {
    // @ts-ignore - injected by the sandbox client script
    return detail.code ? window.pteI18n.translateServerMessage(detail) : (detail.message || '');
  }
  return typeof detail === 'string' ? detail : '';
}

/**
 * Show the introduction with the collection id in bold; the translated text is split at the
 * placeholder.
 */
function renderIntro() {
  const intro = /** @type {HTMLParagraphElement} */ (document.getElementById('intro'));
  const marker = '\u0000';
  const [before, after = ''] = t('plugin.metadata-extraction:backfill.intro', { collection: marker }).split(marker);
  intro.replaceChildren(before, el('strong', collection), after);
}

/**
 * Run the backfill with the selected options.
 */
async function startBackfill() {
  const query = new URLSearchParams({
    collection,
    dry_run: String(dryRunInput.checked),
    use_grobid: String(useGrobidInput.checked),
  });
  if (limitInput.value) {
    query.set('limit', limitInput.value);
  }
  startBtn.disabled = true;
  resultsEl.replaceChildren();
  setStatus(dryRunInput.checked ? t('plugin.metadata-extraction:backfill.status.checking') : t('plugin.metadata-extraction:backfill.status.running'), 'info');
  try {
    const response = await fetch(`/api/plugins/metadata-extraction/backfill?${query}`, {
      method: 'POST',
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(errorMessage(body.detail) || t('plugin.metadata-extraction:backfill.request_failed', { status: response.status }));
    }
    const report = /** @type {BackfillReport} */ (await response.json());
    renderReport(report);
    if (downloadInput.checked) {
      downloadReport(report);
    }
  } catch (error) {
    setStatus(t('plugin.metadata-extraction:backfill.failed', { error: error instanceof Error ? error.message : String(error) }), 'error');
  } finally {
    startBtn.disabled = false;
  }
}

// @ts-ignore - injected by the sandbox client script
await window.pteI18n.ready;
renderIntro();
startBtn.addEventListener('click', startBackfill);
closeBtn.addEventListener('click', () => {
  // @ts-ignore - injected by the sandbox client script
  window.sandbox.closeDialog();
});
