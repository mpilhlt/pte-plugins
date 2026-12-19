/**
 * Unit tests for the "Configure GROBID server" frontend extension.
 *
 * @testCovers plugins/grobid/src/pte_plugin_grobid/extensions/grobid-config.js
 */

import { describe, it } from 'node:test';
import assert from 'node:assert';
import { coreImport } from '../../../../../scripts/core.js';

class FakeFrontendExtensionPlugin {
  constructor(context, config = {}) {
    this.context = context;
    this._config = config;
    this._deps = {};
    this.state = {};
  }
  getDependency(name) {
    if (!(name in this._deps)) throw new Error(`no stub dependency registered for "${name}"`);
    return this._deps[name];
  }
}
global.FrontendExtensionPlugin = FakeFrontendExtensionPlugin;
global.document = { createElement: () => ({ dataset: {}, style: {}, addEventListener(type, fn) { this._click = fn; } }) };

const {
  setTranslator, default: GrobidConfigExtension, SETTINGS, DEFAULTS, settingValue, validateSettings, changedSettings, connectionStatus,
} = await import('../extensions/grobid-config.js');

// The messages in English (scripts/english-catalogs.js loads the catalogs)
const i18n = await coreImport('app/src/modules/i18n.js');
setTranslator(i18n.t);

const VALID = { url: 'http://localhost:8070', hf_space: '', timeout: 10, extraction_timeout: 300, cache_disabled: false };

describe('grobid-config helpers', () => {
  it('reads config values as the values of the settings', () => {
    assert.strictEqual(settingValue('string', 'http://x', ''), 'http://x');
    assert.strictEqual(settingValue('string', null, ''), '');
    assert.strictEqual(settingValue('number', '300', 1), 300);
    assert.strictEqual(settingValue('number', '', 10), 10);
    assert.strictEqual(settingValue('number', 'abc', 10), 10);
    assert.strictEqual(settingValue('boolean', 'true', false), true);
    assert.strictEqual(settingValue('boolean', 'false', true), false);
    assert.strictEqual(settingValue('boolean', true, false), true);
    assert.strictEqual(settingValue('boolean', undefined, false), false);
  });

  it('covers every plugin.grobid config key with a default', () => {
    assert.deepStrictEqual(SETTINGS.map(s => s.key), [
      'plugin.grobid.server.url', 'plugin.grobid.server.hf_space', 'plugin.grobid.server.timeout',
      'plugin.grobid.extraction.timeout', 'plugin.grobid.cache.disabled',
    ]);
    for (const setting of SETTINGS) assert.ok(setting.name in DEFAULTS, setting.name);
  });

  it('validates the values', () => {
    assert.deepStrictEqual(validateSettings(VALID), []);
    assert.deepStrictEqual(validateSettings({ ...VALID, url: '' }), []);
    assert.deepStrictEqual(validateSettings({ ...VALID, hf_space: 'owner/repo' }), []);
    assert.deepStrictEqual(validateSettings({ ...VALID, url: 'localhost:8070' }), ['The server URL must start with http:// or https://.']);
    assert.deepStrictEqual(validateSettings({ ...VALID, hf_space: 'repo' }), ['The Hugging Face Space must have the form owner/repo.']);
    assert.deepStrictEqual(validateSettings({ ...VALID, timeout: 0, extraction_timeout: NaN }), [
      'Health check timeout (seconds) must be a positive number.',
      'Extraction timeout (seconds) must be a positive number.',
    ]);
  });

  it('lists only the changed settings', () => {
    assert.deepStrictEqual(changedSettings(VALID, { ...VALID }), []);
    assert.deepStrictEqual(changedSettings(VALID, { ...VALID, url: 'https://grobid.example.org', cache_disabled: true }), [
      { key: 'plugin.grobid.server.url', value: 'https://grobid.example.org' },
      { key: 'plugin.grobid.cache.disabled', value: true },
    ]);
  });

  it('summarizes the diagnostics', () => {
    const environment = { check: 'environment', status: 'ok', detail: { grobid_url: 'http://localhost:8070' } };
    assert.strictEqual(connectionStatus([
      { check: 'environment', status: 'ok', detail: { grobid_url: null } },
      { check: 'grobid_url_configured', status: 'fail', detail: 'GROBID_SERVER_URL is not set' },
    ]).state, 'no_url');

    const ready = connectionStatus([environment, { check: 'grobid_health', status: 'ok', detail: { status_code: 200, elapsed_ms: 42 } }]);
    assert.strictEqual(ready.state, 'ready');
    assert.strictEqual(ready.message, 'Saved. The GROBID server at http://localhost:8070 is ready (answered in 42 ms).');

    // the first failed check names the problem; a failed internet check alone does not
    const dns = connectionStatus([
      environment,
      { check: 'dns_resolution:localhost', status: 'fail', detail: 'Name or service not known' },
      { check: 'internet_access:1.1.1.1', status: 'fail', detail: 'timeout' },
      { check: 'grobid_health', status: 'fail', detail: 'Connection refused' },
    ]);
    assert.strictEqual(dns.state, 'failed');
    assert.strictEqual(dns.message, 'Saved, but the GROBID server at http://localhost:8070 cannot be reached (dns_resolution:localhost): Name or service not known');

    const unhealthy = connectionStatus([environment, { check: 'grobid_health', status: 'ok', detail: { status_code: 503, elapsed_ms: 5 } }]);
    assert.strictEqual(unhealthy.state, 'failed');
    assert.match(unhealthy.message, /\(grobid_health\): HTTP 503$/);
  });
});

