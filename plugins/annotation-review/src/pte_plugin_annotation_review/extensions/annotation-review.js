/**
 * Annotation Review frontend extension.
 *
 * Adds a "Review document annotations" item to the AI tools menu (annotation section),
 * enabled only when the open document has machine-readable rules. Running it
 * calls the backend review endpoint and shows the findings as diagnostics
 * merged into the editor's diagnostic set, each with a "Propose fix" action
 * that opens the merge view and a `replacement` that the diagnostics drawer
 * applies directly. When node navigation is on (the `xpath` state is
 * set), the "Annotation auto-review" button of focus mode reviews only the navigated-to node (for a
 * milestone such as `<pb/>`, the text up to the next one, e.g. a page); the
 * menu item always reviews the whole document. Reviews of different nodes can run at the same
 * time: while a node is reviewed, only its own button is disabled (and the menu item, which
 * covers it); while the whole document is reviewed, all are. While the editor's unit review mode is
 * on, the model also records its result as a reviewer: the review units of each chunk
 * are marked OK, or not OK with the rationale of the findings in them. Zone documents
 * (such as GROBID's segmentation training data) are reviewed in page windows: the
 * server shows the model the pages as numbered lines with zone labels and turns its
 * label changes into findings of the same form, and every page of a window is marked.
 * Without the document's page layout, the review of zone documents is disabled. See
 * docs/superpowers/specs/2026-09-24-llm-annotation-review-design.md
 * for the design rationale.
 *
 * The display of the findings (diagnostics, session cache, pruning) is the editor's shared
 * `FindingsDisplay` of `app/src/modules/llm-findings.js`, reached via `getDependency('llm-findings')`.
 *
 * @import { PluginContext } from '../../../../app/src/modules/plugin-context.js'
 * @import { Finding, FindingsDisplay } from '../../../../app/src/modules/llm-findings.js'
 */

/** Diagnostic source tag identifying this plugin's diagnostics. */
const SOURCE = 'annotation-review';

/** Maximum length of the comment of a unit marked not OK by the LLM. */
const UNIT_COMMENT_MAX = 200;

/**
 * @typedef {{fingerprint: string, from: number, to: number, name: string}} ReviewUnit
 * @typedef {{fingerprint: string, state: 'ok'|'not-ok', comment: string}} UnitMark
 */

/**
 * Unit review marks for one reviewed chunk: each review unit whose text lies in the chunk is
 * not OK if a finding falls into it (with the findings' rationales as comment), OK otherwise.
 * Pages (units of zone documents, which are text ranges) are located by the chunk's range
 * instead of by its text.
 * @param {(finding: Finding, docText: string) => {from: number, to: number}|null} locateFinding -
 *   `locateFinding` of the llm-findings module
 * @param {ReviewUnit[]} units - Review units with positions in docText
 * @param {string} docText - Current editor text
 * @param {string} chunkText - Text of the reviewed chunk
 * @param {Finding[]} findings - Findings of the chunk
 * @param {{start: number, end: number}} [chunkRange] - Position of the chunk in docText
 * @returns {UnitMark[]}
 */
export function unitMarksForChunk(locateFinding, units, docText, chunkText, findings, chunkRange) {
  const ranges = findings
    .map(finding => ({ finding, range: locateFinding(finding, docText) }))
    .filter(entry => entry.range !== null);
  /** @type {UnitMark[]} */
  const marks = [];
  for (const unit of units) {
    if (unit.name === 'page' && chunkRange) {
      if (unit.from < chunkRange.start || unit.to > chunkRange.end) continue;
    } else if (!chunkText.includes(docText.slice(unit.from, unit.to))) continue;
    const rationales = ranges
      .filter(({ range }) => range.from < unit.to && range.to > unit.from)
      .map(({ finding }) => finding.rationale);
    let comment = rationales.join('; ');
    if (comment.length > UNIT_COMMENT_MAX) comment = comment.slice(0, UNIT_COMMENT_MAX - 1) + '…';
    marks.push({ fingerprint: unit.fingerprint, state: rationales.length ? 'not-ok' : 'ok', comment });
  }
  return marks;
}

