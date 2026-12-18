/**
 * The errors of the "Insert page breaks" enhancement carry a catalog key (`code`) and its
 * parameters, which the TEI wizard shows in the interface language.
 */
import { test, beforeEach, afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const catalog = JSON.parse(readFileSync(new URL('../locales/en.json', import.meta.url), 'utf8'))
const errors = catalog.enhancements['insert-page-breaks'].errors

/** @type {Record<string, unknown>} */
const saved = {}

beforeEach(() => {
  for (const name of ['Document', 'XMLSerializer', 'fetch']) saved[name] = globalThis[name]
  globalThis.Document = class {}
  globalThis.XMLSerializer = class { serializeToString () { return '<TEI/>' } }
})

afterEach(() => {
  for (const [name, value] of Object.entries(saved)) globalThis[name] = value
})

const { execute } = await import('../enhancements/insert-page-breaks.js')

/**
 * @param {string} key
 * @returns {(error: any) => boolean}
 */
const withCode = key => error => {
  assert.equal(error.code, `plugin.grobid:enhancements.insert-page-breaks.errors.${key}`)
  assert.ok(errors[key], `no English message for ${key}`)
  return true
}

test('no open document', async () => {
  await assert.rejects(execute(new Document(), { xml: null, sessionId: null }), withCode('no_document'))
})

test('not a segmentation document: the status of the server is the key', async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ status: 'not_segmentation', message: 'Page breaks are only inserted into GROBID segmentation documents.' }) })
  await assert.rejects(execute(new Document(), { xml: 'x', sessionId: 's' }), error => {
    withCode('not_segmentation')(error)
    assert.equal(error.message, errors.not_segmentation)
    return true
  })
})

test('every page has a page break', async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ status: 'ok', inserted: 0, xml: '<TEI/>' }) })
  await assert.rejects(execute(new Document(), { xml: 'x', sessionId: 's' }), withCode('nothing_to_insert'))
})

test('a failed request gives the status and the detail as parameters', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 502, text: async () => 'Bad gateway' })
  await assert.rejects(execute(new Document(), { xml: 'x', sessionId: 's' }), error => {
    withCode('failed')(error)
    assert.deepEqual(error.params, { status: 502, detail: 'Bad gateway' })
    return true
  })
})