describe('GrobidConfigExtension', () => {
  /**
   * @param {string[]} roles
   * @param {Record<string, unknown>} [config] - Stored config values
   */
  function makeExtension(roles, config = {}) {
    const ext = new GrobidConfigExtension({});
    const added = [];
    const saved = [];
    ext._deps = {
      i18n: { t: i18n.t },
      tools: { addMenuItems: (items, section, options) => added.push({ items, section, options }) },
      'acl-utils': { userHasRole: (user, allowed) => user.roles.some(r => allowed.includes(r)) },
      client: {
        apiClient: {
          configGet: async key => {
            if (!(key in config)) throw Object.assign(new Error('not found'), { statusCode: 404 });
            return config[key];
          },
          configSet: async body => { saved.push(body); },
        },
      },
    };
    ext.state = { user: { username: 'u', roles } };
    return { ext, added, saved };
  }

  it('adds the menu item to the GROBID section, visible to administrators only', async () => {
    const { ext, added } = makeExtension(['admin']);
    await ext.start();
    assert.strictEqual(added.length, 1);
    assert.strictEqual(added[0].section, 'grobid');
    assert.match(added[0].items[0].innerHTML, /<sl-icon slot="prefix" name="gear"><\/sl-icon>Configure GROBID server$/);
    assert.strictEqual(added[0].items[0].style.display, '');

    ext.state = { user: { username: 'r', roles: ['reviewer'] } };
    await ext.onUserChange();
    assert.strictEqual(added[0].items[0].style.display, 'none');

    ext.state = { user: null };
    await ext.onUserChange();
    assert.strictEqual(added[0].items[0].style.display, 'none');
  });

  it('loads the settings with defaults for missing keys and saves the changes', async () => {
    const { ext, saved } = makeExtension(['admin'], {
      'plugin.grobid.server.url': 'http://grobid:8070',
      'plugin.grobid.server.timeout': '20',
      'plugin.grobid.cache.disabled': 'true',
    });
    const values = await ext.loadSettings();
    assert.deepStrictEqual(values, { url: 'http://grobid:8070', hf_space: '', timeout: 20, extraction_timeout: 300, cache_disabled: true });

    await ext.saveSettings(changedSettings(values, { ...values, url: '' }));
    assert.deepStrictEqual(saved, [{ key: 'plugin.grobid.server.url', value: '' }]);
  });
});
