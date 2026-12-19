/**
 * GROBID frontend extension: "Configure GROBID server".
 *
 * Adds an item to the GROBID section of the Tools menu, shown to administrators only. It opens a
 * dialog with the settings of the plugin (`plugin.grobid.*` config keys, see `PLUGIN_CONFIG_SPECS`
 * in config/__init__.py): the server URL, the Hugging Face Space hosting the server, the timeouts
 * and the training data cache. "Save" writes the changed values (`POST /api/v1/config/set`, admin
 * only) and then checks the connection to the saved server with the plugin's diagnostics route
 * (`GET /api/plugins/grobid/diagnostics`), whose result the dialog shows. The server reads the
 * values on every use, so they apply without a restart; an extractor list cached by the page is
 * only updated when the page is reloaded.
 *
 * A config value overrides the environment variable of the same setting (e.g. `GROBID_SERVER_URL`);
 * an empty value lets the environment variable apply.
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
 * @param {string} key - `plugin.grobid:<key>`
 * @param {Record<string, unknown>} [params]
 * @returns {string}
 */
function t(key, params) {
  return translate(key, params);
}

/** Roles that may configure the GROBID server; setting config values requires the admin role. */
const CONFIG_ROLES = ['admin'];

/**
 * A setting of the dialog.
 * @typedef {object} GrobidSetting
 * @property {string} name - Name of the form field and of the message keys (`config.<name>.*`)
 * @property {string} key - Config key
 * @property {'string'|'number'|'boolean'} type - Type of the config value
 */

/**
 * Values of the settings, by setting name.
 * @typedef {Record<string, string|number|boolean>} GrobidSettingValues
 */

/**
 * The settings of the dialog, in display order.
 * @type {GrobidSetting[]}
 */
export const SETTINGS = [
  { name: 'url', key: 'plugin.grobid.server.url', type: 'string' },
  { name: 'hf_space', key: 'plugin.grobid.server.hf_space', type: 'string' },
  { name: 'timeout', key: 'plugin.grobid.server.timeout', type: 'number' },
  { name: 'extraction_timeout', key: 'plugin.grobid.extraction.timeout', type: 'number' },
  { name: 'cache_disabled', key: 'plugin.grobid.cache.disabled', type: 'boolean' },
];

/** Values of the settings that have no config value (the defaults of PLUGIN_CONFIG_SPECS). */
export const DEFAULTS = { url: '', hf_space: '', timeout: 10, extraction_timeout: 300, cache_disabled: false };

/**
 * A config value as the value of a setting of type `type`. Config values may be stored as
 * strings (e.g. "true" or "300" from an environment variable).
 * @param {GrobidSetting['type']} type
 * @param {unknown} value - Config value, `null` or `undefined` if there is none
 * @param {string|number|boolean} fallback - Value if there is no usable config value
 * @returns {string|number|boolean}
 */
export function settingValue(type, value, fallback) {
  if (value === null || value === undefined) return fallback;
  if (type === 'boolean') {
    return typeof value === 'boolean' ? value : ['1', 'true', 'yes', 'on'].includes(String(value).trim().toLowerCase());
  }
  if (type === 'number') {
    const number = Number(value);
    return value === '' || Number.isNaN(number) ? fallback : number;
  }
  return String(value);
}

/**
 * Why the values cannot be saved: one message per invalid value, none if they are all valid.
 * @param {GrobidSettingValues} values
 * @returns {string[]}
 */
export function validateSettings(values) {
  /** @type {string[]} */
  const errors = [];
  const url = String(values.url ?? '').trim();
  if (url !== '' && !/^https?:\/\/[^\s/]+/i.test(url)) errors.push(t('plugin.grobid:config.invalid.url'));
  const space = String(values.hf_space ?? '').trim();
  if (space !== '' && !/^[^\s/]+\/[^\s/]+$/.test(space)) errors.push(t('plugin.grobid:config.invalid.hf_space'));
  for (const name of ['timeout', 'extraction_timeout']) {
    const value = values[name];
    if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) {
      errors.push(t('plugin.grobid:config.invalid.number', { field: t(`plugin.grobid:config.${name}.label`) }));
    }
  }
  return errors;
}

