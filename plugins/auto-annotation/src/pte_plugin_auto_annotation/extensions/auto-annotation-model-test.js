/**
 * Auto-annotation frontend extension: "Test model with current document".
 *
 * Adds two items to the AI tools menu (inference section, labelled "Model") for reviewers and admins:
 *
 * - "Test model with current document" runs the model probe on the open version: the version is the
 *   reference, and a model corrects an earlier extraction of the same document, once per batch
 *   size, output mode and repetition chosen in a form. A warning asks for confirmation if the open
 *   version is not a gold version. The test runs as a job on the server; a minimized progress
 *   widget follows it (also after a reload of the page), and can cancel it. Errors open an error
 *   alert. When the test is done, its results open in the plugin result dialog.
 * - "Model test results" opens the list of all stored tests.
 *
 * Routes: probe_routes.py; result pages: probe_views.py.
 *
 * @import { PluginContext } from '../../../../app/src/modules/plugin-context.js'
 */

/**
 * Translates a message; set to the i18n module's `t()` when the extension starts (see
 * `setTranslator()`). Until then (e.g. in tests without i18n), the key itself.
 * @type {(key: string, params?: Record<string, unknown>) => string}
 */
let translate = key => key;

/**
 * Sets the function that translates the messages, the i18n module's `t()`; also used by the
 * functions of this module, which cannot reach the extension's dependencies.
 * @param {(key: string, params?: Record<string, unknown>) => string} fn
 */
export function setTranslator(fn) {
  translate = fn;
}

/**
 * A message in the active locale.
 * @param {string} key - `plugin.auto-annotation:<key>`
 * @param {Record<string, unknown>} [params]
 * @returns {string}
 */
function t(key, params) {
  return translate(key, params);
}

/** Roles that may run model tests. */
const PROBE_ROLES = ['reviewer', 'admin'];

/** Batch sizes offered in the form (all checked by default). */
const BATCH_SIZES = ['units:1', 'units:4', 'units:8', 'units:16', 'units:32'];

/** Batch sizes offered for documents reviewed by page (zone documents such as segmentation documents). */
const PAGE_BATCH_SIZES = ['pages:1', 'pages:2', 'pages:4', 'pages:8', 'pages:all'];

/** Output modes offered in the form. */
const OUTPUT_MODES = [
  { value: 'all', checked: true },
  { value: 'changed', checked: false },
];

/**
 * The label of an output mode.
 * @param {string} mode
 * @returns {string}
 */
function modeLabel(mode) {
  return mode === 'all' ? t('plugin.auto-annotation:model_test.form.mode_all') : t('plugin.auto-annotation:model_test.form.mode_changed');
}

/** Default retries of a request after a provider overload (as RetryPolicy in correction.py). */
const DEFAULT_RETRIES = 4;

/** Milliseconds between status requests while a test runs. */
const POLL_MS = 3000;

/** Status requests that may fail in a row before the widget gives up. */
const MAX_POLL_FAILURES = 5;

const FINAL_STATES = new Set(['done', 'failed', 'cancelled', 'interrupted']);

const BATCH_SPEC = /^((units|pages|chars):[1-9]\d*|(units|pages):all)$/;

