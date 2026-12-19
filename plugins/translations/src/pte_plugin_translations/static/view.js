/**
 * Translations page: the overview of the catalogs by language and the editor (table of messages with
 * a detail panel), the draft dialog and the job card.
 *
 * Calls the plugin's own routes with same-origin fetch (the plugin session cookie and the sandbox
 * client authenticate them). Texts are translated with `window.pteI18n`, dialogs use `window.pteDialog`.
 */

const BASE = '/api/plugins/translations';
const STATES = ['reviewed', 'draft', 'outdated', 'missing'];
const PLACEHOLDER = /\{\{\s*(\w+)\s*\}\}/g;

/**
 * @typedef {{messages: number, translated: number, reviewed: number, draft: number, outdated: number, missing: number, workspace: number, published: number}} Summary
 * @typedef {{namespace: string, label: string, origin: 'frontend'|'server'|'plugin', plugin_id: string|null, repository: string|null, path: string|null, locales: Record<string, Summary>}} Source
 * @typedef {{locales: string[], published: string[], is_admin: boolean, sources: Source[]}} Overview
 * @typedef {{key: string, category: string|null, english: string, text: string|null, state: string, shipped: string|null, shipped_state: string, changed: boolean, origin: string|null, model: string|null, updated_by: string|null, updated_at: string|null, old_english: string|null, published: string|null, unpublished_change: boolean, problems: string[]}} Form
 * @typedef {{key: string, plural: boolean, state: string, changed: boolean, forms: Form[]}} Row
 * @typedef {{id: string, status: string, progress?: {done?: number, total?: number, phase?: string, phase_detail?: string}|null, result?: any, error?: any}} Job
 */

/**
 * @param {string} key
 * @param {Record<string, any>} [params]
 * @returns {string}
 */
const t = (key, params) => pteI18n.t(`plugin.translations:${key}`, params);

/**
 * Call a route of the plugin.
 * @param {string} path
 * @param {{method?: string, body?: any, query?: Record<string, string|string[]>}} [options]
 * @returns {Promise<any>}
 */
async function api(path, { method = 'GET', body, query } = {}) {
  const url = new URL(BASE + path, window.location.origin);
  for (const [name, value] of Object.entries(query || {})) {
    for (const item of Array.isArray(value) ? value : [value]) url.searchParams.append(name, item);
  }
  const response = await fetch(url, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const error = /** @type {Error & {status?: number, detail?: any}} */ (new Error(pteI18n.translateServerMessage(data.detail) || response.statusText));
    error.status = response.status;
    error.detail = data.detail;
    throw error;
  }
  return response.json();
}

/** @param {unknown} error */
function showError(error) {
  pteDialog.alert(error instanceof Error ? error.message : String(error), t('error_title'));
}

/**
 * @param {string} tag
 * @param {Record<string, string>} [attrs]
 * @param {(string|Node|null|undefined)[]} [children]
 * @returns {HTMLElement}
 */
function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (name === 'class') node.className = value;
    else node.setAttribute(name, value);
  }
  for (const child of children) if (child !== null && child !== undefined) node.append(child);
  return node;
}

/** @param {string} id */
const $ = id => /** @type {any} */ (document.getElementById(id));

/**
 * @param {string} locale
 * @returns {string} The name of a language in the page's locale, with its code
 */
function languageName(locale) {
  try {
    const name = new Intl.DisplayNames([pteI18n.locale], { type: 'language' }).of(locale);
    return name && name !== locale ? `${name} (${locale})` : locale;
  } catch {
    return locale;
  }
}

/**
 * @param {string} locale
 * @returns {string} The English name of a language, for the model's prompt
 */
function englishLanguageName(locale) {
  try {
    return new Intl.DisplayNames(['en'], { type: 'language' }).of(locale) || locale;
  } catch {
    return locale;
  }
}

/**
 * @param {string} locale
 * @returns {string[]} The plural categories of a locale
 */
function pluralCategories(locale) {
  try {
    return new Intl.PluralRules(locale).resolvedOptions().pluralCategories;
  } catch {
    return ['one', 'other'];
  }
}

/** @param {string} text */
function placeholderNames(text) {
  return [...(text || '').matchAll(PLACEHOLDER)].map(match => match[1]);
}

