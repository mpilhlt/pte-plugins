# GROBID Plugin

Integrates a [GROBID](https://github.com/kermitt2/grobid) server into the PDF-TEI Editor for extracting training data and full-text TEI from PDF files.

## Functionality

The plugin provides two complementary workflows:

**Training data extraction** — submits a PDF to GROBID's `/api/createTraining` endpoint, which returns a ZIP containing pre-segmented TEI files for each supported model (segmentation, header, citation, etc.). Each file is unpacked, normalized if necessary (see [Content normalization](#content-normalization) below), enriched with document metadata and a structured TEI header, and stored as a gold-standard annotation that can be reviewed and corrected in the editor.

**Full-text / reference extraction** — submits a PDF to GROBID's fulltext or references service endpoints and stores the result as a TEI document.

Extracted training data is cached per document, GROBID revision, flavor and PDF content so that subsequent extractions for the same document are served from cache without re-contacting the server (see [Cache](#cache-cachepy) below). Garbage collection removes the entries no training document refers to any more.

Reviewers can download a complete training package for a collection as a ZIP file that mirrors the `grobid-trainer/resources/dataset/` directory structure and can be dropped directly into that directory.

Reviewers can also import existing training data (PDFs, annotations and GROBID's raw feature files, named as GROBID's `createTraining` names them) from a ZIP file into a collection: the annotations become gold files (versions if a gold file exists) with the encodingDesc of an extraction, and the feature files are added to the extraction cache, so the sync check, the page breaks and the training download use them (`training_import.py`, `POST /api/plugins/grobid/import-training`). See [Importing training data](src/pte_plugin_grobid/docs/training-data.md#importing-training-data).

### User manual

The plugin adds two pages to the editor's user manual (`manual` in `pte-plugin.json`, see the editor's [Manual Pages](https://github.com/mpilhlt/pdf-tei-editor/blob/main/docs/code-assistant/backend-plugins.md#manual-pages)):

- [Extracting GROBID training data](src/pte_plugin_grobid/docs/training-data.md), in the Extraction Workflow: the variants and flavors in the extraction dialog, page breaks, Reload Feature File and downloading the training data of a collection.
- [How to use the LLM Reviewer with GROBID](src/pte_plugin_grobid/docs/llm-review-tutorial.md), under Tutorials and in the Review Workflow, when the LLM Reviewer (`annotation-review`) is active too. The screenshots in `docs/images/` were taken with the demo document of the editor (`docker/demo-data`).

### Page breaks in segmentation documents

Segmentation documents mark the start of every PDF page with `<pb n="…"/>` (`n`: the page number in the PDF, from 1), placed at the start of the page: before the zone that holds the first word of the page if the page starts with that zone, otherwise before that word inside its zone. The extractor inserts them from the page starts of GROBID's feature file, unless GROBID already put a `<pb/>` within three lines of a page start. GROBID's trainer ignores `<pb/>`, so the training data is unchanged. The pages of the unit review and the LLM review come from the `<pb/>` elements, so a document keeps its pages when the extraction cache is gone; the layout hints for the LLM still come from the feature file.

For documents extracted before, the TEI Wizard enhancement **Insert page breaks** adds the missing `<pb/>` elements from the cached feature file (fetch it with [Reload feature file](#reload-feature-file) if it is missing) and shows the result in the merge view. Running it again adds nothing to pages that have a `<pb/>`. When the feature file is cached, the sync-check lint warns about a `<pb/>` that is not near a page start and a `<pb/>` whose `n` is not its page number. Missing `<pb/>` elements get no warning.

The node navigation of the XML editor offers **Page (`<pb>`)** for segmentation documents: it moves from page to page, focus mode focuses the whole page (from its `<pb/>` to the next one), and the **Annotation auto-review** button of focus mode reviews that page.

In the XML editor's visual mode, `<lb/>` appears as a read-only badge in all GROBID training variants, and `<pb/>` in segmentation documents: they mark the layout of the PDF and cannot be edited there (`read_only` in `config/annotation_tags_scope.py`).

### Supported variants

| Variant ID | GROBID model path |
| --- | --- |
| `grobid.training.header` | `header` |
| `grobid.training.header.affiliation` | `affiliation-address` |
| `grobid.training.header.authors` | `name/header` |
| `grobid.training.header.date` | `date` |
| `grobid.training.segmentation` | `segmentation` |
| `grobid.training.references` | `citation` |
| `grobid.training.references.authors` | `name/citation` |
| `grobid.training.references.referenceSegmenter` | `reference-segmenter` |
| `grobid.training.table` | `table` |
| `grobid.training.figure` | `figure` |
| `grobid.service.fulltext` | `/api/processFulltextDocument` |
| `grobid.service.references` | `/api/processReferences` |

### Processing flavors

Flavors map to custom GROBID model variants. Supported values: `default`, `article/footnotes-refs`.

---

## Installation and configuration

### Prerequisites

A running GROBID instance accessible from the application server for extraction, training data downloads and reloading feature files. Without a configured URL the plugin stays active, so GROBID documents keep their annotation rules, schema and editor features, but the GROBID extractor is not offered and the server-dependent actions report that no server is configured.

### Environment variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `GROBID_SERVER_URL` | For extraction | — | Base URL of the GROBID server, e.g. `http://localhost:8070` |
| `GROBID_SERVER_TIMEOUT` | No | `10` | Timeout in seconds for health and version checks |
| `GROBID_HF_SPACE` | No | — | Hugging Face Space ID (`owner/repo`) hosting the GROBID server. Before each extraction the Space state is checked via the Hugging Face API; if it is sleeping or paused, extraction fails immediately with a link to start it. Auto-detected (best effort) for `*.hf.space` URLs when unset; set it explicitly if the Space name contains underscores or dots |
| `HF_TOKEN` | No | — | Hugging Face access token, needed for the Space check on private Spaces |
| `GROBID_EXTRACTION_TIMEOUT` | No | `300` | Timeout in seconds for extraction requests (PDF processing can be slow) |
| `GROBID_DISABLE_CACHE` | No | `false` | Set to `true` to always fetch fresh data from GROBID, bypassing the training data cache |

These map to the config keys `plugin.grobid.server.url`, `plugin.grobid.server.hf_space`, `plugin.grobid.server.timeout`, `plugin.grobid.extraction.timeout`, and `plugin.grobid.cache.disabled`. A non-empty config value overrides the environment variable. Administrators edit them in the dialog **Tools > GROBID > Configure GROBID server** (frontend extension `extensions/grobid-config.js`), which saves the changed values and then checks the connection with the diagnostics route (see [Diagnostics endpoint](#diagnostics-endpoint)); the server reads them on every use, so no restart is needed.

### Cache location

Raw GROBID output (the ZIP returned by `/api/createTraining`) is cached at:

```text
data/plugins/grobid/extractions/{doc_id}_{grobid_revision}_pdf-{pdf_hash}/
data/plugins/grobid/extractions/{doc_id}_{grobid_revision}_{flavor}_pdf-{pdf_hash}/   (non-default flavor)
data/plugins/grobid/extractions/{doc_id}_{grobid_revision}[_{flavor}]/               (documents without pdf-hash label)
```

The flavor is part of the key (via `cache.get_cache_key()`) because different flavors make GROBID emit different feature columns; without it, re-extracting or re-downloading a document under a different flavor than the one already cached would silently serve the wrong flavor's feature file (#480). The `default` flavor keeps the plain `{doc_id}_{grobid_revision}` key for backward compatibility with existing cache directories.

The PDF's content hash (SHA-256, the editor's file id of the PDF; the first 16 characters) is part of the key because text recognition replaces the PDF of a document while keeping its `doc_id`. Without it, an extraction after text recognition would be served the training data of the earlier PDF, and refreshing the entry would remove the feature file that the versions extracted from the earlier PDF need. Every training extraction records the full hash in the `pdf-hash` label of its `encodingDesc` extractor application (after `revision`), and everything that reads the cache for a stored document finds its entry from its labels (`cache.get_cache_zip()`): the layout of segmentation documents, the sync check and the training download. Documents extracted before the label was recorded use the entry without hash.

The training download pairs each gold file with the feature file of the PDF it was extracted from (`cache.package_lookups()`). The editor attaches every version to the PDF it was made from, and text recognition creates a new PDF of the document instead of changing one (pdf-tei-editor#944); the plugin finds the PDF of a gold file with `FileRepository.get_pdf_for_file()` (`pdf_source.get_source_pdf()`) and fetches its feature file from GROBID if it is not cached. A gold file whose `pdf-hash` differs from its PDF (text recognition changed the PDF in place, before pdf-tei-editor#924) only uses the cache, since the feature files of its PDF do not match its text; if the entry is gone, the file is left out and listed in `skipped-documents.txt`.

Garbage collection in the editor (GC task `plugin:grobid`, `cache_gc.py`) deletes only the entries that no training document refers to: the entry of every document with a `grobid.training.*` variant, found from the labels of its encodingDesc as above, is kept, also for soft-deleted documents, which can be restored. Entries of purged documents, of PDFs replaced without a remaining version, of earlier GROBID revisions after a reload, and of extractions that were never saved go; entries changed within the last hour are kept, so that an extraction whose document is not saved yet keeps its entry. The task supports dry runs. A deleted entry is computed again from the PDF when a document needs it.

The directory is created automatically. To force a fresh extraction for a document, delete its cache directory, set `GROBID_DISABLE_CACHE=true` to disable caching globally, or use the `force_refresh=true` query parameter on the download endpoint.

---

## Admin reference

### Diagnostics endpoint

`GET /api/plugins/grobid/diagnostics` — admin only. Runs layered connectivity checks and returns a JSON report useful for distinguishing between general network outages, DNS failures, TLS issues, and GROBID-specific problems.

**Authentication:** session ID via `X-Session-ID` header. Requires admin role.

**Checks performed (in order):**

| Check | What it tells you |
| --- | --- |
| `environment` | Python/platform info, configured GROBID URL, timeout, proxy env vars |
| `dns_resolution:<host>` | Whether the server's DNS resolver can reach the GROBID hostname |
| `tcp_connect:<host>:443` | Whether a TCP socket can reach port 443 (firewall / routing) |
| `tls_handshake:<host>:443` | Whether TLS completes (cert / SNI issues) |
| `internet_access:1.1.1.1` | Whether the server has general outbound HTTPS independent of the GROBID host |
| `grobid_health` | Full GROBID `/api/health` request using the configured timeout |

**Reading the results:**

- `dns_resolution` fails → DNS is broken on the server (no internet or missing resolver config)
- `tcp_connect` fails but DNS succeeds → routing or firewall blocks outbound HTTPS
- `tls_handshake` fails but TCP succeeds → TLS/SNI issue specific to that host
- `internet_access:1.1.1.1` succeeds but `grobid_health` fails → problem is specific to the GROBID host (overloaded, sleeping HF Space, etc.)
- Both `internet_access` and `grobid_health` fail → the server has no outbound internet

**Example (using `scripts/dev/debug-api.js`):**

```bash
# Local instance
node scripts/dev/debug-api.js GET /api/plugins/grobid/diagnostics

# Remote instance with separate credentials
node scripts/dev/debug-api.js --env-path .env.remote GET /api/plugins/grobid/diagnostics
```

### Cancel in-progress download

`POST /api/plugins/grobid/cancel/{progress_id}` — cancels a running training-package download that was started with progress tracking enabled.

### Reload feature file

Backend-plugin endpoint `reload_feature_file` (`GrobidPlugin.reload_feature_file`, category `grobid`, reviewer role required) — appears in the GROBID section of the Tools menu when a GROBID training TEI file is open.

(Re-deriving a document's annotation rules reference/schema PI is now the core, extractor-agnostic "Refresh document rules" action — see `fastapi_app/lib/doc_rules/rules_refresh.py` and `POST /api/v1/document-rules/refresh/{preview,execute}`. GROBID participates in it via `GrobidRulesProvider` in `annotation_rules.py`, registered in `GrobidPlugin.initialize()`.)

The training-data cache ([Cache](#cache-cachepy)) is keyed by `{doc_id}_{grobid_revision}` (plus the flavor and the PDF hash), where `grobid_revision` comes from GROBID's `/api/version`. If a custom model is retrained/swapped without that version string changing, the cache is never invalidated and the sync-check lint (see [Frontend extension](#frontend-extension-extensionsgrobid-syncjs)) keeps comparing against the stale feature file. The action is used in three cases: the feature file is missing from the cache (for example because the cache was cleared), the text layer of the PDF changed because text corrections were written into it page by page (see below), or a GROBID model was retrained or swapped.

The underlying operation re-fetches the training package from GROBID for the current document and overwrites the cache entry for the *current* revision and the PDF the document was made from — without re-running extraction, so the gold-standard `<text>` content and any human corrections are untouched. That PDF is the one the version is attached to (pdf-tei-editor#944), which need not be the document's most recent PDF. If the current GROBID revision differs from the one recorded in the TEI's `encodingDesc/revision` label, that label is patched in place (same stable_id, same file record, no new version) so future lookups resolve to the freshly cached data; a document without `pdf-hash` label gets the hash of its PDF the same way. The action is refused for a document whose `pdf-hash` differs from its PDF, which happens when text recognition changed the PDF in place (before pdf-tei-editor#924): the feature file of the PDF would not match its text, so the document has to be extracted again. The exception is a PDF made by writing text corrections page by page (`pending_text_correction_pages()` of its metadata is not empty, plugin API 1.11), which does not update the feature file: the reload then runs the corrected-PDF handler (`text_corrections.py`), which fetches the feature file of that PDF, sets the `revision` and `pdf-hash` labels, and refuses it if it matches fewer lines than the earlier one. The feature-tokens route reports no pending pages for a document whose `pdf-hash` is the hash of its PDF.

**Confirmation flow:** this is an infrequently-needed, easy-to-trigger-by-accident action, so it follows the [Preview-then-Execute pattern](../../../docs/code-assistant/backend-plugins.md#3-preview-then-execute-pattern-for-operations-requiring-confirmation) instead of running immediately:

1. `GrobidPlugin.reload_feature_file` (the menu action) only validates the reviewer role and the open document, then returns `outputUrl`/`executeUrl` pointing at the two routes below — nothing happens yet.
2. `GET /api/plugins/grobid/reload-feature-file/preview` renders a read-only confirmation page in the dialog's iframe: what the action does, the document/variant, the TEI's recorded revision label, and (if GROBID is reachable) the live server revision, so the reviewer can see up front whether the label would actually change.
3. Clicking **Execute** navigates the same iframe to `GET /api/plugins/grobid/reload-feature-file/execute`, which performs the actual reload and renders a result page. Closing the dialog (or navigating away) cancels the action — nothing is written until Execute is clicked.

All shared logic (precondition checks, the GROBID fetch/cache/patch, and HTML rendering) lives in `reload_feature_file.py`, used by both the routes and (for preconditions) indirectly by the trigger endpoint.

**Authorization:** the reviewer role alone does not imply edit access to any specific document - access control in this app is per-document/collection (owner-based and granular modes restrict editing to the file's owner even for reviewers; see [Access Control Pattern for Documents/Files](../../CLAUDE.md)). `resolve_reload_target()` therefore also calls `check_file_access(file_meta, user, "edit")` (`fastapi_app/lib/permissions/access_control.py`) before doing anything else, so both the preview and execute routes are blocked for a document the current user cannot edit, not just for non-reviewers. There is no equivalent frontend-side check: the backend-plugin menu is built once from the role-only plugin list (`GET /api/v1/plugins`), before any document is open, so it cannot know per-document permissions - the routes are the actual enforcement point.

The execute-result page includes the sandbox client script (`generate_sandbox_client_script()`) and calls `sandbox.notify(...)` and the new `PluginSandbox.reloadCurrentDocument()` method (`app/src/modules/backend-plugin-sandbox.js`) so the open document is reloaded from the server as soon as execution finishes, picking up the refreshed feature file without a manual reopen.

---

## Developer reference

### Extractor (`extractor.py`)

`GrobidTrainingExtractor` implements `BaseExtractor`. The `extract()` method:

1. Selects a handler based on `variant_id` prefix (`grobid.training.*` → `TrainingHandler`, `grobid.service.fulltext` → `FulltextHandler`, `grobid.service.references` → `ReferencesHandler`).
2. Checks the GROBID health endpoint before proceeding.
3. For training variants: checks the per-document cache, fetches from GROBID and caches on miss.
4. Applies content normalization (see below).
5. Enriches with a structured TEI header (document metadata, `encodingDesc` with model/flavor/variant-id labels, `revisionDesc`).
6. Returns the serialized TEI document.

### Content normalization

Some GROBID models (currently `header.affiliation`, `header.authors`, `header.date`) place their training content inside `<teiHeader>` rather than `<text>`. The editor's annotation tools operate on `<text>`, so the plugin relocates the content at extraction time and restores it at export time.

**On extraction (`normalize_grobid_content`):** children of the GROBID source element (e.g. `teiHeader`) are moved into the annotation target path (e.g. `text/front`), and the now-empty source element is removed.

**On download (`denormalize_grobid_content`):** the reverse operation — content is moved from the annotation path back into the GROBID path so the exported file matches the structure expected by the GROBID trainer. The app-generated `teiHeader` (containing document metadata) is removed and replaced with the reconstructed training `teiHeader`.

The mapping between GROBID path and annotation path is defined in `VARIANT_CONTENT_LOCATIONS` in `config.py`:

```python
"grobid.training.header.affiliation": {
    "grobid_path": "teiHeader",
    "annotation_path": "text/front",
},
```

Variants not listed in this mapping are passed through unchanged.

### Download route (`routes.py`)

`GET /api/plugins/grobid/download` — reviewer role required. Streams a ZIP file containing training data for all documents in a collection that have at least one gold-standard TEI file.

For each document the route:

1. Reads all gold-standard TEI files whose `variant` starts with `grobid.training.`.
2. Determines the document's flavor from the `encodingDesc/appInfo/application[@type='extractor']/label[@type='flavor']` label of its gold TEI (falling back to the `flavor` query parameter only when the TEI has no such label) - **not** from the query parameter alone. This matters because the raw feature file's column count depends on the flavor GROBID was actually invoked with; using the wrong flavor here would silently fetch/cache a feature file missing the other flavor's columns (#480).
3. Calls `denormalize_grobid_content` on each variant to reconstruct the GROBID-native structure.
4. Derives the corpus path from the same resolved flavor (and the TEI's `model` label) via `_corpus_base_path`.
5. Fetches the raw GROBID feature file from cache — keyed by `(doc_id, grobid_revision, flavor)`, see [Cache](#cache-cachepy) — or re-fetches from GROBID with the resolved flavor if not cached.
6. Writes both files into the ZIP under `{collection}-training-data-{timestamp}/{model}/{flavor}/corpus/{tei,raw}/`.

The resulting ZIP mirrors `grobid-trainer/resources/dataset/` and can be unpacked directly into that directory.

**Documents GROBID cannot process:** when `/api/createTraining` fails for a document, the route skips it and continues with the next one. An HTTP 500 is not retried, since it is a processing error inside GROBID that repeats for the same PDF; 429, 502, 503 and 504 are retried with backoff. If other documents succeed, the ZIP is returned with a top-level `skipped-documents.txt` that lists each skipped document and the reason, and a warning notification names the skipped documents. If no document succeeds, the route returns HTTP 502 with a `detail` naming them, which the editor shows as the download error.

**Query parameters:**

| Parameter | Default | Description |
| --- | --- | --- |
| `collection` | required | Collection ID |
| `flavor` | `default` | Fallback processing flavor, used only for documents whose gold TEI has no `flavor` label |
| `force_refresh` | `false` | Bypass cache and re-fetch from GROBID |
| `no_progress` | `true` | Suppress SSE progress events (set to `false` for UI usage) |

### Frontend extension (`extensions/grobid-sync.js`)

`GrobidSyncExtension` is a `FrontendExtensionPlugin` registered automatically when the plugin initialises. It depends on the `xmleditor` plugin and registers a **CodeMirror lint source** that highlights token-sequence mismatches between the current TEI document and the corresponding GROBID feature file.

**How it works:**

1. When a new document is loaded (`onXmlChange`) or attached to another PDF (`onPdfChange`, e.g. after its text corrections were written page by page), the extension fetches feature tokens from `GET /api/plugins/grobid/feature-tokens?stable_id=<id>`. Results are cached in memory by `stable_id` and PDF so subsequent edits to the same file skip the network round-trip; loading a document again (e.g. after "Reload feature file") fetches them again.
2. The lint source (`#lintSource`) runs on every CodeMirror document update. It retrieves the cached token list and calls `#extractXmlTokens` to tokenise the text content of the `<text>` element using the same rules as GROBID's `GrobidDefaultAnalyzer`. Tokens are extracted with exact character offsets so they can be reported directly as CodeMirror diagnostic positions. Segmentation documents give one token per line instead (`#extractFirstLineTokens`): the first whitespace-delimited word. If it ends with a dash, the line also matches a feature row by the words up to the first that does not end with a dash, joined (`joinedFirstWord()`; `layout.line_token()` on the server): GROBID adds no space after a token ending with a dash, so its row for "— dieser Beitrag" starts with `-dieser`, while the TEI has the PDF's space again (`dashes.py`). Newer GROBID versions keep a wide enough space, so both forms match. A line also matches a row when the two differ only by the space after the first word: the row by its first two tokens joined (column 2 of the feature file is the line's second token, GROBID repeats the first for a line with one token; `rowForms()`, `layout.row_forms()`), the line by its first two words joined (`firstTwoWords()`). The editor's text corrections do not write differences of whitespace, so "( §" in the PDF stays "( §" when the TEI has "(§". Dashes are folded to `-` on both sides.
3. `diffTokens()` performs a forward-scan diff with a lookahead window of 10 tokens to recover alignment after a mismatch. It emits:
   - `warning` — when the feature file has tokens absent from the XML (missing tokens) or the XML has extra tokens not in the feature file.
   - `error` — when neither side recovers alignment within the window.

   Each diagnostic has a fix (`replacement`, "Apply fix" in the diagnostics drawer) that restores the feature file's text where it is known: a replaced token gets the feature token back, extra tokens are deleted with the space before them, and missing tokens are inserted (separated by spaces except around punctuation). Segmentation documents only get the fix for a replaced first word, since their feature file only holds the first words of each line. Tested in `tests/grobid-sync-fixes.test.js`.
3a. When the lint finds mismatches in a segmentation document, the extension fetches once per document and PDF the lines whose change the text corrections cannot write into the PDF (`GET /api/plugins/grobid/unwritable-lines?stable_id=<id>`, see below), and `withUnwritableNotes()` adds the reason to the diagnostics of these lines: no reload of the feature file resolves them. A line is identified by its index among the lines with text and its first word; the list is computed from the saved document when it was loaded, so lines whose first word changed since get no note.
3b. Segmentation diagnostics carry the 0-based PDF page of their line (`page`, from `linePages()`), so that the core's sync prompt can write the text corrections of these pages. On the pages in `pending_pages` (text corrections written page by page, which the feature file does not have yet), `withPages()` replaces the word diagnostics by one `info` note per page. The extension registers its source with `registerSyncSource()` of `lint-utils` as drift with the "GROBID training data".
4. For segmentation documents with `<pb/>` elements, `pageBreakDiagnostics()` aligns the lines with the feature rows (the forward scan of `layout.py`) and warns about `<pb/>` elements without a page start within `PAGE_BREAK_VICINITY` (3) lines and `<pb n>` values that differ from the page number. `pageBreaksOf()` assigns each `<pb/>` to the first line whose first word follows it. Both are exported and unit-tested in `tests/grobid-sync.test.js`.
5. The diagnostics carry the source `grobid-sync`. Other plugins replace the editor's diagnostic set as a whole (e.g. the well-formedness check that runs after a document is loaded clears it), so when a replacement leaves none of them, an update listener merges them in again with `applyMergedDiagnostics()` from `lint-utils`. Diagnostics the user dismissed in the diagnostics drawer stay out, also of the lint runs after edits, until another document is loaded or the text they cover changes (`dismissKey()`: severity, message and covered text, not the position). Tested in `tests/grobid-sync-remerge.test.js`.

**Tokenisation rules:** a token is either a maximal run of non-delimiter, non-whitespace characters, or a single non-whitespace delimiter character, where the delimiter set matches `TextUtilities.fullPunctuations` from `grobid-core`. XML entity references (`&amp;`, `&#60;`, `&#x3c;`) are decoded before tokenisation so that `&amp;` produces one token `&` and `&lt;www` produces one token `<www`.

**Feature-tokens endpoint** (`GET /api/plugins/grobid/feature-tokens`): reads the TEI's `encodingDesc` labels (`variant-id`, `revision`, `doc_id`) to locate the cached training ZIP, then extracts the first column of each non-blank line from the matching feature file. Returns `{"status": "ok", "tokens": [...], "count": N, "line_based": bool, "page_starts": [...], "pending_pages": [...], "joined_tokens": [...]}` on success (`joined_tokens`: line-based documents only, the first two tokens of each row's line joined, null if the line has one; `page_starts`: indices of the tokens whose row has `PAGESTART`, segmentation documents only; `pending_pages`: 0-based pages whose text corrections were written into the document's PDF page by page since the document was last updated for it, from the core's `pending_text_correction_pages()`, plugin API 1.11, [] with older cores) or `{"status": "no_feature_file", "tokens": [], "count": 0}` when the cache is missing or the labels are absent. Requires an authenticated session.

**Unwritable-lines endpoint** (`GET /api/plugins/grobid/unwritable-lines`): compares the saved segmentation document with the text layer of its PDF as **Write text corrections to PDF** does (the core's `derive_document_corrections()`, plugin API 1.12; it reads the whole text layer) and returns the lines whose first word starts a difference that cannot be written: `{"status": "ok", "lines": [{"index", "token", "reason"}]}` (`text_corrections.unwritable_lines()`), or `{"status": "unsupported", "lines": []}` for other documents, without PDF or line layout, when the PDF cannot be read, and with older cores. Requires read access to the document.

### Cache (`cache.py`)

Raw GROBID training packages (the ZIP from `/api/createTraining`) are stored in `data/plugins/grobid/extractions/` keyed by `{doc_id}_{grobid_revision}`, plus the flavor and the PDF's content hash (see [Cache location](#cache-location)). The revision string comes from GROBID's `/api/version` endpoint, ensuring that a model update invalidates existing cache entries. When the GROBID version cannot be determined, the key falls back to `{doc_id}` alone.

Unreferenced cache entries are removed by the plugin's garbage collection task (`cache_gc.py`, task `plugin:grobid`), which runs with the core's garbage collection. Entries of documents in the trash are kept, since these documents can be restored; once a document is purged from the trash, the next garbage collection removes its entries.

### Page layout of segmentation documents (`layout.py`)

Segmentation documents (`grobid.training.segmentation`) are reviewed by page: the plugin declares `reviewUnits = "pages"` and the zone labels of the variant (`zoneLabels`, `config/review_units.py`), and registers a layout provider with the editor (plugin API 1.5). The provider reads the segmentation feature file from the cached `training.zip` of the document's extraction (revision, flavor and PDF hash from its `encodingDesc`), maps its rows to the `<lb/>`-delimited lines of `<text>` by their first token (the forward scan of the feature-file lint), and returns the page of every line (a page starts at every `PAGESTART` row) and its layout hints: position on the page, repeated on other pages, larger or smaller font, bold, italic, figure around, outside the main area, block start. Without a cached feature file, or when fewer than half of the lines match a row, the document has no layout; a fresh extraction provides it. On editors without the layout API, segmentation documents are reviewed by zone (`./*`).

The editor's `zone_lines` module reads `<pb/>` in zone documents. The provider takes the pages from the document's `<pb/>` elements if it has any (`zone_lines.line_pages_from_page_breaks()`), and the hints from the feature file if it is cached. `insert_page_breaks_from_feature_file(xml, doc_id)` inserts `<pb n="…"/>` at the page starts of the feature file with `zone_lines.insert_page_breaks()`, which skips page starts that have an existing `<pb/>` within `PAGE_BREAK_VICINITY` lines (each existing `<pb/>` counts for the nearest page start); it returns None when that is not possible. The extractor calls it after every segmentation extraction (`GrobidTrainingExtractor._insert_page_breaks()`, which never fails the extraction), and `POST /api/plugins/grobid/insert-page-breaks` (`{stable_id, xml}` → `{status, xml, inserted, message}`) serves the TEI Wizard enhancement `enhancements/insert-page-breaks.js`, which the plugin registers with the `tei-wizard` plugin.

### Corrected PDFs (`text_corrections.py`)

When the editor writes the text corrections of a segmentation document into the OCR text layer of its PDF (**Tools > Write text corrections to PDF**, pdf-tei-editor#931), the PDF gets a new content hash, so the cached feature file of the old PDF no longer belongs to it. The plugin registers `corrected_pdf_handler()` for `grobid.training.segmentation` with the editor (plugin API 1.8, `register_corrected_pdf_handler()`; skipped on editors with API 1.6/1.7). The editor calls it in a worker thread after patching the PDF and before replacing it. The handler fetches the training package of the corrected PDF from GROBID with the document's flavor, caches it under the current GROBID revision and the new PDF hash, and returns the document with its `revision` and `pdf-hash` labels set to them; the `<text>` is not changed.

The handler then checks the new feature file against the document's lines. `unmatched_lines()` returns the zone lines with text whose first token has no row with that token, aligned as in the layout provider. Every line that matched the old feature file must match the new one; corrected lines that still do not match are only logged as a warning, since a correction in the middle of a line (a footnote marker, say) does not change a first token that differs for other reasons (reading order, tokenization). If there is no cache entry for the old PDF, at least half of the lines (`layout.MIN_MATCHED_SHARE`) must match. Otherwise the handler raises `CorrectedPdfMismatch` with the lines, and the editor refuses the corrections (422) and replaces nothing; the new cache entry is left to the cache garbage collection. A GROBID server that is not configured, not reachable or returns no ZIP, a document without `revision` label or a package without segmentation feature file raise `RuntimeError` (502).