/**
 * @typedef {{providerId: string, modelId: string, label: string}} ModelChoice
 * @typedef {{id: string, label: string}} VersionChoice
 * @typedef {object} ProbeFormValues
 * @property {string} providerId
 * @property {string} modelId
 * @property {string} modelLabel
 * @property {string[]} batches - Batch specs (units:N or chars:N)
 * @property {string[]} modes - Output modes
 * @property {number} repeats
 * @property {number} concurrency
 * @property {number} retries
 * @property {number} temperature
 * @property {number|null} maxUnits - Only the first N units, or null for all
 * @property {string|null} inputStableId - Version to correct, or null for automatic
 * @property {boolean} forceBusy
 * @typedef {object} ProbeStatus
 * @property {string} run_id
 * @property {string} state - running, done, failed, cancelled or interrupted
 * @property {number} planned_runs
 * @property {number} finished_runs
 * @property {number} current_run
 * @property {string|null} current
 * @property {string|null} error
 * @property {{code: string, params?: Record<string, unknown>, message: string}|null} [error_detail] - `error` with a message code
 * @property {string} model_label
 * @property {string|null} doc_label
 * @typedef {{run_id: string, planned_runs: number, units: number, reference_is_gold: boolean, input_stable_id: string}} ProbeStartResult
 * @typedef {{id: string, label?: string, variant?: string, is_gold_standard?: boolean}} ArtifactItem
 * @typedef {{doc_id?: string, source?: {label?: string}, doc_metadata?: {title?: string}, artifacts?: ArtifactItem[]}} DocumentEntry
 */

/**
 * Escape text for HTML.
 * @param {string} text
 * @returns {string}
 */
