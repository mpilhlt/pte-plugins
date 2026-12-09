# Archival edition: creating documents from images and a web form

Spec, 2026-12-09, updated with Christian's decisions the same day. Status: proposal, not implemented. It covers changes to this plugin and to the editor core (mpilhlt/pdf-tei-editor).

## Goal

Today the archival-edition extractor needs a PDF that the annotator assembles by hand: the [Document Description Form](../../plugins/archival-edition/src/pte_plugin_archival_edition/tests/fixtures/document-description-form.docx), filled in in Word and exported to PDF, followed by the photographs of the document.

The new workflow removes the manual assembly:

1. A web form of the plugin, modelled on the Document Description Form, takes the description and several images or one ZIP file of images.
2. An HTTP API does the same for scripts, so that documents can be created in batches.
3. The plugin builds a PDF that is a facsimile of the original document: one page per image, nothing else. The description is embedded in the PDF's XMP metadata.
4. The plugin creates the TEI document: the description goes into the `teiHeader`, the transcription into `text/body`, as the extractor does today.
5. A new extractor reads the embedded description from such PDFs, so that they can be extracted again later, with other models or rules.

## Decisions (2026-12-09)

| Question | Decision |
| --- | --- |
| Layout of the form page | Concept A: one page like the paper form |
| Description pages in the PDF, `text/front` in the TEI | None. The PDF holds only the images; the description is embedded as metadata, shown in the "PDF information" dialog with an XSLT view for copy and paste |
| Document ID that already exists | Rejected with an error message; only new document IDs are accepted |
| HEIC photos | Supported |
| Keeping the original image files | Not kept separately; stored in the PDF with lossless compression |
| Entry point in the editor | Core: the PDF upload button of the Extraction group becomes a split button whose default is "TEI extraction from PDF"; plugins add other upload methods to its menu |

## Overview

```text
web form / API ──► description (field id -> entry) ──┬──► validation (required fields, values, new document ID)
                                                     │
images / ZIP ──► ordered images + page labels ───────┤
                                                     ▼
                        job "archival-edition.create"
                        1. decode images (EXIF orientation, rotation, HEIC, multi-page TIFF)
                        2. one PDF page per image, lossless
                        3. description -> XMP (Dublin Core + archival-edition namespace)
                        4. save the PDF as a new document in the collection
                        5. extractor "archival-edition-embedded" on the new PDF:
                           header from the XMP, facsimile, <pb/> per page, transcription
                        6. save the TEI as the first version, open it in the editor
```

The job uses the same extractor that a user can run later from the extraction dialog, so the first extraction and every later one take the same path.

## Visual concepts

The screenshots are mock-ups with the CC0 Schlote letter of the test fixtures.

### The form page (concept A)

![The form on one long page: a table of contents on the left with a check mark or "1 missing" per section, the photographs card at the top with three thumbnails, each with its page label, the sections A1 and A3 with their fields and help texts, and a sticky footer with Save draft and "Create PDF and TEI…"](2026-12-09-archival-image-upload/concept-A-one-page.png)

*Sections A1–A7 and the part of the document type in the order of the paper form, with the photographs first.*

![The dialog "Create PDF and TEI" over the form: thumbnails of the three pages of the PDF with their labels, the document ID marked as new, collection, transcription on or off, Claude model, a note that the description is embedded in the PDF and written to the TEI header, and a warning that the required field Damage is empty](2026-12-09-archival-image-upload/concept-A-confirm.png)

*The confirmation before the document is created.*

### The upload split button (core)

![The Extraction group of the toolbar with the PDF upload button and a caret next to it; the open menu lists "TEI extraction from PDF" as the default and "Archival document from images…" contributed by the Archival Edition plugin](2026-12-09-archival-image-upload/core-upload-split-button.png)

*The button itself uploads a PDF as today; the menu lists the upload methods of plugins.*

### The description in the PDF information dialog