// --- state -----------------------------------------------------------------------------------------

/** @type {Overview|null} */
let overview = null;
let locale = '';
/** @type {string|null} */
let namespace = null;
/** @type {Row[]} */
let rows = [];
/** @type {string|null} */
let selectedKey = null;
const checked = new Set();
/** @type {Job|null} */
let job = null;
let draftAddsLanguage = false;

// --- overview --------------------------------------------------------------------------------------

/**
 * @param {Summary|undefined} summary
 * @returns {HTMLElement}
 */
function progressBar(summary) {
  const bar = el('span', { class: 'progress' });
  if (!summary || !summary.messages) return bar;
  for (const state of STATES) {
    const share = (summary[state] / summary.messages) * 100;
    if (share > 0) bar.append(el('span', { class: state, style: `width:${share}%` }));
  }
  return bar;
}

/** @param {Source} source */
function sourceLabel(source) {
  const key = source.plugin_id ? `plugin.${source.plugin_id}:metadata.name` : '';
  const label = key && pteI18n.hasTranslation(key) ? pteI18n.t(key) : source.label;
  return source.origin === 'frontend' && source.namespace === 'common' ? t('origins.common') : label;
}

function renderOverview() {
  if (!overview) return;
  const head = $('overviewHead');
  head.replaceChildren(el('th', {}, [t('overview.catalog')]), ...overview.locales.map(code => {
    const th = el('th', {}, [languageName(code)]);
    if (overview?.published.includes(code)) th.append(el('span', { class: 'pill', title: t('overview.published_hint') }, [t('overview.published')]));
    return th;
  }));
  const body = $('overviewBody');
  body.replaceChildren();
  for (const origin of ['frontend', 'server', 'plugin']) {
    const sources = overview.sources.filter(source => source.origin === origin);
    if (!sources.length) continue;
    body.append(el('tr', { class: 'group' }, [el('td', { colspan: String(overview.locales.length + 1) }, [t(`origins.${origin}`)])]));
    for (const source of sources) {
      const tr = el('tr', {}, [el('td', { class: 'source' }, [sourceLabel(source), el('small', {}, [source.namespace])])]);
      for (const code of overview.locales) {
        const summary = source.locales[code];
        const percent = summary && summary.messages ? Math.round((summary.translated / summary.messages) * 100) : 0;
        const cell = el('td', { class: 'cell', tabindex: '0' }, [
          el('span', { class: 'percent' }, [`${percent}%`]),
          progressBar(summary),
          summary && summary.workspace ? el('small', { class: 'changed' }, [t('overview.changed', { count: summary.workspace })]) : null
        ]);
        cell.title = t('overview.cell_hint', summary || { reviewed: 0, draft: 0, outdated: 0, missing: 0 });
        const open = () => openEditor(code, source.namespace);
        cell.addEventListener('click', open);
        cell.addEventListener('keydown', event => { if (event.key === 'Enter') open(); });
        tr.append(cell);
      }
      body.append(tr);
    }
  }
}

/** @param {string[]} [extra] Locales to show even without catalogs (a language being added) */
async function loadOverview(extra = []) {
  overview = await api('/overview', { query: { locale: extra } });
  document.body.classList.toggle('is-admin', overview.is_admin);
  const select = $('localeSelect');
  select.replaceChildren(...overview.locales.map(code => el('option', { value: code }, [languageName(code)])));
  if (!locale || !overview.locales.includes(locale)) locale = overview.locales[0] || '';
  select.value = locale;
  updateHeader();
  renderOverview();
  renderSources();
}

/** Show "Unpublish" only for a language that has published messages, and "Draft" only for an existing language */
function updateHeader() {
  $('unpublishBtn').hidden = !overview?.published.includes(locale);
  $('draftBtn').disabled = !locale;
}

// --- editor ----------------------------------------------------------------------------------------

/** @param {'overview'|'editor'} tab */
function showTab(tab) {
  $('overview').hidden = tab !== 'overview';
  $('editor').hidden = tab !== 'editor';
  $('tabOverview').classList.toggle('active', tab === 'overview');
  $('tabEditor').classList.toggle('active', tab === 'editor');
}

