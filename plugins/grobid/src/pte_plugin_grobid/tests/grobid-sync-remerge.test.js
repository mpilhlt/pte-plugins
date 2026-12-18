/**
 * Unit tests for the grobid-sync frontend extension merging its diagnostics in again after another
 * source replaced the diagnostic set (e.g. the well-formedness check after a document is loaded).
 *
 * @testCovers plugins/grobid/src/pte_plugin_grobid/extensions/grobid-sync.js
 */

import { describe, it, beforeEach } from 'node:test';
import assert from 'node:assert';
import { coreImport } from '../../../../../scripts/core.js';

const i18n = await coreImport('app/src/modules/i18n.js');

/** @type {Record<string, object>} */
let dependencies = {};

// Stub the browser-only base class before the dynamic import below.
/** Feature tokens the stubbed route returns */
let featureTokens = ['Hello', 'world'];

global.FrontendExtensionPlugin = class {
  async install() {}
  /** @param {string} name */
  getDependency(name) { return dependencies[name]; }
  async callPluginApi() {
    return { status: 'ok', tokens: featureTokens, line_based: false, page_starts: [] };
  }
};

const { default: GrobidSyncExtension, SOURCE } = await import('../extensions/grobid-sync.js');

const XML_IN_SYNC = '<TEI><text><body>Hello world</body></text></TEI>';
const XML_OUT_OF_SYNC = '<TEI><text><body>Hello there</body></text></TEI>';

/** Waits for the timers the extension schedules. */
const tick = () => new Promise(resolve => setTimeout(resolve, 5));

/**
 * Sets up the extension with a fake XML editor and lint-utils showing `xml`.
 * @param {string} xml
 */
async function setup(xml) {
  const doc = { toString: () => xml, sliceString: (/** @type {number} */ from, /** @type {number} */ to) => xml.slice(from, to) };
  const view = { state: { doc, diagnostics: /** @type {object[]} */ ([]) } };
  /** @type {Array<(update: object) => void>} */
  const updateListeners = [];
  /** @type {Array<(dismissed: object[]) => void>} */
  const dismissListeners = [];
  /** @type {object[][]} */
  const merges = [];
  /** @type {(view: object) => object[]} */
  let lint = () => [];
  dependencies = {
    i18n,
    xmleditor: {
      /** @param {(view: object) => object[]} fn */
      registerLintSource: fn => { lint = fn; },
      refreshLinting() {},
      getView: () => view,
      /** @param {(update: object) => void} fn */
      addUpdateListener: fn => updateListeners.push(fn),
    },
    'lint-utils': {
      /** @param {{replaces: boolean}} update */
      replacesDiagnostics: update => update.replaces,
      /** @param {{diagnostics: object[]}} state */
      collectDiagnostics: state => state.diagnostics,
      /** @param {(dismissed: object[]) => void} fn */
      addDismissListener: fn => dismissListeners.push(fn),
      /**
       * @param {object} _view
       * @param {string} source
       * @param {object[]} own
       */
      applyMergedDiagnostics: (_view, source, own) => {
        assert.strictEqual(source, SOURCE);
        merges.push(own);
      },
    },
  };
  const extension = new GrobidSyncExtension({});
  await extension.install({ xml: 'stable-1' });
  /** @param {object[]} diagnostics */
  const replaceDiagnostics = diagnostics => {
    view.state.diagnostics = diagnostics;
    for (const fn of updateListeners) fn({ docChanged: false, replaces: true, state: view.state });
  };
  /** @param {object[]} dismissed */
  const dismiss = dismissed => {
    replaceDiagnostics([]);
    for (const fn of dismissListeners) fn(dismissed);
  };
  const edit = () => { for (const fn of updateListeners) fn({ docChanged: true, replaces: true, state: view.state }); };
  return { merges, replaceDiagnostics, dismiss, edit, extension, lintNow: () => lint(view) };
}

describe('grobid-sync diagnostics after a replacement of the diagnostic set', () => {
  beforeEach(() => { dependencies = {}; featureTokens = ['Hello', 'world']; });

  it('merges its diagnostics in again when another source removed them', async () => {
    const { merges, replaceDiagnostics } = await setup(XML_OUT_OF_SYNC);
    replaceDiagnostics([]);
    await tick();
    assert.strictEqual(merges.length, 1);
    assert.ok(merges[0].length > 0);
    assert.ok(merges[0].every(d => d.source === SOURCE));
  });

  it('does not merge when its diagnostics are still there', async () => {
    const { merges, replaceDiagnostics } = await setup(XML_OUT_OF_SYNC);
    replaceDiagnostics([{ from: 0, to: 1, message: 'x', source: SOURCE }]);
    await tick();
    assert.strictEqual(merges.length, 0);
  });

  it('merges nothing for a document in sync', async () => {
    const { merges, replaceDiagnostics } = await setup(XML_IN_SYNC);
    replaceDiagnostics([]);
    await tick();
    assert.deepStrictEqual(merges, [[]]);
  });

  it('leaves out dismissed diagnostics across edits and lint runs until another document is loaded', async () => {
    const { merges, replaceDiagnostics, dismiss, edit, extension, lintNow } = await setup(XML_OUT_OF_SYNC);
    replaceDiagnostics([]);
    await tick();
    const [first] = merges[0];
    /** @param {object[]} list */
    const has = list => list.some(d => d.from === first.from && d.message === first.message);
    dismiss([first]);
    await tick();
    assert.ok(!has(merges[1]));
    // an edit elsewhere (e.g. applying another fix) and the lint run after it
    edit();
    assert.ok(!has(lintNow()));
    replaceDiagnostics([]);
    await tick();
    assert.ok(!has(merges[2]));
    // another document
    await extension.onXmlChange('stable-2');
    assert.ok(has(lintNow()));
  });

  it('fetches the feature tokens again when the same document is loaded again', async () => {
    // "Reload feature file" replaces the feature file and reloads the document with the same ids
    const { extension, lintNow } = await setup(XML_OUT_OF_SYNC);
    assert.ok(lintNow().length > 0);
    featureTokens = ['Hello', 'there'];
    await extension.onXmlChange(null);
    await extension.onXmlChange('stable-1');
    assert.deepStrictEqual(lintNow(), []);
  });

  it('matches typographic quotes of the document with the ASCII quotes of the feature file', async () => {
    featureTokens = ['"', 'das', '"', 'fähige', '"', ',', "'", 's'];
    const { lintNow } = await setup('<TEI><text><body>„das“ fähige”, ‚s</body></text></TEI>');
    assert.deepStrictEqual(lintNow(), []);
  });
});