/**
 * Escape text for use in the dialog's HTML message.
 * @param {string} text
 * @returns {string}
 */
function escapeHtml(text) {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

export default class AnnotationReviewExtension extends FrontendExtensionPlugin {
  /**
   * @param {PluginContext} context
   */
  constructor(context) {
    super(context, { name: 'annotation-review', deps: ['xmleditor', 'tools', 'i18n'], lazyDeps: ['client', 'dialog', 'inference-settings', 'lint-utils', 'llm-findings', 'progress', 'session-storage', 'sl-utils', 'tei-utils', 'unit-review'] });
    /** @type {FindingsDisplay|undefined} Created on first use, see _display. */
    this._findingsDisplay = undefined;
    /** @type {HTMLElement|undefined} The Tools-menu item, created in start(). */
    this._menuItem = undefined;
    /**
     * @type {string|null} Why the open document cannot be reviewed: a zone document without
     *   its page layout; null otherwise.
     */
    this._layoutMissing = null;
    /**
     * Buttons shown on the focused node in the XML editor's focus mode, created on first use (see
     * _focusActions), when the catalogs are loaded.
     * @type {{idle: object, busy: object}|undefined}
     */
    this._focusActionsCache = undefined;
    /**
     * The running reviews by key (see _runKey): the document and the navigation xpath of the
     * reviewed node, null for the whole document.
     * @type {Map<string, {xml: string|null, xpath: string|null, progressId: string}>}
     */
    this._runs = new Map();
  }

  /**
   * Translate a message (`t()` of the i18n module).
   * @param {string} key - Full key, `plugin.annotation-review:<key>` for the plugin's catalog
   * @param {Record<string, string|number>} [params]
   * @returns {string}
   */
  t(key, params) {
    return this.getDependency('i18n').t(key, params);
  }

  /**
   * The focus-mode buttons: `idle` on the focused node, `busy` while its node is reviewed
   * (disabled, with a spinner, with editor cores that support them).
   * @returns {{idle: object, busy: object}}
   */
  get _focusActions() {
    if (!this._focusActionsCache) {
      const idle = {
        label: this.t('plugin.annotation-review:focus_action.label'),
        title: this.t('plugin.annotation-review:focus_action.title'),
        run: () => { this.runReview(); },
      };
      this._focusActionsCache = { idle, busy: { ...idle, disabled: true, busy: true, title: this.t('plugin.annotation-review:focus_action.busy') } };
    }
    return this._focusActionsCache;
  }

  /**
   * Like `FrontendExtensionPlugin.callPluginApi()`, but an error whose `detail` is a message with a
   * code (see `user_error()` on the server) is thrown with the message in the user's language.
   * The base class turns such a detail into "[object Object]".
   * @param {string} endpoint - Plugin endpoint path
   * @param {string} [method='GET'] - HTTP method
   * @param {Object|null} [params=null] - Query params for GET, or JSON body for POST/PUT
   * @returns {Promise<any>} Parsed JSON response
   */
  async callPluginApi(endpoint, method = 'GET', params = null) {
    const url = new URL(endpoint, window.location.origin);
    /** @type {RequestInit} */
    const options = { method, headers: { 'X-Session-ID': this.state?.sessionId || '' } };
    if (params) {
      if (method === 'GET') {
        Object.entries(params).forEach(([k, v]) => url.searchParams.set(k, String(v)));
      } else {
        options.headers = { ...options.headers, 'Content-Type': 'application/json' };
        options.body = JSON.stringify(params);
      }
    }
    const response = await fetch(url.toString(), options);
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: response.statusText }));
      const detail = err.detail;
      let message = response.statusText;
      if (typeof detail === 'string' && detail) message = detail;
      else if (detail && typeof detail === 'object' && detail.message) {
        message = detail.code ? this.getDependency('i18n').translateServerMessage(detail) : detail.message;
      }
      throw new Error(message);
    }
    return response.json();
  }

  /**
   * Key of a review in `_runs`.
   * @param {string|null} xml - Stable id of the document
   * @param {string|null} xpath - Navigation xpath of the reviewed node, null for the whole document
   * @returns {string}
   */
  _runKey(xml, xpath) {
    return JSON.stringify([xml, xpath]);
  }

  /**
   * True if a review of the given document covers the given node: a review of the same node or of
   * the whole document. For the whole document (xpath null), any review of the document counts.
   * @param {string|null} xml - Stable id of the document
   * @param {string|null} xpath - Navigation xpath of the node, null for the whole document
   * @returns {boolean}
   */
  _isRunning(xml, xpath) {
    for (const run of this._runs.values()) {
      if (run.xml === xml && (run.xpath === null || xpath === null || run.xpath === xpath)) return true;
    }
    return false;
  }

  /**
   * A progress widget id that no running review uses: `annotation-review`, then
   * `annotation-review-2` etc., so that the widgets keep their stored position and size.
   * @returns {string}
   */
  _freeProgressId() {
    const used = new Set([...this._runs.values()].map(run => run.progressId));
    let id = SOURCE;
    for (let n = 2; used.has(id); n++) id = `${SOURCE}-${n}`;
    return id;
  }

  /**
   * The navigated-to node changed: its focus-mode button is disabled only while it is reviewed.
   * @param {string|null} [_xpath]
   * @returns {void}
   */
  onXpathChange(_xpath) {
    this._updateMenuState();
  }

  /**
   * The display of the findings of the last review (created on first use).
   * @returns {FindingsDisplay}
   */
  get _display() {
    if (!this._findingsDisplay) {
      const { FindingsDisplay } = this.getDependency('llm-findings');
      const { SessionStorage } = this.getDependency('session-storage');
      this._findingsDisplay = new FindingsDisplay({
        source: SOURCE,
        getXmleditor: () => this.getDependency('xmleditor'),
        getLintUtils: () => this.getDependency('lint-utils'),
        sessionStorage: new SessionStorage(SOURCE),
        proposeFix: (finding, from, to) => this._proposeFix(finding, from, to),
        getDocId: () => this.state?.xml || null,
      });
    }
    return this._findingsDisplay;
  }

  /**
   * Add the Tools-menu item, attach the findings display (re-merge when another source replaces
   * the diagnostics, prune after edits, session cache) and restore the cached findings.
   * @returns {Promise<void>}
   */
  async start() {
    const item = document.createElement('sl-menu-item');
    item.textContent = this.t('plugin.annotation-review:menu.label');
    item.disabled = true;
    item.addEventListener('click', () => this.runReview(undefined, { wholeDocument: true }));
    this._menuItem = item;
    // order: after the items of auto-annotation, whichever extension starts first
    this.getDependency('tools').addMenuItems([item], 'annotation', { order: 20 });
    const xmleditor = this.getDependency('xmleditor');
    xmleditor.on('editorReady', () => this._updateMenuState());
    this._updateMenuState();
    // services.load() loads the editor content before it sets `state.xml`, so the restore
    // usually happens in onXmlChange(); attach() also restores on editorAfterLoad
    this._display.attach();
  }

  /**
   * Startup phase `documentsLoaded`: restores the findings of the document restored at startup
   * and checks its layout.
   * @returns {Promise<void>}
   */
  async documentsLoaded() {
    this._updateMenuState();
    this._display.restore(this.state?.xml || null);
    await this._checkLayout();
  }

  /**
   * Store findings and display them as diagnostics.
   * @param {Finding[]} findings
   * @param {boolean} [openPanel] Expand the diagnostics drawer
   * @returns {void}
   */
  showFindings(findings, openPanel = true) {
    this._display.show(findings, openPanel);
  }

  /**
   * Remove all findings and their diagnostics.
   * @returns {void}
   */
  clearFindings() {
    this._display.clear();
  }

  /**
   * Open the merge view showing only the given finding's change.
   * @param {Finding} finding
   * @param {number} from
   * @param {number} to
   * @returns {Promise<void>}
   */
  async _proposeFix(finding, from, to) {
    const xmleditor = this.getDependency('xmleditor');
    const { buildModifiedText } = this.getDependency('llm-findings');
    const modified = buildModifiedText(xmleditor.getView().state.doc.toString(), from, to, finding);
    if (modified === null) {
      this.getDependency('sl-utils').notify(
        this.t('plugin.annotation-review:finding_outdated'),
        'warning',
        'exclamation-triangle'
      );
      return;
    }
    try {
      await xmleditor.showMergeView(modified);
    } catch (err) {
      this.getDependency('sl-utils').notify(
        this.t('plugin.annotation-review:show_fix_failed', { error: err.message }),
        'danger',
        'exclamation-octagon'
      );
    }
  }

  /**
   * A different document is being loaded; drop the findings of the previous
   * one from the editor but keep them in the session cache, so that they are
   * restored when it is loaded again (see `FindingsDisplay.switchDocument()`).
   * @param {string} [_doc] New document identifier
   * @returns {Promise<void>}
   */
  async onXmlChange(_doc) {
    this._display.switchDocument(this.state?.xml || null);
    this._layoutMissing = null;
    this._updateMenuState();
    await this._checkLayout();
  }

  /**
   * Find out whether the open document is a zone document without page layout, which cannot
   * be reviewed (`GET /api/v1/files/{stable_id}/layout`), and update the menu item.
   * @returns {Promise<void>}
   */
  async _checkLayout() {
    const stableId = this.state?.xml || null;
    let missing = null;
    let apiClient = null;
    try {
      apiClient = stableId ? this.getDependency('client').apiClient : null;
    } catch {
      // no API client (e.g. in tests)
    }
    if (apiClient && typeof apiClient.filesGetLayout === 'function') {
      try {
        const layout = await apiClient.filesGetLayout(stableId);
        if (layout.status === 'missing') missing = this.t('plugin.annotation-review:errors.layout_missing');
      } catch {
        // the review reports the problem
      }
    }
    if (this.state?.xml !== stableId) return;
    this._layoutMissing = missing;
    this._updateMenuState();
  }

  /**
   * Enable the menu item, and the "Annotation auto-review" button on the node focused in
   * focus mode, only if a document is open and has reviewable rules. While a review of the document
   * runs, the menu item is disabled; the button only while its node or the whole document is
   * reviewed.
   * No-op before start() has created the item.
   * @returns {void}
   */
  _updateMenuState() {
    if (!this._menuItem) return;
    const tree = this.getDependency('xmleditor').getXmlTree();
    const available = Boolean(tree) && this.hasReviewableRules(tree) && this._layoutMissing === null;
    const xml = this.state?.xml || null;
    this._menuItem.disabled = !available || this._isRunning(xml, null);
    this._menuItem.title = this._layoutMissing ?? (available ? '' : this.t('plugin.annotation-review:menu.requires_rules'));
    const busy = this._isRunning(xml, this.state?.xpath || null);
    this.getDependency('xmleditor').setFocusAction(SOURCE, available ? (busy ? this._focusActions.busy : this._focusActions.idle) : null);
  }

  /**
   * Ask for confirmation naming the provider/model (not when only the node
   * selected in node navigation is reviewed), then review the document
   * chunk by chunk behind a minimizable, cancellable progress widget. Findings
   * are displayed as each chunk completes; cancelling keeps those found so
   * far. review() notifies on its own failure paths (including "no default
   * model"), so a null result is silent. Reviews of other nodes may run at the same time; a node
   * or document that is being reviewed is not reviewed again.
   * @param {{providerId: string, modelId: string}} [override]
   * @param {{wholeDocument?: boolean}} [options] wholeDocument reviews the whole
   *   document even while node navigation has selected a node (the AI tools menu item)
   * @returns {Promise<void>}
   */
  async runReview(override, options = {}) {
    const xpath = options.wholeDocument ? null : (this.state?.xpath || null);
    const xmlBefore = this.state?.xml ?? null;
    if (this._isRunning(xmlBefore, xpath)) return;
    const resolved = override ?? this.getDependency('inference-settings').getDefaultModel();
    let label = '';
    if (resolved) {
      label = this.getDependency('inference-settings').getModelLabel(resolved.providerId, resolved.modelId);
    }
    if (resolved && !xpath) {
      const confirmed = await this.getDependency('dialog').confirm(
        this.t('plugin.annotation-review:confirm.message', { model: escapeHtml(label) }),
        this.t('plugin.annotation-review:confirm.title')
      );
      if (!confirmed || this._isRunning(xmlBefore, xpath)) return;
    }
    const progress = this.getDependency('progress');
    const progressId = this._freeProgressId();
    const runKey = this._runKey(xmlBefore, xpath);
    let heading;
    if (xpath) heading = label ? this.t('plugin.annotation-review:progress.node_using', { model: label }) : this.t('plugin.annotation-review:progress.node');
    else heading = label ? this.t('plugin.annotation-review:progress.document_using', { model: label }) : this.t('plugin.annotation-review:progress.document');
    const documentChanged = () => (this.state?.xml ?? null) !== xmlBefore;
    let cancelled = false;
    let done = 0;
    let total = 0;
    let discarded = 0;
    // findings of the review received so far, of which the display holds those not dismissed or applied
    let received = 0;
    let appended = 0;
    this._runs.set(runKey, { xml: xmlBefore, xpath, progressId });
    this._updateMenuState();
    progress.show(progressId, { title: this.t('plugin.annotation-review:progress.title'), label: heading, value: null, cancellable: true, onCancel: () => { cancelled = true; } });
    try {
      const findings = await this.review(resolved ?? undefined, {
        xpath,
        onStart: (chunksTotal) => {
          total = chunksTotal;
          progress.setValue(progressId, 0);
          progress.setLabel(progressId, this.t('plugin.annotation-review:progress.part', { heading, part: 1, total: chunksTotal }));
        },
        isCancelled: () => cancelled || documentChanged(),
        onDiscarded: (count) => { discarded += count; },
        onProgress: (chunksDone, chunksTotal, foundSoFar) => {
          done = chunksDone;
          total = chunksTotal;
          progress.setValue(progressId, Math.round((chunksDone / chunksTotal) * 100));
          progress.setLabel(progressId, this.t('plugin.annotation-review:progress.part', { heading, part: Math.min(chunksDone + 1, chunksTotal), total: chunksTotal }));
          // findings from a different document must not attach to another one
          if (documentChanged()) return;
          // the findings of the previous review of the node (or document) are replaced by those of this one
          if (chunksDone === 1) this._clearFindingsOf(xpath);
          // appended, so that findings dismissed or applied meanwhile do not come back; the drawer
          // opens for the first findings only
          const added = foundSoFar.slice(received);
          received = foundSoFar.length;
          if (added.length) appended += this._display.append(added, appended === 0);
        },
      });
      if (findings === null || documentChanged()) return;
      const count = findings.length;
      if (cancelled) {
        this.getDependency('sl-utils').notify(
          this.t('plugin.annotation-review:result.cancelled', { done, total, count }),
          'warning',
          'exclamation-triangle'
        );
        return;
      }
      if (!count && discarded) {
        this.getDependency('sl-utils').notify(
          this.t('plugin.annotation-review:result.none_usable', { count: discarded }),
          'warning',
          'exclamation-triangle'
        );
        return;
      }
      this.getDependency('sl-utils').notify(
        count ? this.t('plugin.annotation-review:result.found', { count }) : this.t('plugin.annotation-review:result.none_found'),
        count ? 'primary' : 'success',
        count ? 'info-circle' : 'check-circle'
      );
    } finally {
      this._runs.delete(runKey);
      this._updateMenuState();
      progress.hide(progressId);
    }
  }

  /**
   * Remove the findings of the given node, i.e. those whose text lies in its current range, or all
   * findings for the whole document (xpath null). Findings of other nodes, e.g. of a review that
   * runs at the same time, are kept. Keeps all if the node cannot be resolved any more.
   * @param {string|null} xpath - Navigation xpath of the node, null for the whole document
   * @returns {void}
   */
  _clearFindingsOf(xpath) {
    if (xpath === null) {
      this._display.clear();
      return;
    }
    let range;
    try {
      range = this.getDependency('xmleditor').getRangeByXpath(xpath);
    } catch {
      return;
    }
    const docText = this.getDependency('xmleditor').getView().state.doc.toString();
    const { locateFinding } = this.getDependency('llm-findings');
    const findings = this._display.findings;
    const kept = findings.filter(finding => {
      const at = locateFinding(finding, docText);
      return !at || at.from < range.from || at.to > range.to;
    });
    if (kept.length !== findings.length) this._display.show(kept, false);
  }

  /**
   * True if the given document has at least one editorialDecl category with
   * a "machine"-subtype ref — i.e. there is something to review against.
   * @param {Document} xmlDoc
   * @returns {boolean}
   */
  hasReviewableRules(xmlDoc) {
    const guides = this.getDependency('tei-utils').getEditorialDeclGuides(xmlDoc);
    return guides.some(g => g.refs.some(r => r.subtype === 'machine'));
  }

  /**
   * Return the raw XML of the node the given navigation xpath points to, as it appears in the
   * given editor text, or null (user notified) if it cannot be resolved. For a milestone such as
   * `<pb/>`, this is the text up to the next one: the page.
   * @param {string} xpath
   * @param {string} docText
   * @returns {string|null}
   */
  _nodeText(xpath, docText) {
    try {
      const { from, to } = this.getDependency('xmleditor').getRangeByXpath(xpath);
      return docText.slice(from, to);
    } catch (err) {
      this.getDependency('sl-utils').notify(
        this.t('plugin.annotation-review:node_failed', { error: err.message }),
        'warning',
        'exclamation-triangle'
      );
      return null;
    }
  }

  /**
   * Position of a reviewed chunk in the current editor text: as sent if the text is unchanged,
   * otherwise where the chunk's text now occurs, if exactly once (e.g. after another review
   * running at the same time wrote its marks into the header, or the user edited elsewhere).
   * @param {string} xml - The document text sent for review
   * @param {string} docText - Current editor text
   * @param {number} start - Chunk start in xml
   * @param {number} end - Chunk end in xml
   * @returns {{start: number, end: number}|undefined}
   */
  _chunkRange(xml, docText, start, end) {
    if (docText === xml) return { start, end };
    const chunkText = xml.slice(start, end);
    const at = docText.indexOf(chunkText);
    if (at === -1 || docText.indexOf(chunkText, at + 1) !== -1) return undefined;
    return { start: at, end: at + chunkText.length };
  }

  /**
   * Records the review of a chunk in the editor's unit review mode (if it is on): the review units
   * of the chunk are marked OK or not OK by the model, as a reviewer of its own. Editors without
   * unit review, and responses without the chunk position, are ignored.
   * @param {string} xml - The document text sent for review
   * @param {{findings: Finding[], chunk_start?: number|null, chunk_end?: number|null}} response
   * @param {{providerId: string, modelId: string}} model
   * @returns {Promise<void>}
   */
  async _recordUnitReview(xml, response, model) {
    if (response.chunk_start == null || response.chunk_end == null) return;
    let unitReview;
    try {
      unitReview = this.getDependency('unit-review');
    } catch {
      return;
    }
    if (!unitReview?.isEnabled?.()) return;
    const docText = this.getDependency('xmleditor').getView().state.doc.toString();
    const chunkText = xml.slice(response.chunk_start, response.chunk_end);
    const chunkRange = this._chunkRange(xml, docText, response.chunk_start, response.chunk_end);
    const { locateFinding } = this.getDependency('llm-findings');
    const marks = unitMarksForChunk(locateFinding, unitReview.getUnits(), docText, chunkText, response.findings, chunkRange);
    if (!marks.length) return;
    let name = model.modelId;
    try {
      name = this.getDependency('inference-settings').getModelLabel(model.providerId, model.modelId) || name;
    } catch {
      // keep the model id
    }
    const id = `llm-${model.providerId}-${model.modelId}`.replace(/[^\w.-]/g, '-');
    await unitReview.setMarks({ id, name }, marks);
  }

  /**
   * Review the current editor document's annotations against its own
   * editorialDecl rules, one backend chunk at a time. Resolves provider/model
   * from the given override, or from the shared default (Part F), unless one
   * isn't configured.
   * @param {{providerId: string, modelId: string}} [override]
   * @param {{xpath?: string|null, isCancelled?: () => boolean, onStart?: (total: number) => void, onProgress?: (done: number, total: number, findings: Finding[]) => void, onDiscarded?: (count: number) => void}} [hooks]
   *   xpath limits the review to that node (the navigation mode's `xpath` state); onStart runs once the chunk count is known; isCancelled is polled before each further chunk; onProgress runs after each chunk with all findings so far; onDiscarded runs for each chunk in which the backend discarded findings whose quoted text does not occur exactly once in the document.
   * @returns {Promise<Finding[]|null>}
   *   The findings (possibly partial if cancelled); null when the review could not be started or a chunk failed (user already notified).
   */
  async review(override, hooks = {}) {
    const xmleditorApi = this.getDependency('xmleditor');
    const xmlDoc = xmleditorApi.getXmlTree();
    if (!xmlDoc) {
      this.getDependency('sl-utils').notify(this.t('plugin.annotation-review:no_document'), 'warning', 'exclamation-triangle');
      return null;
    }

    if (!this.hasReviewableRules(xmlDoc)) {
      this.getDependency('sl-utils').notify(
        this.t('plugin.annotation-review:no_rules'),
        'warning',
        'exclamation-triangle'
      );
      return null;
    }

    if (this._layoutMissing) {
      this.getDependency('sl-utils').notify(this._layoutMissing, 'warning', 'exclamation-triangle');
      return null;
    }

    const resolved = override ?? this.getDependency('inference-settings').getDefaultModel();
    if (!resolved) {
      this.getDependency('sl-utils').notify(
        this.t('plugin.annotation-review:no_model'),
        'warning',
        'exclamation-triangle'
      );
      return null;
    }

    let xml = xmleditorApi.getEditorContent();
    /** @type {{scope?: string, stable_id?: string}} */
    const scoped = {};
    // zone documents are reviewed by page, which needs the layout of the saved document
    if (this.state?.xml) scoped.stable_id = this.state.xml;
    if (hooks.xpath) {
      // positions of the syntax tree refer to the editor text, so slice and send that
      xml = xmleditorApi.getView().state.doc.toString();
      const scope = this._nodeText(hooks.xpath, xml);
      if (scope === null) return null;
      scoped.scope = scope;
    }
    /** @type {Finding[]} */
    const findings = [];
    let total;
    try {
      ({ chunk_count: total } = await this.callPluginApi('/api/plugins/annotation-review/plan', 'POST', { xml, ...scoped }));
    } catch (err) {
      this.getDependency('sl-utils').notify(this.t('plugin.annotation-review:failed', { error: err.message }), 'danger', 'exclamation-octagon');
      return null;
    }
    hooks.onStart?.(total);
    for (let index = 0; index < total; index++) {
      if (index > 0 && hooks.isCancelled?.()) break;
      try {
        const response = await this.callPluginApi(
          '/api/plugins/annotation-review/review',
          'POST',
          { xml, ...scoped, provider_id: resolved.providerId, model_id: resolved.modelId, chunk_index: index }
        );
        total = response.chunk_count ?? total;
        for (const finding of response.findings) findings.push({ ...finding, id: findings.length });
        if (response.discarded) hooks.onDiscarded?.(response.discarded);
        await this._recordUnitReview(xml, response, resolved);
      } catch (err) {
        this.getDependency('sl-utils').notify(
          total > 1 ? this.t('plugin.annotation-review:failed_in_part', { part: index + 1, total, error: err.message }) : this.t('plugin.annotation-review:failed', { error: err.message }),
          'danger',
          'exclamation-octagon'
        );
        return null;
      }
      hooks.onProgress?.(index + 1, total, [...findings]);
    }
    return findings;
  }
}