/**
 * @param {string} code
 * @param {string} ns
 */
async function openEditor(code, ns) {
  locale = code;
  $('localeSelect').value = code;
  namespace = ns;
  selectedKey = null;
  showTab('editor');
  renderSources();
  await loadCatalog();
}

function renderSources() {
  if (!overview) return;
  const filter = $('sourceFilter').value.trim().toLowerCase();
  const list = $('sourceList');
  list.replaceChildren();
  for (const origin of ['frontend', 'server', 'plugin']) {
    const sources = overview.sources.filter(source => source.origin === origin && (!filter || `${sourceLabel(source)} ${source.namespace}`.toLowerCase().includes(filter)));
    if (!sources.length) continue;
    list.append(el('li', { class: 'group' }, [t(`origins.${origin}`)]));
    for (const source of sources) {
      const item = el('li', { class: source.namespace === namespace ? 'active' : '', tabindex: '0' }, [
        el('span', { class: 'name' }, [sourceLabel(source)]),
        progressBar(source.locales[locale])
      ]);
      item.addEventListener('click', () => openEditor(locale, source.namespace));
      list.append(item);
    }
  }
}

async function loadCatalog() {
  if (!namespace || !locale) return;
  const data = await api('/catalog', { query: { namespace, locale, plurals: pluralCategories(locale).join(',') } });
  rows = data.rows;
  checked.clear();
  const source = overview?.sources.find(s => s.namespace === namespace);
  if (source) source.locales[locale] = data.summary;
  renderSources();
  renderRows();
  renderDetail();
}

/** @returns {Row[]} */
function visibleRows() {
  const search = $('search').value.trim().toLowerCase();
  const state = $('stateFilter').value;
  const changedOnly = $('changedOnly').checked;
  return rows.filter(row => {
    if (state && !row.forms.some(form => form.state === state)) return false;
    if (changedOnly && !row.changed) return false;
    if (!search) return true;
    return row.key.toLowerCase().includes(search) || row.forms.some(form => form.english.toLowerCase().includes(search) || (form.text || '').toLowerCase().includes(search));
  });
}

/** @param {string} state */
function stateBadge(state) {
  return el('span', { class: `badge ${state}` }, [t(`states.${state}`)]);
}

function renderRows() {
  const body = $('keyBody');
  body.replaceChildren();
  const visible = visibleRows();
  for (const row of visible) {
    const first = row.forms.find(form => form.category === 'other') || row.forms[0];
    const box = /** @type {HTMLInputElement} */ (el('input', { type: 'checkbox' }));
    box.checked = checked.has(row.key);
    box.addEventListener('click', event => event.stopPropagation());
    box.addEventListener('change', () => { if (box.checked) checked.add(row.key); else checked.delete(row.key); });
    const tr = el('tr', { class: row.key === selectedKey ? 'selected' : '' }, [
      el('td', { class: 'sel' }, [box]),
      el('td', { class: 'key' }, [row.key, row.plural ? el('small', {}, [t('editor.plural')]) : null]),
      el('td', {}, [first.english]),
      el('td', { class: first.text === null ? 'missing-text' : '' }, [first.text ?? '—', row.changed ? el('span', { class: 'dot', title: t('editor.changed_here') }) : null]),
      el('td', {}, [stateBadge(row.state)])
    ]);
    tr.addEventListener('click', () => { selectedKey = row.key; renderRows(); renderDetail(); });
    body.append(tr);
  }
  $('keyCount').textContent = t('editor.count', { count: visible.length, total: rows.length });
}

/**
 * @param {Form} form
 * @returns {HTMLElement}
 */
function placeholderChips(form) {
  const names = placeholderNames(form.english);
  return el('div', { class: 'chips' }, names.map(name => el('code', { class: 'chip' }, [`{{${name}}}`])));
}

/**
 * @param {Row} row
 * @param {Form} form
 * @returns {HTMLElement}
 */