/**
 * The settings whose value differs from the saved one, as config key and value.
 * @param {GrobidSettingValues} saved - Values loaded when the dialog opened, or last saved
 * @param {GrobidSettingValues} values - Values of the form
 * @returns {Array<{ key: string, value: string|number|boolean }>}
 */
export function changedSettings(saved, values) {
  return SETTINGS
    .filter(setting => values[setting.name] !== saved[setting.name])
    .map(setting => ({ key: setting.key, value: values[setting.name] }));
}

/**
 * A check of the plugin's diagnostics route.
 * @typedef {object} DiagnosticCheck
 * @property {string} check - e.g. `environment`, `dns_resolution:<host>`, `grobid_health`
 * @property {'ok'|'fail'} status
 * @property {unknown} [detail]
 */

/**
 * The connection to the GROBID server as the diagnostics report it.
 * @typedef {object} ConnectionStatus
 * @property {'ready'|'no_url'|'failed'} state
 * @property {string} message - Message for the dialog
 */

/**
 * Summarize the result of the diagnostics route for the dialog.
 * @param {DiagnosticCheck[]} checks
 * @returns {ConnectionStatus}
 */
export function connectionStatus(checks) {
  if (checks.some(c => c.check === 'grobid_url_configured' && c.status === 'fail')) {
    return { state: 'no_url', message: t('plugin.grobid:config.status.no_url') };
  }
  const environment = checks.find(c => c.check === 'environment');
  const url = String(/** @type {{ grobid_url?: string }} */ (environment?.detail ?? {}).grobid_url ?? '');
  const health = checks.find(c => c.check === 'grobid_health');
  const response = /** @type {{ status_code?: number, elapsed_ms?: number }} */ (health?.detail ?? {});
  if (health?.status === 'ok' && response.status_code === 200) {
    return { state: 'ready', message: t('plugin.grobid:config.status.ready', { url, ms: response.elapsed_ms ?? 0 }) };
  }
  // the first failed check tells where the connection breaks; else the health check gave an error status
  const failed = checks.find(c => c.status === 'fail' && !c.check.startsWith('internet_access')) ?? health;
  let detail = '';
  if (failed) {
    const value = failed.detail;
    if (typeof value === 'string') detail = value;
    else if (value && typeof value === 'object' && 'status_code' in value) detail = `HTTP ${/** @type {{ status_code: number }} */ (value).status_code}`;
    else if (value !== undefined) detail = JSON.stringify(value);
  }
  return { state: 'failed', message: t('plugin.grobid:config.status.failed', { url, check: failed?.check ?? 'grobid_health', detail }) };
}

/**
 * Escape text for use in HTML, also in attribute values.
 * @param {string} text
 * @returns {string}
 */
