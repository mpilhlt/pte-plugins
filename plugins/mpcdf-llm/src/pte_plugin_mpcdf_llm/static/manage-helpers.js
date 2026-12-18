/**
 * @file Pure helpers of the MPCDF LLM admin dialog (manage.html). No DOM access.
 *
 * Errors for users are {@link CodedError}s: the English text is the message, `code` and `params`
 * name the message of the plugin's catalog, which the page shows in the user's language.
 */

/** An error for users with the key of its message in the plugin's catalog. */
export class CodedError extends Error {
  /**
   * @param {string} key - Key under `errors` in the namespace `plugin.mpcdf-llm`
   * @param {string} message - The English message
   * @param {Record<string, string|number>} [params] - Values of the message's placeholders
   */
  constructor(key, message, params = {}) {
    super(message);
    this.code = `plugin.mpcdf-llm:errors.${key}`;
    this.params = params;
  }
}

/**
 * @typedef {object} SseFrame
 * @property {string} event
 * @property {any} data - Parsed JSON, or null when the data was not JSON
 */

/**
 * Split SSE text into complete frames. Call it with each decoded chunk and the `rest` it returned
 * last time, so frames that span chunk boundaries are reassembled.
 * @param {string} rest
 * @param {string} chunk
 * @returns {{frames: SseFrame[], rest: string}}
 */
export function parseSseChunk(rest, chunk) {
  const buffer = (rest + chunk).replace(/\r\n/g, '\n').replace(/\r(?!$)/g, '\n');
  const parts = buffer.split('\n\n');
  const remainder = parts.pop() ?? '';
  /** @type {SseFrame[]} */
  const frames = [];
  for (const part of parts) {
    let event = 'message';
    const data = [];
    for (const line of part.split('\n')) {
      if (!line || line.startsWith(':')) continue;
      const idx = line.indexOf(':');
      const field = idx < 0 ? line : line.slice(0, idx);
      const value = idx < 0 ? '' : line.slice(idx + 1).replace(/^ /, '');
      if (field === 'event') event = value;
      else if (field === 'data') data.push(value);
    }
    if (!data.length) continue;
    let parsed = null;
    try {
      parsed = JSON.parse(data.join('\n'));
    } catch {
      parsed = null;
    }
    frames.push({ event, data: parsed });
  }
  return { frames, rest: remainder };
}

/**
 * Convert "HH:MM" to an ISO datetime (UTC): today, or tomorrow when the time has passed.
 * @param {string} value
 * @param {Date} [now]
 * @returns {string|null} null for empty input
 */
export function untilToIso(value, now = new Date()) {
  const text = (value || '').trim();
  if (!text) return null;
  const m = /^(\d{1,2}):(\d{2})$/.exec(text);
  if (!m || Number(m[1]) > 23 || Number(m[2]) > 59) throw new CodedError('time_format', 'Time must be HH:MM');
  const target = new Date(now.getFullYear(), now.getMonth(), now.getDate(), Number(m[1]), Number(m[2]));
  if (target.getTime() <= now.getTime()) target.setDate(target.getDate() + 1);
  return target.toISOString();
}

/**
 * One-line text for a start/status frame. Never includes the `result` (it holds the API key).
 * @param {SseFrame} frame
 * @param {(phase: string) => string} [phaseLabel] - Label of a phase (default: the phase itself)
 * @returns {string}
 */
export function describeFrame(frame, phaseLabel = String) {
  const d = frame.data || {};
  const phase = phaseLabel(String(d.phase || frame.event));
  const parts = [d.preset ? `${d.preset}: ${phase}` : phase];
  if (typeof d.progress === 'number') parts.push(`${Math.round(d.progress * 100)}%`);
  if (d.message) parts.push(String(d.message));
  return parts.join(' - ');
}

/**
 * Field errors of a 422 body: `{errors: {field: msg}}` or `{errors: [{loc, msg}]}`.
 * @param {any} body
 * @returns {Object<string, string>}
 */
export function fieldErrors(body) {
  const errors = body && body.errors;
  /** @type {Object<string, string>} */
  const out = {};
  if (Array.isArray(errors)) {
    for (const e of errors) {
      const loc = (Array.isArray(e.loc) ? e.loc : []).filter((x) => x !== 'body');
      const field = loc.length ? String(loc[0]) : '';
      if (field && !(field in out)) out[field] = String(e.msg);
    }
  } else if (errors && typeof errors === 'object') {
    for (const [k, v] of Object.entries(errors)) out[k] = String(v);
  }
  return out;
}

/**
 * ISO 8601 duration (as pydantic serializes timedeltas) to whole minutes.
 * @param {string} iso
 * @returns {number}
 */
export function parseDuration(iso) {
  const m = /^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$/.exec(String(iso));
  if (!m) return NaN;
  return Number(m[1] || 0) * 1440 + Number(m[2] || 0) * 60 + Number(m[3] || 0) + Math.floor(Number(m[4] || 0) / 60);
}