function formEditor(row, form) {
  const area = /** @type {HTMLTextAreaElement} */ (el('textarea', { rows: '3' }));
  area.value = form.text ?? '';
  let base = form.text;
  const problems = el('p', { class: 'problems' }, form.problems.length ? [form.problems.join('; ')] : []);
  const save = async () => {
    if (area.value === (base ?? '')) return;
    try {
      const updated = await api('/message', { method: 'PUT', body: { namespace, locale, key: form.key, text: area.value, base, state: 'reviewed' } });
      base = updated.text;
      Object.assign(form, updated);
      problems.textContent = '';
      refreshRow(row);
    } catch (error) {
      const err = /** @type {Error & {status?: number, detail?: any}} */ (error);
      if (err.status === 409) {
        const current = err.detail?.params?.current ?? '';
        const keep = await pteDialog.confirm(t('editor.conflict', { current, mine: area.value }), t('editor.conflict_title'));
        if (keep) { base = current; await save(); } else { area.value = current; base = current; }
        return;
      }
      problems.textContent = err.message;
    }
  };
  area.addEventListener('change', save);
  area.addEventListener('keydown', event => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); save(); }
  });
  const label = form.category ? t('editor.form', { category: form.category }) : t('editor.translation');
  const meta = [];
  if (form.updated_by) meta.push(t('editor.updated', { user: form.updated_by, date: new Date(form.updated_at || '').toLocaleString(pteI18n.locale) }));
  if (form.model) meta.push(t('editor.drafted_by', { model: form.model }));
  if (form.unpublished_change) meta.push(t('editor.not_published'));
  return el('div', { class: 'form' }, [
    el('div', { class: 'form-head' }, [el('strong', {}, [label]), stateBadge(form.state)]),
    form.category ? el('p', { class: 'english' }, [form.english]) : null,
    form.old_english !== null ? el('p', { class: 'old-english' }, [t('editor.old_english'), ' ', el('del', {}, [form.old_english])]) : null,
    area,
    problems,
    meta.length ? el('small', { class: 'meta' }, [meta.join(' · ')]) : null
  ]);
}

/** @param {Row} row */
function refreshRow(row) {
  row.changed = row.forms.some(form => form.changed);
  const rank = { reviewed: 0, draft: 1, outdated: 2, missing: 3 };
  row.state = row.forms.reduce((worst, form) => (rank[form.state] > rank[worst] ? form.state : worst), 'reviewed');
  renderRows();
  renderDetail();
}

function renderDetail() {
  const panel = $('detail');
  const row = rows.find(r => r.key === selectedKey);
  if (!row) {
    panel.replaceChildren(el('p', { class: 'empty' }, [t('editor.select_key')]));
    return;
  }
  const first = row.forms.find(form => form.category === 'other') || row.forms[0];
  const index = rows.indexOf(row);
  const neighbours = rows.slice(Math.max(0, index - 2), index + 3).filter(r => r !== row);
  const actions = el('div', { class: 'actions' });
  const action = (/** @type {string} */ label, /** @type {() => Promise<void>} */ handler) => {
    const button = el('button', { type: 'button' }, [label]);
    button.addEventListener('click', () => handler().catch(showError));
    actions.append(button);
  };
  const keys = row.forms.map(form => form.key);
  action(t('actions.mark_reviewed'), async () => { await api('/state', { method: 'POST', body: { namespace, locale, keys, state: 'reviewed' } }); await loadCatalog(); });
  action(t('actions.mark_draft'), async () => { await api('/state', { method: 'POST', body: { namespace, locale, keys, state: 'draft' } }); await loadCatalog(); });
  if (row.changed) action(t('actions.revert'), async () => { await api('/revert', { method: 'POST', body: { namespace, locale, keys } }); await loadCatalog(); });
  action(t('actions.redraft'), async () => openDraftDialog({ selected: [row.key] }));
  panel.replaceChildren(
    el('h2', {}, [row.key]),
    el('p', { class: 'ns' }, [namespace || '']),
    el('h3', {}, [t('editor.english')]),
    el('p', { class: 'english main' }, [first.english]),
    placeholderChips(first),
    ...row.forms.map(form => formEditor(row, form)),
    actions,
    neighbours.length ? el('h3', {}, [t('editor.neighbours')]) : null,
    neighbours.length ? el('ul', { class: 'neighbours' }, neighbours.map(r => {
      const f = r.forms.find(form => form.category === 'other') || r.forms[0];
      return el('li', {}, [el('code', {}, [r.key]), ' ', f.english, f.text ? el('span', { class: 'muted' }, [` → ${f.text}`]) : null]);
    })) : null
  );
}