function escapeHtml(text) {
  return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/**
 * The document and the version entry of a stable id in the file data.
 * @param {DocumentEntry[]} fileData
 * @param {string} stableId
 * @returns {{doc: DocumentEntry, artifact: ArtifactItem}|null}
 */
export function findVersion(fileData, stableId) {
  for (const doc of fileData ?? []) {
    const artifact = doc.artifacts?.find(a => a.id === stableId);
    if (artifact) return { doc, artifact };
  }
  return null;
}

/**
 * The versions that can be corrected instead of the automatically chosen extraction: the other
 * versions of the same variant of the document.
 * @param {DocumentEntry[]} fileData
 * @param {string} stableId - The reference version
 * @returns {VersionChoice[]}
 */
export function inputChoices(fileData, stableId) {
  const found = findVersion(fileData, stableId);
  if (!found) return [];
  return (found.doc.artifacts ?? [])
    .filter(a => a.id !== stableId && a.variant === found.artifact.variant)
    .map(a => ({ id: a.id, label: a.is_gold_standard ? t('plugin.auto-annotation:gold_version', { label: a.label || a.id }) : a.label || a.id }));
}

/**
 * The batch specs of the form: the checked sizes and the comma-separated extra specs.
 * @param {string[]} checked
 * @param {string} extra
 * @returns {string[]}
 * @throws {Error} An extra spec is not of the form units:N, pages:N, pages:all or chars:N
 */
export function parseBatchSpecs(checked, extra) {
  const specs = [...checked];
  for (const item of (extra ?? '').split(',').map(s => s.trim()).filter(Boolean)) {
    if (!BATCH_SPEC.test(item)) throw new Error(t('plugin.auto-annotation:model_test.form.invalid_batch', { batch: item }));
    specs.push(item);
  }
  return [...new Set(specs)];
}

/**
 * The body of POST /probe/start.
 * @param {ProbeFormValues} values
 * @param {string} referenceStableId
 * @param {string} docLabel - The document's label
 * @returns {Record<string, unknown>}
 */
export function startRequest(values, referenceStableId, docLabel) {
  return {
    reference_stable_id: referenceStableId,
    input_stable_id: values.inputStableId,
    provider_id: values.providerId,
    model_id: values.modelId,
    model_label: values.modelLabel,
    doc_label: docLabel || null,
    batches: values.batches,
    modes: values.modes,
    repeats: values.repeats,
    concurrency: values.concurrency,
    retries: values.retries,
    temperature: values.temperature,
    max_units: values.maxUnits,
    force_busy: values.forceBusy,
  };
}

/**
 * The label of the progress widget.
 * @param {ProbeStatus} status
 * @returns {string}
 */
export function progressLabel(status) {
  const params = { model: status.model_label, document: status.doc_label, run: status.current_run, runs: status.planned_runs, current: status.current };
  if (!status.current) return status.doc_label ? t('plugin.auto-annotation:model_test.progress.testing_document', params) : t('plugin.auto-annotation:model_test.progress.testing', params);
  return status.doc_label ? t('plugin.auto-annotation:model_test.progress.run_document', params) : t('plugin.auto-annotation:model_test.progress.run', params);
}

/**
 * Progress in percent: the finished runs.
 * @param {ProbeStatus} status
 * @returns {number}
 */
export function progressValue(status) {
  return status.planned_runs ? Math.round((status.finished_runs / status.planned_runs) * 100) : 0;
}

/**
 * The label of a document as the file selection shows it.
 * @param {DocumentEntry} doc
 * @returns {string}
 */
export function documentLabel(doc) {
  return doc.source?.label || doc.doc_metadata?.title || doc.doc_id || '';
}

export default class AutoAnnotationModelTestExtension extends FrontendExtensionPlugin {
  /**
   * @param {PluginContext} context
   */
  constructor(context) {
    super(context, { name: 'auto-annotation-model-test', deps: ['tools', 'inference-settings', 'xmleditor', 'i18n'], lazyDeps: ['acl-utils', 'backend-plugins', 'client', 'dialog', 'progress', 'sl-utils', 'tei-utils'] });
    /** @type {HTMLElement|undefined} */
    this._testItem = undefined;
    /** @type {HTMLElement|undefined} */
    this._resultsItem = undefined;
    /** @type {Map<string, Promise<void>>} Runs followed by a progress widget in this tab */
    this._tracked = new Map();
    /** @type {number} */
    this._pollMs = POLL_MS;
    /** @type {(ms: number) => Promise<void>} */
    this._sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  }

  /**
   * Calls a route of this plugin through the client, which shows the error messages of the
   * routes in the active locale: they answer with a detail that has a message code
   * (`user_error()`), which `callPluginApi()` of the base class turns into "[object Object]".
   * No retries after timeouts, since the requests are not idempotent.
   * @param {string} endpoint - Plugin endpoint path, e.g. `/api/plugins/auto-annotation/correct/start`
   * @param {string} [method='GET'] - HTTP method
   * @param {Object|null} [params=null] - Query params for GET, or JSON body for POST/PUT
   * @returns {Promise<any>} Parsed JSON response
   */
  async callPluginApi(endpoint, method = 'GET', params = null) {
    return this.getDependency('client').callApi(endpoint, method, params, 0);
  }

  /**
   * Add the menu items.
   * @returns {Promise<void>}
   */
  async start() {
    setTranslator(this.getDependency('i18n').t);
    const test = document.createElement('sl-menu-item');
    test.textContent = t('plugin.auto-annotation:model_test.menu.test');
    test.addEventListener('click', () => { this.testModel(); });
    const results = document.createElement('sl-menu-item');
    results.textContent = t('plugin.auto-annotation:model_test.menu.results');
    results.addEventListener('click', () => { this.showResults(null); });
    this._testItem = test;
    this._resultsItem = results;
    this.getDependency('tools').addMenuItems([test, results], 'inference');
    this.getDependency('inference-settings').onProvidersChange?.(() => this._updateMenuState());
    this.getDependency('xmleditor').on?.('editorReady', () => this._updateMenuState());
    this._updateMenuState();
  }

  /**
   * Startup phase `authenticated`: resumes tracking the running model tests, which needs a login.
   * @returns {Promise<void>}
   */
  async authenticated() {
    this._updateMenuState();
    await this._resumeJobs();
  }

  /**
   * @param {string} [_doc]
   * @returns {Promise<void>}
   */
  async onXmlChange(_doc) {
    this._updateMenuState();
  }

  /**
   * @returns {Promise<void>}
   */
  async onUserChange() {
    this._updateMenuState();
    await this._resumeJobs();
  }

  /**
   * Whether the current user may run model tests.
   * @returns {boolean}
   */
  _mayTest() {
    const user = this.state?.user;
    return Boolean(user) && this.getDependency('acl-utils').userHasRole(user, PROBE_ROLES);
  }

  /**
   * Why the open document cannot be tested now, or '' if it can.
   * @returns {string}
   */
  _disabledReason() {
    const tree = this.getDependency('xmleditor').getXmlTree();
    if (!this.state?.xml || !tree) return t('plugin.auto-annotation:disabled.no_document');
    const guides = this.getDependency('tei-utils').getEditorialDeclGuides(tree);
    if (!guides.some(g => g.refs.some(r => r.subtype === 'machine'))) {
      return t('plugin.auto-annotation:disabled.no_rules');
    }
    if (!this.getDependency('inference-settings').getModels().length) return t('plugin.auto-annotation:disabled.no_models');
    return '';
  }

  /**
   * Show the items to reviewers and admins only; disable the test with a tooltip when the open
   * document cannot be tested.
   * @returns {void}
   */
  _updateMenuState() {
    if (!this._testItem || !this._resultsItem) return;
    const visible = this._mayTest();
    this._testItem.style.display = visible ? '' : 'none';
    this._resultsItem.style.display = visible ? '' : 'none';
    if (!visible) return;
    const reason = this._disabledReason();
    this._testItem.disabled = reason !== '';
    this._testItem.title = reason;
  }

  /**
   * Follow the user's running tests again, e.g. after a reload of the page.
   * @returns {Promise<void>}
   */
  async _resumeJobs() {
    if (!this._mayTest()) return;
    try {
      const jobs = /** @type {ProbeStatus[]} */ (await this.callPluginApi('/api/plugins/auto-annotation/probe/jobs', 'GET'));
      for (const job of jobs) this.track(job);
    } catch (err) {
      console.warn(`auto-annotation: cannot list the running model tests: ${err.message}`);
    }
  }

  /**
   * Run the model test on the open version, see the file comment.
   * @returns {Promise<void>}
   */
  async testModel() {
    const dialog = this.getDependency('dialog');
    const referenceId = this.state?.xml;
    if (!referenceId || !this._mayTest()) return;
    const found = findVersion(this.state?.fileData ?? [], referenceId);
    const docLabel = found ? documentLabel(found.doc) : '';
    if (!found?.artifact.is_gold_standard) {
      const go = await dialog.confirm(
        escapeHtml(t('plugin.auto-annotation:model_test.not_gold')),
        t('plugin.auto-annotation:model_test.title'),
        'warning'
      );
      if (!go) return;
    }
    const values = await this.openForm(inputChoices(this.state?.fileData ?? [], referenceId), await this._isPaged(referenceId));
    if (!values) return;
    /** @type {ProbeStartResult} */
    let started;
    try {
      started = /** @type {ProbeStartResult} */ (await this.callPluginApi('/api/plugins/auto-annotation/probe/start', 'POST', startRequest(values, referenceId, docLabel)));
    } catch (err) {
      dialog.error(escapeHtml(t('plugin.auto-annotation:model_test.start_failed', { error: err.message })));
      return;
    }
    this.getDependency('sl-utils').notify(
      t('plugin.auto-annotation:model_test.started', { model: values.modelLabel, runs: started.planned_runs, units: started.units }),
      'primary', 'info-circle'
    );
    this.track({
      run_id: started.run_id, state: 'running', planned_runs: started.planned_runs, finished_runs: 0, current_run: 0,
      current: null, error: null, model_label: values.modelLabel, doc_label: docLabel || null,
    });
  }

  /**
   * Follow a running test with a minimized progress widget until it ends, then show its results
   * or its error.
   * @param {ProbeStatus} job
   * @returns {Promise<void>}
   */
  track(job) {
    const existing = this._tracked.get(job.run_id);
    if (existing) return existing;
    const promise = this._follow(job).finally(() => this._tracked.delete(job.run_id));
    this._tracked.set(job.run_id, promise);
    return promise;
  }

  /**
   * @param {ProbeStatus} job
   * @returns {Promise<void>}
   */
  async _follow(job) {
    const progress = this.getDependency('progress');
    const dialog = this.getDependency('dialog');
    const progressId = `auto-annotation-probe-${job.run_id}`;
    progress.show(progressId, {
      label: progressLabel(job), value: progressValue(job), cancellable: true, minimized: true,
      onCancel: () => {
        this.callPluginApi('/api/plugins/auto-annotation/probe/cancel', 'POST', { run_id: job.run_id })
          .catch(err => dialog.error(escapeHtml(t('plugin.auto-annotation:model_test.cancel_failed', { error: err.message }))));
      },
    });
    let status = job;
    let failures = 0;
    try {
      while (!FINAL_STATES.has(status.state)) {
        await this._sleep(this._pollMs);
        try {
          status = /** @type {ProbeStatus} */ (await this.callPluginApi('/api/plugins/auto-annotation/probe/status', 'GET', { run: job.run_id }));
          failures = 0;
        } catch (err) {
          if (++failures >= MAX_POLL_FAILURES) {
            dialog.error(escapeHtml(t('plugin.auto-annotation:model_test.follow_failed', { error: err.message })));
            return;
          }
          continue;
        }
        progress.setValue(progressId, progressValue(status));
        progress.setLabel(progressId, progressLabel(status));
      }
    } finally {
      progress.hide(progressId);
    }
    if (status.state === 'failed' || status.state === 'interrupted') {
      const error = status.error_detail ? this.getDependency('i18n').translateServerMessage(status.error_detail) : status.error;
      const params = { model: status.model_label, error: error || t('plugin.auto-annotation:unknown_error'), n: status.finished_runs };
      const kept = status.finished_runs > 0;
      const message = status.state === 'failed'
        ? (kept ? t('plugin.auto-annotation:model_test.failed_kept', params) : t('plugin.auto-annotation:model_test.failed', params))
        : (kept ? t('plugin.auto-annotation:model_test.interrupted_kept', params) : t('plugin.auto-annotation:model_test.interrupted', params));
      dialog.error(escapeHtml(message));
      return;
    }
    if (status.state === 'cancelled' && status.finished_runs === 0) {
      this.getDependency('sl-utils').notify(t('plugin.auto-annotation:model_test.cancelled'), 'warning', 'exclamation-triangle');
      return;
    }
    await this.showResults(job.run_id);
  }

  /**
   * Open the page of a test, or of all tests, in the plugin result dialog.
   * @param {string|null} runId
   * @returns {Promise<void>}
   */
  async showResults(runId) {
    await this.getDependency('backend-plugins').execute('auto-annotation', 'probe_results', runId ? { run: runId } : {});
  }

  /**
   * Whether the version is a zone document, whose review units are pages of its line layout
   * (`GET /api/v1/files/{stable_id}/layout` answers other than "unsupported").
   * @param {string} stableId
   * @returns {Promise<boolean>}
   */
  async _isPaged(stableId) {
    try {
      const apiClient = this.getDependency('client').apiClient;
      if (typeof apiClient?.filesGetLayout !== 'function') return false;
      const layout = await apiClient.filesGetLayout(stableId);
      return layout.status !== 'unsupported';
    } catch {
      return false;
    }
  }

  /**
   * Ask for the parameters of the test.
   * @param {VersionChoice[]} inputs - Versions that can be corrected instead of the automatic choice
   * @param {boolean} [paged] - The document is reviewed by page: offer page windows as batch sizes
   * @returns {Promise<ProbeFormValues|null>} null if cancelled
   */
  openForm(inputs, paged = false) {
    const sizes = paged ? PAGE_BATCH_SIZES : BATCH_SIZES;
    const settings = this.getDependency('inference-settings');
    /** @type {ModelChoice[]} */
    const models = settings.getModels();
    const preferred = settings.getDefaultModel();
    const selected = Math.max(0, models.findIndex(m => preferred && m.providerId === preferred.providerId && m.modelId === preferred.modelId));

    const form = document.createElement('sl-dialog');
    form.label = t('plugin.auto-annotation:model_test.title');
    form.dataset.testId = 'auto-annotation-model-test-dialog';
    form.style.setProperty('--width', '36rem');
    form.innerHTML = `
      <style>
        .mt-form { display: flex; flex-direction: column; gap: 0.9rem; }
        .mt-row { display: flex; gap: 0.75rem; flex-wrap: wrap; }
        .mt-row > sl-input { flex: 1 1 7rem; }
        .mt-group-label { font-size: var(--sl-input-label-font-size-medium); margin-bottom: 0.3rem; }
        .mt-checks { display: flex; gap: 1rem; flex-wrap: wrap; }
        .mt-estimate, .mt-error { font-size: var(--sl-font-size-small); }
        .mt-error { color: var(--sl-color-danger-600); }
      </style>
      <div class="mt-form">
        <sl-select name="model" label="${escapeHtml(t('plugin.auto-annotation:model_test.form.model'))}" value="${selected}" hoist>
          ${models.map((m, i) => `<sl-option value="${i}">${escapeHtml(m.label)}</sl-option>`).join('')}
        </sl-select>
        <div>
          <div class="mt-group-label">${escapeHtml(paged ? t('plugin.auto-annotation:model_test.form.batch_sizes_pages') : t('plugin.auto-annotation:model_test.form.batch_sizes_units'))}</div>
          <div class="mt-checks">
            ${sizes.map(b => `<sl-checkbox name="batch" value="${b}" checked>${b.split(':')[1]}</sl-checkbox>`).join('')}
          </div>
          <sl-input name="extraBatches" size="small" placeholder="${escapeHtml(t('plugin.auto-annotation:model_test.form.more_sizes', { example: paged ? 'pages:16, chars:20000' : 'units:64, chars:4000' }))}" style="margin-top: 0.4rem"></sl-input>
        </div>
        <div>
          <div class="mt-group-label">${escapeHtml(t('plugin.auto-annotation:model_test.form.modes'))}</div>
          <div class="mt-checks">
            ${OUTPUT_MODES.map(m => `<sl-checkbox name="mode" value="${m.value}" ${m.checked ? 'checked' : ''}>${escapeHtml(modeLabel(m.value))}</sl-checkbox>`).join('')}
          </div>
        </div>
        <div class="mt-row">
          <sl-input name="repeats" type="number" label="${escapeHtml(t('plugin.auto-annotation:model_test.form.repeats'))}" value="1" min="1" max="10"></sl-input>
          <sl-input name="concurrency" type="number" label="${escapeHtml(t('plugin.auto-annotation:model_test.form.concurrency'))}" value="1" min="1" max="8"></sl-input>
          <sl-input name="retries" type="number" label="${escapeHtml(t('plugin.auto-annotation:model_test.form.retries'))}" value="${DEFAULT_RETRIES}" min="0" max="10"></sl-input>
          <sl-input name="temperature" type="number" label="${escapeHtml(t('plugin.auto-annotation:model_test.form.temperature'))}" value="0" min="0" max="2" step="0.1"></sl-input>
        </div>
        <div class="mt-row">
          <sl-input name="maxUnits" type="number" label="${escapeHtml(paged ? t('plugin.auto-annotation:model_test.form.max_pages') : t('plugin.auto-annotation:model_test.form.max_units'))}" placeholder="${escapeHtml(t('plugin.auto-annotation:model_test.form.max_all'))}" min="1" help-text="${escapeHtml(t('plugin.auto-annotation:model_test.form.max_help'))}"></sl-input>
          <sl-select name="input" label="${escapeHtml(t('plugin.auto-annotation:model_test.form.input'))}" value="auto" hoist style="flex: 2 1 12rem"
            help-text="${escapeHtml(t('plugin.auto-annotation:model_test.form.input_help'))}">
            <sl-option value="auto">${escapeHtml(t('plugin.auto-annotation:model_test.form.input_auto'))}</sl-option>
            ${inputs.map((v, i) => `<sl-option value="v${i}">${escapeHtml(v.label)}</sl-option>`).join('')}
          </sl-select>
        </div>
        <sl-checkbox name="forceBusy">${escapeHtml(t('plugin.auto-annotation:model_test.form.force_busy'))}</sl-checkbox>
        <div class="mt-estimate" data-name="estimate"></div>
        <div class="mt-error" data-name="error"></div>
      </div>
      <sl-button slot="footer" data-name="cancel">${escapeHtml(t('plugin.auto-annotation:cancel'))}</sl-button>
      <sl-button slot="footer" variant="primary" data-name="start">${escapeHtml(t('plugin.auto-annotation:model_test.form.start'))}</sl-button>
    `;
    document.body.appendChild(form);

    /** @param {string} name @returns {any} */
    const field = name => form.querySelector(`[name="${name}"]`);
    /** @param {string} name @returns {string[]} */
    const checkedValues = name => [...form.querySelectorAll(`sl-checkbox[name="${name}"]`)].filter(c => /** @type {any} */ (c).checked).map(c => /** @type {any} */ (c).value);
    /** @param {string} name @param {number} fallback @returns {number} */
    const numberValue = (name, fallback) => {
      const value = Number(field(name).value);
      return Number.isFinite(value) && field(name).value !== '' ? value : fallback;
    };
    const estimate = /** @type {HTMLElement} */ (form.querySelector('[data-name="estimate"]'));
    const error = /** @type {HTMLElement} */ (form.querySelector('[data-name="error"]'));
    const updateEstimate = () => {
      let batches = 0;
      try { batches = parseBatchSpecs(checkedValues('batch'), field('extraBatches').value).length; } catch { batches = checkedValues('batch').length; }
      const runs = batches * checkedValues('mode').length * Math.max(1, numberValue('repeats', 1));
      estimate.textContent = paged ? t('plugin.auto-annotation:model_test.form.estimate_pages', { n: runs }) : t('plugin.auto-annotation:model_test.form.estimate_units', { n: runs });
    };
    form.addEventListener('sl-change', updateEstimate);
    form.addEventListener('sl-input', updateEstimate);

    return new Promise(resolve => {
      /** @type {ProbeFormValues|null} */
      let result = null;
      const close = () => form.hide();
      form.querySelector('[data-name="cancel"]')?.addEventListener('click', close);
      form.querySelector('[data-name="start"]')?.addEventListener('click', () => {
        try {
          const batches = parseBatchSpecs(checkedValues('batch'), field('extraBatches').value);
          const modes = checkedValues('mode');
          if (!batches.length) throw new Error(t('plugin.auto-annotation:model_test.form.no_batch'));
          if (!modes.length) throw new Error(t('plugin.auto-annotation:model_test.form.no_mode'));
          const model = models[Number(field('model').value)];
          if (!model) throw new Error(t('plugin.auto-annotation:model_test.form.no_model'));
          const inputValue = String(field('input').value);
          result = {
            providerId: model.providerId, modelId: model.modelId, modelLabel: model.label, batches, modes,
            repeats: numberValue('repeats', 1), concurrency: numberValue('concurrency', 1), retries: numberValue('retries', DEFAULT_RETRIES),
            temperature: numberValue('temperature', 0), maxUnits: field('maxUnits').value ? numberValue('maxUnits', 0) || null : null,
            inputStableId: inputValue === 'auto' ? null : inputs[Number(inputValue.slice(1))]?.id ?? null,
            forceBusy: Boolean(field('forceBusy').checked),
          };
          close();
        } catch (err) {
          error.textContent = err.message;
        }
      });
      form.addEventListener('sl-after-hide', event => {
        if (event.target !== form) return;
        form.remove();
        resolve(result);
      });
      // the estimate reads the checkboxes' state, which they only have once defined
      Promise.all(['sl-dialog', 'sl-checkbox', 'sl-input'].map(tag => customElements.whenDefined(tag))).then(() => {
        updateEstimate();
        form.show();
      });
    });
  }
}
