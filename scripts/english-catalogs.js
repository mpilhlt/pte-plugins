/**
 * Loads the English catalogs into the editor's i18n module (`app/src/modules/i18n.js` of the
 * checkout at PTE_ROOT), so that `t()` returns English messages in the JavaScript unit tests
 * instead of keys: those of the editor (its `tests/lib/english-catalogs.js`) and those of the
 * plugins of this repository (`plugins/<name>/src/<package>/locales/en.json`, namespace
 * `plugin.<id>`).
 *
 * `npm test` preloads this module with `--import`. Tests that give an extension the i18n module
 * import the same module: `coreImport('app/src/modules/i18n.js')`.
 */

import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { coreImport } from './core.js';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');

await coreImport('tests/lib/english-catalogs.js');
const { findPluginDirs, collectPluginCatalogs } = await coreImport('scripts/build/check-i18n.js');
const { addCatalog, FALLBACK_LOCALE } = await coreImport('app/src/modules/i18n.js');

const catalogs = collectPluginCatalogs(findPluginDirs(join(repoRoot, 'plugins')), repoRoot);
addCatalog(FALLBACK_LOCALE, catalogs.get(FALLBACK_LOCALE) ?? {});