// --- draft dialog and job --------------------------------------------------------------------------

/** @type {{providers: {id: string, label: string, key_required: boolean, error: string|null, models: {id: string, label: string}[]}[], default: {provider_id: string, model_id: string}|null}|null} */
let models = null;

async function fillModels() {
  models = models || await api('/models');
  const select = $('draftModel');
  select.replaceChildren();
  for (const provider of models.providers) {
    if (!provider.models.length) continue;
    const group = el('optgroup', { label: provider.label });
    for (const model of provider.models) group.append(el('option', { value: `${provider.id}\n${model.id}` }, [model.label]));
    select.append(group);
  }
  const fallback = models.default ? `${models.default.provider_id}\n${models.default.model_id}` : '';
  if (fallback) select.value = fallback;
  if (!select.options.length) select.append(el('option', { value: '' }, [t('draft.no_models')]));
  $('draftStart').disabled = !select.value;
}

const COMMON_LOCALES = ['ar', 'cs', 'da', 'de', 'el', 'es', 'et', 'fi', 'fr', 'he', 'hu', 'it', 'ja', 'ko', 'lt', 'nl', 'no', 'pl', 'pt', 'pt-BR', 'ro', 'ru', 'sk', 'sl', 'sv', 'tr', 'uk', 'zh', 'zh-TW'];

/** @param {{add?: boolean, selected?: string[]}} options */
async function openDraftDialog({ add = false, selected } = {}) {
  draftAddsLanguage = add;
  const dialog = $('draftDialog');
  $('draftTitle').textContent = add ? t('draft.title_add') : selected ? t('draft.title_redraft') : t('draft.title_draft', { language: languageName(locale) });
  $('localeRow').hidden = !add;
  $('draftLocale').required = add;
  $('draftLocale').value = add ? '' : locale;
  $('localeSuggestions').replaceChildren(...COMMON_LOCALES.filter(code => !overview?.locales.includes(code)).map(code => el('option', { value: code }, [languageName(code)])));
  $('draftMode').disabled = Boolean(selected) || add;
  $('draftMode').value = 'missing';
  $('draftSources').disabled = Boolean(selected);
  $('draftReference').replaceChildren(el('option', { value: '' }, [t('draft.reference_none')]), ...(overview?.locales || []).filter(code => code !== locale || add).map(code => el('option', { value: code }, [languageName(code)])));
  $('draftGlossary').value = add ? '' : (await api('/glossary', { query: { locale } })).text;
  updateEstimate();
  await fillModels();
  dialog.returnValue = '';
  dialog.showModal();
  dialog.addEventListener('close', () => {
    if (dialog.returnValue === 'ok') startDraft(selected).catch(showError);
  }, { once: true });
}

function updateEstimate() {
  if (!overview) return;
  const code = draftAddsLanguage ? $('draftLocale').value.trim() : locale;
  $('draftLocaleName').textContent = draftAddsLanguage && code ? languageName(code) : '';
  const choice = $('draftSources').value;
  const sources = overview.sources.filter(source => choice === 'all' || (choice === 'core' ? source.origin !== 'plugin' || source.repository === 'mpilhlt/pdf-tei-editor' : source.namespace === namespace));
  const mode = $('draftMode').value;
  const count = sources.reduce((sum, source) => {
    const summary = source.locales[code];
    if (!summary) return sum + (source.locales[locale]?.messages || 0);
    return sum + (mode === 'outdated' ? summary.outdated : summary.missing);
  }, 0);
  $('draftEstimate').textContent = t('draft.estimate', { count });
}

/** @returns {string[]|null} The namespaces chosen in the dialog, null for all */
function chosenNamespaces() {
  const choice = $('draftSources').value;
  if (choice === 'all' || !overview) return null;
  if (choice === 'current') return namespace ? [namespace] : null;
  return overview.sources.filter(source => source.origin !== 'plugin' || source.repository === 'mpilhlt/pdf-tei-editor').map(source => source.namespace);
}