![The PDF information dialog with a highlighted section "Archival description" at the top, rendered by the plugin's XSLT as tables per section of the form, with the buttons Copy and Copy as text, followed by the sections Document information and XMP metadata](2026-12-09-archival-image-upload/pdf-info-archival-description.png)

*The plugin's XSLT renders the embedded description, ready to copy.*

## The form page

`GET /api/plugins/archival-edition/new?collection=<id>` returns the page. The editor opens it from the upload split button like other plugin pages (launch token), so it authenticates with the plugin session cookie (see core `docs/code-assistant/backend-plugins.md`, "Authentication of Plugin Pages").

- **Fields from one definition.** `fields.py` already lists all fields with their labels and parts. It gains `section`, `required`, `kind` (`text`, `textarea`, `choice` with "other (say what)", `date`, `names`, `languages`, `keywords`), `help` (the "What to enter" text) and `tei` (the "TEI path" column). The page renders from `GET /api/plugins/archival-edition/form-schema`, so the page, the API validation, the XMP and the XSLT view share one list.
- **Layout**: the sections and labels of the .docx, so annotators who know the paper form find every field where they expect it. A table of contents on the left shows per section whether required fields are missing; the parts B, C and D follow the document type. The help text is shown under each field; the TEI path on hover of a small "TEI" badge.
- **Required fields** (bold in the .docx) are checked before submitting. A document can still be created with missing required fields after the confirmation lists them, because the paper form allows it too ("Empty is fine").
- **Value checks while typing**, with the parsers of the header builder (`values.py`): dates (`YYYY-MM-DD`, `YYYY-MM`, `YYYY`, ranges, `[…]`, `?`), names (`Surname, Forename`, authority IDs), language names or codes. A value the header builder would not understand gets a warning, not an error.
- **Document ID**: checked when the field loses focus (`POST /documents/validate`). An ID that any document in the editor already has is an error: "A document with the ID … exists. Only new document IDs are accepted." The form cannot be submitted until the ID is changed.
- **Drafts** are saved in the browser (`localStorage`, per user) while typing, and can be saved as a JSON file and loaded again.
- **Series of documents**: "New document from this one" keeps the fields that are the same for a box of letters (A2 holding, A6 rights, A7 photographed by / form filled in by) and clears the rest.
- **Confirmation** (second screenshot): page thumbnails, size of the PDF, collection, transcription on or off, model, missing required fields.
- After creation, the page shows the progress of the job and, when it ends, the editor window that opened the page loads the new document.

## Images

- **Upload**: several image files, or one ZIP file. Formats: JPEG, PNG, TIFF (every page of a multi-page TIFF becomes a page), WebP and HEIC/HEIF (with `pillow-heif`, a new dependency of the plugin).
- **Order**: the natural order of the file names (`IMG_2` before `IMG_10`; paths inside the ZIP included), changed by drag and drop on the page, or by the order of the parts in the API request.
- **Page labels** fill the field "Image files" (`IMG_0313 = 1r; …`), which the extractor turns into `facsimile/surface/@n` and `pb/@n`. The page offers the schemes `1r, 1v, 2r …`, `1, 2, 3 …` and the file names, then single labels can be edited (`1v-2r` for a double-page photo).
- **ZIP handling**: entries are read into temporary files with generated names (never with the entry's path); directories, `__MACOSX/`, dot files and non-images are skipped and listed as warnings; an upload whose uncompressed size exceeds the limit is rejected (zip bomb guard).
- **Limits** in the plugin configuration: maximum upload size (default 500 MB) and number of images (default 500).

## The PDF

One page per image, in reading order, the page size taken from the image size at its stored resolution (300 dpi if none), no margins. There are no generated pages: the PDF is a facsimile of the original document.

The original files are not kept apart from the PDF, so the PDF stores the images losslessly:

- JPEG: the file's data stream is embedded unchanged (`DCTDecode`), so the PDF holds the bytes that were uploaded.
- PNG, TIFF, WebP, HEIC: decoded and embedded with Flate (zlib) compression, with 16-bit channels and ICC profiles kept.
- EXIF orientation and rotations chosen on the page are applied as the page's `/Rotate` value where possible (multiples of 90°), so that JPEG data does not have to be decoded again.

Lossless storage makes HEIC photos large: HEIC itself is lossy, and the decoded 12-megapixel photo of a phone needs about 15–25 MB with Flate, against 2–3 MB as HEIC. The confirmation dialog therefore shows the size of the PDF.

### Embedded description (XMP)

The description is written into the PDF's XMP metadata packet. XMP is XML, so the plugin's XSLT can render it, and other tools that read XMP (Acrobat, exiftool, repository software) see the common fields.

- **Dublin Core and XMP basics** for other tools: `dc:title` (title or descriptive title), `dc:creator` (authors), `dc:date`, `dc:identifier` (document ID), `dc:language`, `dc:description` (summary), `dc:subject` (keywords), `dc:rights`; `xmp:CreatorTool` ("PDF-TEI-Editor archival-edition <version>"), `xmp:CreateDate`. The document information dictionary gets title, author, subject (document ID) and creator as well.
- **All fields of the form** in an own namespace, one property per field id of `fields.py`, with the entry exactly as typed (including `[…]` and `?`), plus the form version and the pages:

```xml
<rdf:Description rdf:about=""
    xmlns:ae="https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/">
  <ae:formVersion>2026-10-07</ae:formVersion>
  <ae:doc_id>EXAMPLE-1906-001</ae:doc_id>
  <ae:doc_type>letter</ae:doc_type>
  <ae:supplied_title>Letter from Ernst Schlote to Maria Lüdeke, Lifang (Tsingtao), 10 June 1906</ae:supplied_title>
  <ae:authors>Schlote, Ernst</ae:authors>
  <ae:date>1906-06-10</ae:date>
  <!-- … one element per filled-in field … -->
  <ae:pages>
    <rdf:Seq>
      <rdf:li rdf:parseType="Resource"><ae:label>1r</ae:label><ae:file>Seite_1.jpg</ae:file></rdf:li>
      <rdf:li rdf:parseType="Resource"><ae:label>1v-2r</ae:label><ae:file>Seite_2_und_3.jpg</ae:file></rdf:li>
      <rdf:li rdf:parseType="Resource"><ae:label>2v</ae:label><ae:file>Seite_4.heic</ae:file></rdf:li>
    </rdf:Seq>
  </ae:pages>
  <ae:createdBy>cboulanger</ae:createdBy>
</rdf:Description>
```

The namespace URL points to a short page on GitHub Pages (next to the schema) that lists the properties; it is generated from `fields.py`.

### XSLT view

`static/archival-description-to-html.xsl` turns the XMP packet into the description as HTML: one table per section of the form, in the order and with the labels of the form, only the filled-in fields, inferred values (`[…]`) marked. The plugin registers it with the PDF information dialog (see the core changes below), which shows it at the top with two buttons:

- **Copy**: the HTML and a plain text version to the clipboard (`ClipboardItem` with `text/html` and `text/plain`), so that pasting into Word or an e-mail keeps the tables;
- **Copy as text**: only the plain text, one `Label: entry` line per field, sections separated by blank lines.

## The extractor "archival-edition-embedded"

A second extractor of the plugin, "Archival edition (embedded description + transcription)":

- It accepts PDFs whose XMP has the `ae:` namespace; `POST /api/v1/extract/check` reports other PDFs as unsuitable, with the message "This PDF has no embedded archival description".
- It reads the fields from the XMP (`doc.get_xml_metadata()`, parsed with lxml) instead of reading form pages, treats all pages as photographs (`form-pages` 0) and otherwise runs the code of the existing extractor: header from the fields, `facsimile` with one `surface` per page (`graphic/@url` the uploaded file name, `@width`/`@height` in pixels), `<pb/>` per page, transcription page by page with the selected model, or no transcription.
- Variant, schema, guidelines and annotation tags are those of `archival-edition`, so re-extracted documents are versions of the same kind.
- Re-extraction from the extraction dialog creates a new version as every extraction does; the description is read again from the PDF, so a corrected header of an earlier version is not carried over.

The existing extractor for hand-made PDFs stays as it is. Because the PDF has no form pages, `pb-sync.js` maps the n-th `<pb/>` to PDF page n with its current formula (`form-pages` + n).

## The TEI document

The job saves the PDF as a new document of the chosen collection, with the document ID as `doc_id` and title, authors and date in the document fields, and runs the new extractor on it. Compared with the existing output:

- no `text/front`, no description pages: the header holds the description, the body the transcription;
- the respStmt "metadata" names the person who filled in the form; a respStmt "upload" names the user who created the document, if different;
- `revisionDesc` gets one `change` with `status="extraction"` and `who` the user: "Created from the web form and N images; description embedded in the PDF; transcription by Claude / <model>" (or "no transcription");
- the version is the first version of the document and has its own label, "Upload from images", not "Extraction" (project rule: whole-document automated runs create a named version).

## HTTP API

All routes are under `/api/plugins/archival-edition` and use the editor's authentication dependencies (`require_authenticated_user`; write access to the collection is checked). Scripts authenticate with a personal access token, like the other API clients.

| Method and path | Purpose |
| --- | --- |
| `GET /new?collection=<id>` | The form page (HTML) |
| `GET /form-schema` | Sections and fields: id, label, part, section, required, kind, choices, help, TEI path, form version |
| `POST /documents/validate` | JSON body `{"fields": {...}}`; returns errors (missing required fields, existing document ID) and warnings (values the header builder does not understand) per field |
| `POST /documents` | Multipart: part `metadata` (JSON, see below), parts `images` (repeated, in reading order) or one part `archive` (ZIP). Returns `202` with the job (type `archival-edition.create`) |

The `metadata` part:

```json
{
  "collection": "kulcsar-papers",
  "fields": {
    "doc_id": "NL-Kulcsar-0002",
    "doc_type": "letter",
    "supplied_title": "Letter from Kálmán Kulcsár to Renato Treves, 2 July 1965",
    "authors": "Kulcsár, Kálmán",
    "date": "1965-07-02",
    "image_files": "IMG_0313 = 1r"
  },
  "options": {
    "transcribe": true,
    "model": "claude-opus-5-5"
  }
}
```

Errors are answered before the job starts: `400` for invalid metadata or no images, `409` with "A document with the ID … exists. Only new document IDs are accepted." for an existing document ID, `413` above the size limits, `428` (`secret_required`) if transcription is requested and the user has no Anthropic key, as `POST /api/v1/extract/job` does.

The job reports phases and progress through the job API (`GET /api/v1/jobs/{id}`, job events): preparing images (i of n), building the PDF, saving, transcribing page i of n, saving the TEI. Its result is `{doc_id, pdf_stable_id, tei_stable_id, pages, warnings}`. Cancelling before the PDF is saved creates nothing; cancelling later keeps the PDF, from which the new extractor can create the TEI at any time. The uploaded files stay in the job's directory until it ends, so the job resumes after a worker restart (fastapi-jobqueue resumable jobs).

A script `plugins/archival-edition/scripts/upload_documents.py` creates documents in batches from a directory with one subdirectory per document (`metadata.json` or `metadata.yaml` with the field ids, plus the images), with `--token`, `--collection`, `--no-transcribe` and `--dry-run` (validate only).

```bash
uv run python plugins/archival-edition/scripts/upload_documents.py --token "$API_TOKEN" --collection kulcsar-papers ./box-11/
```

## Core changes (pdf-tei-editor)

### Upload split button

The `extractNew` button of the Extraction group (`app/src/plugins/extraction/extraction-buttons.html`) becomes a split button: the button part keeps its action (upload a PDF and extract, `extractFromNewPdf()`), and a caret next to it opens a menu "Upload" with:

- **TEI extraction from PDF**: the default, the same as the button;
- one entry per registered upload method, with icon, label and a short description.

Two ways to register a method:

- Frontend: `getDependency('extraction').registerUploadMethod({ id, label, description, icon, handler })`, for frontend plugins and extensions.
- Backend: a plugin endpoint with `category: "upload"` becomes an entry of this menu instead of a Tools menu entry (`SECTIONS` in `app/src/plugins/tools.js`); its result is handled like other endpoints (`outputUrl`, or a window opened with a launch token). The archival edition uses this.

The caret is shown only when at least one method is registered, so installations without such plugins see the button as today. The menu is reachable with the keyboard (Shoelace `sl-dropdown`). The user manual's extraction page and its toolbar screenshots are updated.

When a method has created a document, it asks the editor to load it: plugin pages through the sandbox API that plugin pages already use to open documents, frontend handlers with `services.load()`.

### Plugin views in the PDF information dialog

The dialog (`app/src/plugins/pdfviewer/pdf-info.js`) gets a registry like the XSL viewer's:

```javascript
getDependency('pdfviewer').registerPdfInfoView({
  id: 'archival-description',
  title: 'Archival description',
  xmlns: 'https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/',
  xslDoc,                     // pre-parsed XSLT, applied to the raw XMP packet
  appliesTo: 'boolean(//*[namespace-uri() = "https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/"])'
});
```

For every registered view whose `appliesTo` matches the PDF's XMP, the dialog shows a highlighted section at the top with the transformed HTML (sanitized like other plugin HTML) and the Copy / Copy as text buttons. The generic "XMP metadata" section stays, collapsed, below it.

The archival edition registers the view from a frontend extension (`extensions/pdf-info-view.js`), as it registers its reading view with the XSL viewer today.

## Testing

- Unit (plugin): fields -> XMP -> fields round trip (all parts, Unicode, `[…]`/`?`, long entries); lossless embedding (JPEG bytes unchanged, PNG/TIFF/HEIC pixels equal after extraction from the PDF); ZIP handling (order, skipped entries, size limit); extractor output for an embedded-description PDF validates against the schema; XSLT output for a sample packet.
- API (plugin): create with images and with a ZIP, `409` on an existing document ID, `428` without key, validation errors; transcription mocked as in the extractor tests.
- Core: unit tests for the upload method registry and the PDF info view registry; E2E: the split button menu lists a registered method, the default part still uploads a PDF.
- E2E (plugin): fill in the form, upload three images, create without transcription, the document opens with PDF and `pb` in sync, the PDF information dialog shows the description.

## Phases

1. Plugin backend: field definition in `fields.py`, PDF builder with XMP, extractor `archival-edition-embedded`, `POST /documents` + job, batch script, tests.
2. Core: upload split button with registry and endpoint category `upload`; PDF information dialog view registry; manual and screenshots.
3. Plugin frontend: the form page (concept A) with drafts and "New document from this one", the upload method entry, the XSLT view, manual page with screenshots.
4. Optional: "Import a filled-in .docx form" into the web form.
