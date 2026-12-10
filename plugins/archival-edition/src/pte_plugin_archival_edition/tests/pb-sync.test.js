// Tests the Autosearch fallback extension (npm test in the repository root)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { JSDOM } from 'jsdom';

const here = path.dirname(fileURLToPath(import.meta.url));

const dom = new JSDOM('');
globalThis.Node = dom.window.Node;
globalThis.FrontendExtensionPlugin = class {};
const source = readFileSync(path.join(here, '../extensions/pb-sync.js'), 'utf8').replace('export default class', 'globalThis.Ext = class');
new Function(source)();
const { pageForNode } = globalThis.Ext;

const xml = readFileSync(path.join(here, '../../../examples/sample-letter.tei.xml'), 'utf8');
const doc = new dom.window.DOMParser().parseFromString(xml, 'application/xml');
const TEI = 'http://www.tei-c.org/ns/1.0';
const first = (name) => doc.getElementsByTagNameNS(TEI, name)[0];

test('content on the first photograph is on the first page', () => {
  assert.equal(pageForNode(first('salute'), 2), 1);
});

test('content after the second <pb/> is on the second photograph', () => {
  const closer = first('closer');
  assert.equal(pageForNode(closer, 2), 2);
});

test('a <pb/> maps to its own photograph', () => {
  const pbs = doc.getElementsByTagNameNS(TEI, 'pb');
  assert.equal(pageForNode(pbs[0], 2), 1);
  assert.equal(pageForNode(pbs[1], 2), 2);
});

test('a page outside the PDF is rejected', () => {
  assert.equal(pageForNode(first('closer'), 1), null);
});

test('pages counted by the "form-pages" label come before the photographs', () => {
  const withForm = new dom.window.DOMParser().parseFromString(xml.replace('<label type="variant-id">', '<label type="form-pages">6</label><label type="variant-id">'), 'application/xml');
  const closer = withForm.getElementsByTagNameNS(TEI, 'closer')[0];
  assert.equal(pageForNode(closer, 8), 8);
  assert.equal(pageForNode(withForm.getElementsByTagNameNS(TEI, 'salute')[0], 8), 7);
});

test('other documents are ignored', () => {
  const other = new dom.window.DOMParser().parseFromString('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><pb/><p/></text></TEI>', 'application/xml');
  assert.equal(pageForNode(other.getElementsByTagNameNS(TEI, 'p')[0], 9), null);
});
