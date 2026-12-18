/**
 * @file Enhancement: Insert page breaks into a GROBID segmentation document
 *
 * Sends the document to the GROBID plugin, which inserts `<pb n="…"/>` before the first word of
 * every PDF page, from the cached feature file of the document's extraction. Page starts that
 * already have a `<pb/>` nearby are left alone, so the enhancement can run again.
 */

/**
 * Human-readable name for the enhancement
 */
export const name = "Insert page breaks";

/**
 * Description shown in the UI
 */
export const description = "Marks the start of every PDF page with <pb n=\"…\"/>, from the GROBID feature file of the document's extraction. Pages that already have a <pb/> nearby are left alone.";

/**
 * Only segmentation documents have a page layout
 */
export const variants = ["grobid.training.segmentation"];

/** Prefix of the catalog keys of the errors (namespace of the grobid plugin) */
const ERRORS = "plugin.grobid:enhancements.insert-page-breaks.errors.";

/**
 * An error that the wizard shows in the interface language: the English text, the catalog key
 * (`code`) and its parameters (see the tei_wizard README of the editor).
 *
 * @param {string} key - Key below `enhancements.insert-page-breaks.errors`
 * @param {string} message - The English text
 * @param {Record<string, string|number>} [params] - Placeholder values of the message
 * @returns {Error}
 */
function userError(key, message, params = {}) {
  return Object.assign(new Error(message), { code: ERRORS + key, params });
}

/**
 * Inserts the page breaks on the server and returns the resulting document.
 *
 * @param {Document} xmlDoc - The XML DOM Document object
 * @param {{xml: string|null, sessionId: string|null}} currentState - The current application state
 * @returns {Promise<Document>} - The document with page breaks
 */
export async function execute(xmlDoc, currentState) {
  if (!(xmlDoc instanceof Document)) {
    throw new Error(`Invalid parameter: Expected document, got ${xmlDoc}`);
  }
  if (!currentState.xml) {
    throw userError("no_document", "No XML document is currently open");
  }
  const xml = new XMLSerializer().serializeToString(xmlDoc);
  const response = await fetch(`/api/plugins/grobid/insert-page-breaks`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Session-ID": currentState.sessionId ?? "" },
    body: JSON.stringify({ stable_id: currentState.xml, xml })
  });
  if (!response.ok) {
    const detail = await response.text();
    throw userError("failed", `Inserting page breaks failed (${response.status}): ${detail}`, { status: response.status, detail });
  }
  const result = await response.json();
  if (result.status === "not_segmentation" || result.status === "no_feature_file") {
    throw userError(result.status, result.message);
  }
  if (result.status !== "ok") {
    throw new Error(result.message);
  }
  if (result.inserted === 0) {
    throw userError("nothing_to_insert", "Every page already has a page break.");
  }
  const doc = new DOMParser().parseFromString(result.xml, "application/xml");
  if (doc.getElementsByTagName("parsererror").length > 0) {
    throw userError("unparsable", "The document with page breaks could not be parsed");
  }
  return doc;
}