/** @param {string[]} [selected] */
async function startDraft(selected) {
  const code = draftAddsLanguage ? $('draftLocale').value.trim() : locale;
  const [providerId, modelId] = ($('draftModel').value || '\n').split('\n');
  await api('/glossary', { method: 'PUT', body: { locale: code, text: $('draftGlossary').value } });
  const body = {
    locale: code,
    language: englishLanguageName(code),
    namespaces: selected ? [namespace] : chosenNamespaces(),
    mode: selected ? 'selected' : $('draftMode').value,
    keys: selected && namespace ? { [namespace]: selected } : {},
    plural_categories: pluralCategories(code),
    formality: $('draftFormality').value,
    notes: $('draftNotes').value,
    reference_locale: $('draftReference').value || null,
    provider_id: providerId || null,
    model_id: modelId || null
  };
  job = await api('/draft', { method: 'POST', body });
  if (draftAddsLanguage) {
    locale = code;
    await loadOverview([code]);
  }
  $('jobTitle').textContent = t('job.title', { language: languageName(code) });
  $('jobCard').hidden = false;
  $('jobCancel').hidden = false;
  $('jobClose').hidden = true;
  pollJob(code);
}

/** @param {string} code */
async function pollJob(code) {
  if (!job) return;
  try {
    job = await api(`/draft/${job.id}`);
  } catch (error) {
    showError(error);
    return;
  }
  const progress = job.progress || {};
  const total = progress.total || 0;
  const done = progress.done || 0;
  $('jobBar').style.width = total ? `${Math.round((done / total) * 100)}%` : '5%';
  const finished = ['done', 'error', 'cancelled'].includes(job.status);
  if (!finished) {
    $('jobPhase').textContent = total ? t('job.progress', { done, total }) : t('job.waiting');
    setTimeout(() => pollJob(code), 2000);
    return;
  }
  $('jobCancel').hidden = true;
  $('jobClose').hidden = false;
  if (job.status === 'done') {
    const failed = job.result?.failed?.length || 0;
    $('jobPhase').textContent = t('job.done', { stored: job.result?.stored || 0, failed });
    if (failed) console.warn('translations: messages without a draft', job.result.failed);
  } else if (job.status === 'cancelled') {
    $('jobPhase').textContent = t('job.cancelled');
  } else {
    $('jobPhase').textContent = t('job.failed', { error: pteI18n.translateServerMessage(job.error?.message ?? job.error) || '' });
  }
  await loadOverview([code]);
  if (namespace) await loadCatalog();
}

// --- propose upstream ------------------------------------------------------------------------------

/**
 * @typedef {{key: string, base: string|null, ours: string, theirs: string|null}} Conflict
 * @typedef {{namespace: string, label: string, path: string, new_file: boolean, added: number, changed: number, drafts: number, missing: number, dropped: string[], conflicts: Conflict[]}} ProposedCatalog
 * @typedef {{repository: string, branch: string, title: string, body: string, files: number, catalogs: ProposedCatalog[]}} RepositoryProposal
 */

async function openProposeDialog() {
  const dialog = $('proposeDialog');
  $('proposeTitle').textContent = t('propose.title_language', { language: languageName(locale) });
  const body = $('proposeBody');
  body.replaceChildren(el('p', { class: 'hint' }, [t('propose.loading')]));
  dialog.showModal();
  loadProposals().catch(() => undefined);
  let data;
  try {
    data = await api('/proposal', { query: { locale, language: englishLanguageName(locale) } });
  } catch (error) {
    body.replaceChildren(el('p', { class: 'problems' }, [error instanceof Error ? error.message : String(error)]));
    return;
  }
  body.replaceChildren();
  if (!data.has_token) body.append(el('p', { class: 'conflict' }, [t('propose.no_token')]));
  if (!data.repositories.length) body.append(el('p', { class: 'hint' }, [t('propose.nothing')]));
  if (data.unavailable.length) body.append(el('p', { class: 'hint' }, [t('propose.unavailable', { namespaces: data.unavailable.join(', ') })]));
  for (const repo of data.repositories) body.append(repositoryCard(repo, data.has_token));
}

/**
 * @param {RepositoryProposal} repo
 * @param {boolean} hasToken
 * @returns {HTMLElement}
 */
