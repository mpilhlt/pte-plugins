import { execFileSync } from 'node:child_process';
import { CommitParser } from 'conventional-commits-parser';
import angularPreset from 'conventional-changelog-angular';
import * as commitAnalyzer from '@semantic-release/commit-analyzer';
import * as releaseNotesGenerator from '@semantic-release/release-notes-generator';

// Same parserOpts @semantic-release/commit-analyzer and @semantic-release/release-notes-generator
// use internally when configured with `preset: 'angular'` (see release.config.js), so a commit
// the real analyzer can read is never invisible to this filter for reasons unrelated to scope.
const parser = new CommitParser(angularPreset().parser);

/**
 * The scope of commits that release every plugin whose files they change, instead of the plugins
 * named in the scope: translations proposed by the translations plugin touch the catalogs of many
 * plugins at once (`feat(i18n): add Spanish translation (draft)`).
 */
export const PATH_SCOPE = 'i18n';

/**
 * The files a commit changed, from git.
 * @param {string} hash
 * @param {string} [cwd]
 * @returns {string[]}
 */
export function changedFiles(hash, cwd) {
  const out = execFileSync('git', ['diff-tree', '--no-commit-id', '--name-only', '-r', '--root', hash], { cwd, encoding: 'utf8' });
  return out.split('\n').filter(Boolean);
}

/**
 * The commits that count for the plugin: their scope is the plugin id, or a comma-separated list
 * of plugin ids that includes it (e.g. `feat(grobid,annotation-review): ...`), or their scope is
 * `i18n` (PATH_SCOPE) and they change files under the plugin's directory.
 * @param {{message: string, hash?: string}[]} commits
 * @param {string} pluginId
 * @param {{pluginPath?: string, filesOf?: (hash: string) => string[]}} [options] - without
 *   pluginPath, `i18n` commits count for no plugin
 */
export function filterByScope(commits, pluginId, { pluginPath, filesOf = changedFiles } = {}) {
  const prefix = pluginPath ? `${pluginPath.replace(/\/+$/, '')}/` : null;
  return commits.filter((commit) => {
    const scope = parser.parse(commit.message).scope;
    if (!scope) return false;
    const ids = scope.split(',').map((id) => id.trim());
    if (ids.includes(pluginId)) return true;
    if (!prefix || !commit.hash || !ids.includes(PATH_SCOPE)) return false;
    return filesOf(commit.hash).some((file) => file.startsWith(prefix));
  });
}

function requirePluginId() {
  const pluginId = process.env.PLUGIN_ID;
  if (!pluginId) throw new Error('PLUGIN_ID environment variable is required');
  return pluginId;
}

export async function analyzeCommits(pluginConfig, context) {
  const commits = filterByScope(context.commits, requirePluginId(), { pluginPath: process.env.PLUGIN_PATH, filesOf: (hash) => changedFiles(hash, context.cwd) });
  return commitAnalyzer.analyzeCommits(pluginConfig, { ...context, commits });
}

export async function generateNotes(pluginConfig, context) {
  const commits = filterByScope(context.commits, requirePluginId(), { pluginPath: process.env.PLUGIN_PATH, filesOf: (hash) => changedFiles(hash, context.cwd) });
  return releaseNotesGenerator.generateNotes(pluginConfig, { ...context, commits });
}