function escapeHtml(text) {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

export default class GrobidConfigExtension extends FrontendExtensionPlugin {
  /**
   * @param {PluginContext} context
   */
  constructor(context) {
    super(context, { name: 'grobid-config', deps: ['tools', 'i18n'], lazyDeps: ['acl-utils', 'client'] });
    /** @type {HTMLElement|undefined} The Tools-menu item, created in start(). */
    this._menuItem = undefined;
  }

  /**
   * Add the Tools-menu item.
   * @returns {Promise<void>}
   */
  async start() {
    setTranslator(this.getDependency('i18n').t);
    const item = document.createElement('sl-menu-item');
    item.innerHTML = `<sl-icon slot="prefix" name="gear"></sl-icon>${escapeHtml(t('plugin.grobid:config.menu'))}`;
    item.dataset.testId = 'grobid-config-menu-item';
    item.addEventListener('click', () => { this.openDialog(); });
    this._menuItem = item;
    // after the endpoints of the plugin (order 100)
    this.getDependency('tools').addMenuItems([item], 'grobid', { order: 200 });
    this._updateMenuState();
  }

  /**
   * @returns {Promise<void>}
   */
  async onUserChange() {
    this._updateMenuState();
  }

  /**
   * Whether the current user may configure the GROBID server.
   * @returns {boolean}
   */
  _mayConfigure() {
    const user = this.state?.user;
    return Boolean(user) && this.getDependency('acl-utils').userHasRole(user, CONFIG_ROLES);
  }

  /**
   * Show the menu item to administrators only.
   */
  _updateMenuState() {
    if (!this._menuItem) return;
    this._menuItem.style.display = this._mayConfigure() ? '' : 'none';
  }

  /**
   * The saved values of the settings.
   * @returns {Promise<GrobidSettingValues>}
   */
  async loadSettings() {
    const apiClient = this.getDependency('client').apiClient;
    /** @type {GrobidSettingValues} */
    const values = {};
    for (const setting of SETTINGS) {
      let value = null;
      try {
        value = await apiClient.configGet(setting.key);
      } catch (err) {
        // a key the plugin has not stored yet does not exist
        if (/** @type {{ statusCode?: number }} */ (err)?.statusCode !== 404) throw err;
      }
      values[setting.name] = settingValue(setting.type, value, DEFAULTS[/** @type {keyof typeof DEFAULTS} */ (setting.name)]);
    }
    return values;
  }

  /**
   * Save the changed settings.
   * @param {Array<{ key: string, value: string|number|boolean }>} changes
   * @returns {Promise<void>}
   */
  async saveSettings(changes) {
    const apiClient = this.getDependency('client').apiClient;
    for (const { key, value } of changes) {
      await apiClient.configSet({ key, value });
    }
  }

  /**
   * Check the connection to the saved GROBID server.
   * @returns {Promise<ConnectionStatus>}
   */
  async checkConnection() {
    const result = /** @type {{ checks: DiagnosticCheck[] }} */ (await this.callPluginApi('/api/plugins/grobid/diagnostics', 'GET'));
    return connectionStatus(result.checks);
  }

  /**
   * Open the settings dialog, see the file comment.
   * @returns {Promise<void>}
   */
  async openDialog() {
    const dialog = document.createElement('sl-dialog');
    dialog.label = t('plugin.grobid:config.title');
    dialog.dataset.testId = 'grobid-config-dialog';
    dialog.style.setProperty('--width', '36rem');
    /** @param {string} name @returns {string} */
    const label = name => escapeHtml(t(`plugin.grobid:config.${name}.label`));
    /** @param {string} name @returns {string} */
    const help = name => escapeHtml(t(`plugin.grobid:config.${name}.help`));
    dialog.innerHTML = `
      <style>
        .gc-form { display: flex; flex-direction: column; gap: 0.9rem; }
        .gc-row { display: flex; gap: 1rem; }
        .gc-row > * { flex: 1; }
        .gc-status { font-size: var(--sl-font-size-small); white-space: pre-wrap; }
        .gc-status[data-state="failed"], .gc-status[data-state="error"] { color: var(--sl-color-danger-600); }
        .gc-status[data-state="ready"] { color: var(--sl-color-success-700); }
      </style>
      <div class="gc-form">
        <sl-input name="url" type="url" label="${label('url')}" help-text="${help('url')}" placeholder="http://localhost:8070" disabled></sl-input>
        <sl-input name="hf_space" label="${label('hf_space')}" help-text="${help('hf_space')}" placeholder="owner/repo" disabled></sl-input>
        <div class="gc-row">
          <sl-input name="timeout" type="number" min="1" label="${label('timeout')}" disabled></sl-input>
          <sl-input name="extraction_timeout" type="number" min="1" label="${label('extraction_timeout')}" disabled></sl-input>
        </div>
        <sl-checkbox name="cache_disabled" help-text="${help('cache_disabled')}" disabled>${label('cache_disabled')}</sl-checkbox>
        <div class="gc-status" data-name="status" role="status"></div>
      </div>
      <sl-button slot="footer" data-name="close">${escapeHtml(t('plugin.grobid:config.close'))}</sl-button>
      <sl-button slot="footer" variant="primary" data-name="save" disabled>${escapeHtml(t('plugin.grobid:config.save'))}</sl-button>
    `;
    document.body.appendChild(dialog);
    /** @param {string} name @returns {any} */
    const field = name => dialog.querySelector(`[name="${name}"]`);
    const status = /** @type {HTMLElement} */ (dialog.querySelector('[data-name="status"]'));
    const saveButton = /** @type {any} */ (dialog.querySelector('[data-name="save"]'));
    /**
     * @param {string} message
     * @param {string} [state] - `ready`, `failed` or `error` color the message
     */
    const showStatus = (message, state = '') => {
      status.textContent = message;
      status.dataset.state = state;
    };
    /** @param {boolean} enabled */
    const setEnabled = enabled => {
      for (const setting of SETTINGS) field(setting.name).disabled = !enabled;
      saveButton.disabled = !enabled;
    };
    /** @returns {GrobidSettingValues} */
    const formValues = () => {
      /** @type {GrobidSettingValues} */
      const values = {};
      for (const setting of SETTINGS) {
        const input = field(setting.name);
        if (setting.type === 'boolean') values[setting.name] = Boolean(input.checked);
        else if (setting.type === 'number') values[setting.name] = input.value === '' ? NaN : Number(input.value);
        else values[setting.name] = String(input.value).trim();
      }
      return values;
    };
    /** @type {GrobidSettingValues} */
    let saved = { ...DEFAULTS };

    const save = async () => {
      const values = formValues();
      const errors = validateSettings(values);
      if (errors.length > 0) {
        showStatus(errors.join('\n'), 'error');
        return;
      }
      setEnabled(false);
      const urlChanged = values.url !== saved.url;
      try {
        showStatus(t('plugin.grobid:config.status.saving'));
        await this.saveSettings(changedSettings(saved, values));
        saved = values;
      } catch (err) {
        showStatus(t('plugin.grobid:config.status.save_failed', { error: String(/** @type {Error} */ (err)?.message ?? err) }), 'error');
        setEnabled(true);
        return;
      }
      showStatus(t('plugin.grobid:config.status.checking'));
      try {
        const connection = await this.checkConnection();
        const reload = urlChanged && connection.state === 'ready' ? `\n${t('plugin.grobid:config.status.reload')}` : '';
        showStatus(connection.message + reload, connection.state);
      } catch (err) {
        showStatus(t('plugin.grobid:config.status.check_error', { error: String(/** @type {Error} */ (err)?.message ?? err) }), 'error');
      }
      setEnabled(true);
    };

    dialog.querySelector('[data-name="close"]')?.addEventListener('click', () => dialog.hide());
    saveButton.addEventListener('click', () => { save(); });
    dialog.addEventListener('sl-after-hide', event => {
      if (event.target === dialog) dialog.remove();
    });
    await Promise.all(['sl-dialog', 'sl-input', 'sl-checkbox', 'sl-button'].map(tag => customElements.whenDefined(tag)));
    dialog.show();
    showStatus(t('plugin.grobid:config.status.loading'));
    try {
      saved = await this.loadSettings();
    } catch (err) {
      showStatus(t('plugin.grobid:config.status.load_failed', { error: String(/** @type {Error} */ (err)?.message ?? err) }), 'error');
      return;
    }
    for (const setting of SETTINGS) {
      const input = field(setting.name);
      if (setting.type === 'boolean') input.checked = Boolean(saved[setting.name]);
      else input.value = String(saved[setting.name]);
    }
    showStatus('');
    setEnabled(true);
  }
}