/** @param {number} minutes @returns {string} ISO 8601 duration */
export function toIsoDuration(minutes) {
  return `PT${Math.round(minutes)}M`;
}

/** @param {number} minutes @returns {string} "HH:MM" */
export function formatDuration(minutes) {
  const h = Math.floor(minutes / 60);
  const mm = minutes % 60;
  return `${String(h).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}

/**
 * @typedef {object} TimeLeftTexts
 * @property {() => string} expired
 * @property {(hours: number, minutes: string) => string} hours - Hours and minutes (two digits)
 * @property {(minutes: number) => string} minutes
 */

/** @type {TimeLeftTexts} */
const ENGLISH_TIME_LEFT = {
  expired: () => 'expired',
  hours: (hours, minutes) => `${hours} h ${minutes} min`,
  minutes: (minutes) => `${minutes} min`,
};

/**
 * @param {string|null|undefined} expiresAt
 * @param {Date} [now]
 * @param {TimeLeftTexts} [texts] - The texts in the user's language (default: English)
 * @returns {string}
 */
export function formatTimeLeft(expiresAt, now = new Date(), texts = ENGLISH_TIME_LEFT) {
  if (!expiresAt) return '-';
  const minutes = Math.floor((new Date(expiresAt).getTime() - now.getTime()) / 60000);
  if (!(minutes > 0)) return texts.expired();
  const h = Math.floor(minutes / 60);
  const mm = minutes % 60;
  return h ? texts.hours(h, String(mm).padStart(2, '0')) : texts.minutes(mm);
}

/** `format` value of a preset export file. */
export const PRESETS_EXPORT_FORMAT = 'mpcdf-llm-presets';

/**
 * @typedef {object} PresetLike
 * @property {string} name
 */

/**
 * @typedef {object} ImportPlan
 * @property {PresetLike[]} put - Presets to save
 * @property {string[]} remove - Names of existing presets to delete (only when replacing)
 * @property {string[]} skipped - Imported names left out because a preset of that name exists (only when merging)
 */

/**
 * The export file content for the given presets.
 * @param {PresetLike[]} presets
 * @param {Date} [now]
 * @returns {string} JSON text
 */
export function exportPresets(presets, now = new Date()) {
  return JSON.stringify(
    { format: PRESETS_EXPORT_FORMAT, version: 1, exported_at: now.toISOString(), presets },
    null,
    2,
  ) + '\n';
}

/**
 * Parse an export file. Accepts the export format or a bare array of presets.
 * @param {string} text
 * @returns {PresetLike[]}
 * @throws {CodedError} When the file is not a preset list, a preset has no name, or a name occurs twice
 */
export function parsePresetsImport(text) {
  let data;
  try {
    data = JSON.parse(text);
  } catch {
    throw new CodedError('import_not_json', 'The file is not valid JSON');
  }
  const list = Array.isArray(data) ? data : data && data.format === PRESETS_EXPORT_FORMAT ? data.presets : null;
  if (!Array.isArray(list)) throw new CodedError('import_not_export', 'The file is not an MPCDF LLM preset export');
  const seen = new Set();
  list.forEach((p, i) => {
    if (!p || typeof p !== 'object' || Array.isArray(p) || typeof p.name !== 'string' || !p.name.trim()) {
      throw new CodedError('import_no_name', `Preset ${i + 1} has no name`, { index: i + 1 });
    }
    if (seen.has(p.name)) throw new CodedError('import_duplicate', `The preset name "${p.name}" occurs more than once`, { name: p.name });
    seen.add(p.name);
  });
  return list;
}

/**
 * What an import does. "replace" saves all imported presets and deletes the existing ones that are
 * not in the file; "merge" saves only the imported presets whose name does not exist yet.
 * @param {PresetLike[]} existing
 * @param {PresetLike[]} incoming
 * @param {'replace'|'merge'} mode
 * @returns {ImportPlan}
 */
export function planImport(existing, incoming, mode) {
  const existingNames = new Set(existing.map((p) => p.name));
  if (mode === 'replace') {
    const incomingNames = new Set(incoming.map((p) => p.name));
    return { put: incoming, remove: [...existingNames].filter((n) => !incomingNames.has(n)), skipped: [] };
  }
  if (mode !== 'merge') throw new Error(`Unknown import mode: ${mode}`);
  return {
    put: incoming.filter((p) => !existingNames.has(p.name)),
    remove: [],
    skipped: incoming.filter((p) => existingNames.has(p.name)).map((p) => p.name),
  };
}

/**
 * A name for a copy of a preset that is not taken yet: `<name>-copy`, then `<name>-copy-2`, ...
 * @param {string} name
 * @param {string[]} taken
 * @returns {string}
 */
export function copyName(name, taken) {
  const used = new Set(taken);
  let candidate = `${name}-copy`;
  for (let i = 2; used.has(candidate); i++) candidate = `${name}-copy-${i}`;
  return candidate;
}