function repositoryCard(repo, hasToken) {
  /** @type {Record<string, Record<string, 'ours'|'theirs'>>} */
  const choices = {};
  const table = el('table', {}, [el('thead', {}, [el('tr', {}, [t('propose.catalog'), t('propose.added'), t('propose.changed'), t('propose.drafts'), t('propose.missing')].map(text => el('th', {}, [text])))])]);
  const tbody = el('tbody');
  const conflictBox = el('div', { class: 'conflicts' });
  for (const catalog of repo.catalogs) {
    tbody.append(el('tr', {}, [
      el('td', {}, [catalog.label, catalog.label !== catalog.namespace ? ' ' : null, catalog.label !== catalog.namespace ? el('code', {}, [catalog.namespace]) : null, catalog.new_file ? el('span', { class: 'pill' }, [t('propose.new_file')]) : null]),
      ...[catalog.added, catalog.changed, catalog.drafts, catalog.missing].map(n => el('td', {}, [String(n)]))
    ]));
    for (const conflict of catalog.conflicts) {
      const name = `c-${repo.repository}-${catalog.namespace}-${conflict.key}`;
      const option = (/** @type {'ours'|'theirs'} */ value, /** @type {string} */ label, /** @type {string|null} */ text) => {
        const input = /** @type {HTMLInputElement} */ (el('input', { type: 'radio', name, value }));
        input.addEventListener('change', () => { (choices[catalog.namespace] ||= {})[conflict.key] = value; });
        return el('label', {}, [input, el('strong', {}, [label]), ' ', text ?? t('propose.deleted')]);
      };
      conflictBox.append(el('div', { class: 'conflict' }, [
        el('div', {}, [t('propose.conflict', { key: `${catalog.namespace}:${conflict.key}` })]),
        option('ours', t('propose.ours'), conflict.ours),
        option('theirs', t('propose.theirs'), conflict.theirs)
      ]));
    }
    if (catalog.dropped.length) conflictBox.append(el('p', { class: 'hint' }, [t('propose.dropped', { keys: catalog.dropped.join(', ') })]));
  }
  table.append(tbody);
  const title = /** @type {HTMLInputElement} */ (el('input', { type: 'text' }));
  title.value = repo.title;
  const text = /** @type {HTMLTextAreaElement} */ (el('textarea', { rows: '6' }));
  text.value = repo.body;
  const result = el('p', { class: 'result' });
  const button = /** @type {HTMLButtonElement} */ (el('button', { type: 'button', class: 'primary' }, [t('propose.open')]));
  button.disabled = !hasToken || repo.files === 0;
  button.addEventListener('click', async () => {
    button.disabled = true;
    result.textContent = t('propose.opening');
    try {
      const pull = await api('/proposal', { method: 'POST', body: { locale, language: englishLanguageName(locale), repository: repo.repository, title: title.value, body: text.value, choices } });
      result.replaceChildren(t(pull.updated ? 'propose.updated' : 'propose.opened', { number: pull.number }), ' ', el('a', { href: pull.url, target: '_blank', rel: 'noopener' }, [pull.url]));
      loadProposals().catch(() => undefined);
    } catch (error) {
      result.textContent = error instanceof Error ? error.message : String(error);
      button.disabled = false;
    }
  });
  return el('section', { class: 'repo' }, [
    el('div', { class: 'repo-head' }, [el('strong', {}, [repo.repository]), el('span', {}, [t('propose.target', { branch: repo.branch, files: repo.files })])]),
    table,
    conflictBox,
    el('label', {}, [el('span', {}, [t('propose.pr_title')]), title]),
    el('label', {}, [el('span', {}, [t('propose.pr_body')]), text]),
    el('div', { class: 'buttons' }, [button]),
    result
  ]);
}

async function loadProposals() {
  const { proposals } = await api('/proposals');
  const list = $('proposalList');
  list.replaceChildren(...(proposals.length ? proposals : [null]).map((/** @type {any} */ p) => p
    ? el('li', {}, [
      el('span', { class: `badge ${p.state || 'closed'}` }, [p.state ? t(`propose.states.${p.state}`) : '?']),
      el('a', { href: p.url, target: '_blank', rel: 'noopener' }, [`${p.repository}#${p.number}`]),
      el('span', { class: 'muted' }, [`${languageName(p.locale)} · ${p.user} · ${new Date(p.updated_at).toLocaleString(pteI18n.locale)}`])
    ])
    : el('li', { class: 'muted' }, [t('propose.none_yet')])));
}

