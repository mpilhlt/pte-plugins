/**
 * Unit tests for the WebDAV sync frontend extension.
 *
 * @testCovers plugins/webdav-sync/src/pte_plugin_webdav_sync/extensions/webdav-sync.js
 */

import { describe, it } from 'node:test';
import assert from 'node:assert';
import { coreImport } from '../../../../../scripts/core.js';

const i18n = await coreImport('app/src/modules/i18n.js');

class FakeFrontendExtensionPlugin {
  constructor(context, config = {}) {
    this.context = context;
    this._config = config;
  }

  getDependency(name) {
    return { i18n }[name];
  }
}
global.FrontendExtensionPlugin = FakeFrontendExtensionPlugin;

const { default: WebdavSyncExtension, formatSummary } = await import('../extensions/webdav-sync.js');

describe('WebDAV sync extension', () => {
  it('summarizes a sync result', () => {
    assert.strictEqual(formatSummary({ uploaded: 2, conflicts: 1 }, i18n.t), 'Sync done — ↑2 conflicts:1');
    assert.strictEqual(formatSummary({}, i18n.t), 'Sync done — no changes');
  });

  it('translates sync messages sent as JSON and shows plain text as it is', () => {
    const ext = new WebdavSyncExtension({});
    const message = { code: 'plugin.webdav-sync:files.uploading', params: { count: 3 }, message: 'English text of the server' };
    assert.strictEqual(ext._messageText(JSON.stringify(message)), 'Uploading 3 files...');
    assert.strictEqual(ext._messageText('↑ a.xml'), '↑ a.xml');
    assert.strictEqual(ext._messageText('{not json'), '{not json');
  });
});