// --- header actions --------------------------------------------------------------------------------

async function exportZip() {
  const url = new URL(`${BASE}/export`, window.location.origin);
  url.searchParams.set('locale', locale);
  const response = await fetch(url);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(pteI18n.translateServerMessage(data.detail) || response.statusText);
  }
  const blob = await response.blob();
  const link = el('a', { href: URL.createObjectURL(blob), download: `translations-${locale}.zip` });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(/** @type {HTMLAnchorElement} */ (link).href), 1000);
}

/** @param {File} file */
async function importFile(file) {
  if (!namespace) {
    await pteDialog.alert(t('import.open_catalog'));
    return;
  }
  const catalog = JSON.parse(await file.text());
  const result = await api('/import', { method: 'POST', body: { namespace, locale, catalog } });
  await pteDialog.alert(t('import.result', { imported: result.imported, unchanged: result.unchanged, skipped: result.skipped.length }));
  await loadCatalog();
}

async function publish() {
  if (!await pteDialog.confirm(t('publish.confirm', { language: languageName(locale) }))) return;
  const result = await api('/publish', { method: 'POST', body: { locale } });
  await pteDialog.alert(t('publish.done', { count: result.messages }));
  await loadOverview();
}

async function unpublish() {
  if (!await pteDialog.confirm(t('publish.confirm_unpublish', { language: languageName(locale) }))) return;
  await api('/unpublish', { method: 'POST', body: { locale } });
  await loadOverview();
}

async function bulkState() {
  const keys = rows.filter(row => checked.has(row.key)).flatMap(row => row.forms.filter(form => form.text !== null).map(form => form.key));
  if (!keys.length) return;
  await api('/state', { method: 'POST', body: { namespace, locale, keys, state: 'reviewed' } });
  await loadCatalog();
}

// --- start -----------------------------------------------------------------------------------------

/**
 * @param {string} id
 * @param {string} event
 * @param {() => any} handler
 */
function on(id, event, handler) {
  $(id).addEventListener(event, () => {
    try {
      const result = handler();
      if (result instanceof Promise) result.catch(showError);
    } catch (error) {
      showError(error);
    }
  });
}

await pteI18n.ready;
on('tabOverview', 'click', () => showTab('overview'));
on('tabEditor', 'click', () => { showTab('editor'); if (!namespace && overview?.sources.length) return openEditor(locale, overview.sources[0].namespace); });
on('localeSelect', 'change', () => { locale = $('localeSelect').value; updateHeader(); renderOverview(); renderSources(); return loadCatalog(); });
on('sourceFilter', 'input', renderSources);
on('search', 'input', renderRows);
on('stateFilter', 'change', renderRows);
on('changedOnly', 'change', renderRows);
on('selectAll', 'change', () => { for (const row of visibleRows()) { if ($('selectAll').checked) checked.add(row.key); else checked.delete(row.key); } renderRows(); });
on('reviewSelectedBtn', 'click', bulkState);
on('redraftSelectedBtn', 'click', () => checked.size ? openDraftDialog({ selected: [...checked] }) : undefined);
on('addLanguageBtn', 'click', () => openDraftDialog({ add: true }));
on('draftBtn', 'click', () => openDraftDialog());
on('draftLocale', 'input', updateEstimate);
on('draftSources', 'change', updateEstimate);
on('draftMode', 'change', updateEstimate);
on('proposeBtn', 'click', openProposeDialog);
on('exportBtn', 'click', exportZip);
on('importBtn', 'click', () => $('importFile').click());
on('importFile', 'change', () => { const file = $('importFile').files[0]; $('importFile').value = ''; return file ? importFile(file) : undefined; });
on('publishBtn', 'click', publish);
on('unpublishBtn', 'click', unpublish);
on('jobCancel', 'click', async () => { if (job) job = await api(`/draft/${job.id}/cancel`, { method: 'POST' }); });
on('jobClose', 'click', () => { $('jobCard').hidden = true; job = null; });
loadOverview().catch(showError);
