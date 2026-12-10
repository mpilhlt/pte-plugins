# Archival edition: creating documents from images and a web form

Spec, 2026-12-09, revised 2026-12-10. Status: proposal, not implemented.

On 2026-12-10 Christian moved the generic parts into the editor core. They are specified in the core proposal `docs/history/2026-12-10-document-metadata-and-image-upload.md` (mpilhlt/pdf-tei-editor): a metadata field registry with Dublin Core/PRISM/XMP mappings to TEI header paths, a PDF/TEI metadata sync service, a header editor driven by the registry, a service that builds PDFs from images, upload methods in a split button, capability-filtered model choice in the extraction options, and the metadata section of the PDF information dialog. This file keeps only what the Archival Edition plugin contributes on top of these.

## Decisions (2026-12-09)

| Question | Decision |
| --- | --- |
| Layout of the form page | Concept A: one page like the paper form |
| Description pages in the PDF, `text/front` in the TEI | None. The PDF holds only the images; the description is embedded as XMP metadata and shown in the "PDF information" dialog for copy and paste |
| Document ID that already exists | Rejected with an error message; only new document IDs are accepted |
| HEIC photos | Supported |
| Keeping the original image files | Not kept separately; stored in the PDF with lossless compression |
| Entry point in the editor | The core's upload split button; the plugin registers "Archival document from images…" |

## What the plugin contributes

### Field set of the Document Description Form

The plugin registers its fields for the variant `archival-edition` with the core registry: the about 55 fields of sections A1–A7, B, C and D, with label, help text (the "What to enter" column), section, required flag (bold in the .docx), kind, XMP property and TEI mapping. Today's `fields.py` becomes this definition.

- **XMP**: standard properties where they fit (`dc:title`, `dc:creator`, `dc:date`, `dc:identifier`, `dc:language`, `dc:description`, `dc:subject`, `dc:rights`), else the plugin's namespace `https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/` (prefix `ae:`), one property per field id, the entry as typed (with `[…]` and `?`). Page labels and file names are a sequence `ae:pages`. A page listing the properties is generated from the field set and published with the schema.
- **TEI**: simple fields as paths (`msIdentifier/repository`, `msIdentifier/idno`, …); names, dates, languages, document type and correspondence actions as converters built from today's `header_builder.py` and `values.py`.
- **Overrides of core fields**: `core.title` reads `titleStmt/title` or `title[@type="supplied"]`, `core.authors` reads `msItem/author`, `core.date` reads `origDate`, so the file list shows proper labels for archival documents.

The same definitions then drive the upload form, the header editor, the XMP of the PDF, the PDF information dialog and the document fields of the file list.

### Upload method "Archival document from images…"

Registered as an endpoint with category `upload`. Its page (concept A) is built from the core's photographs component and form renderer with the plugin's field set:

![The form on one long page: a table of contents on the left with a check mark or "1 missing" per section, the photographs card at the top with three thumbnails, each with its page label, the sections A1 and A3 with their fields and help texts, and a sticky footer with Save draft and "Create PDF and TEI…"](2026-12-09-archival-image-upload/concept-A-one-page.png)

*Sections A1–A7 and the part of the document type in the order of the paper form, with the photographs first.*

![The dialog "Create PDF and TEI": thumbnails of the three pages of the PDF with their labels, the document ID marked as new, collection, transcription on or off, model, a note that the description is embedded in the PDF and written to the TEI header, and a warning that the required field Damage is empty](2026-12-09-archival-image-upload/concept-A-confirm.png)

*The confirmation before the document is created.*

Plugin-specific behaviour of the page:

- the parts B, C and D follow the document type;
- value checks with the plugin's parsers (dates with `[…]`/`?` and ranges, `Surname, Forename`, languages), as warnings;
- "New document from this one" keeps the fields shared by a box of letters (A2, A6, A7 photographed by / form filled in by);
- drafts in the browser and as JSON files.

The job `archival-edition.create` calls the core service that builds the PDF from the images (lossless, page labels, XMP from the field set, new document ID only) and then runs the embedded-description extractor on the new PDF. For scripts, `POST /api/plugins/archival-edition/documents` takes the same input (multipart: `metadata` JSON with `collection`, `fields`, `options`; `images` or `archive`), and `scripts/upload_documents.py` uploads directories of documents in batches with a personal access token.

### Extractors

Both declare `inference: { capabilities: ["vision"] }`, so the extraction dialog offers the models with image input of all configured providers, shared keys included (decided 2026-12-10); the plugin no longer creates its own Anthropic provider.

- **Archival edition (description form + transcription)**: today's extractor for PDFs that start with the filled-in Word form.
- **Archival edition (embedded description + transcription)**: for PDFs whose description is in the XMP (all PDFs made by the upload method). It opts in to the core's PDF metadata sync (`prefer-pdf`) and so reads the fields through the core registry, treats all pages as photographs (`form-pages` 0, so `pb-sync.js` maps the n-th `<pb/>` to page n), builds `facsimile` (one `surface` per page, `graphic/@url` the uploaded file name, pixel size) and transcribes page by page. Re-extraction with another model or rules reads the description again from the PDF.

The first TEI version made by the upload job is labelled "Upload from images"; its `revisionDesc` change records the form filler, the user and the model.

### Description in the PDF information dialog

![The PDF information dialog with a highlighted section "Archival description" rendered as tables per section of the form, with the buttons Copy and Copy as text](2026-12-09-archival-image-upload/pdf-info-archival-description.png)

*Rendered by the core from the plugin's field set (sections, labels, order); no plugin XSLT is needed.*

## Phases

The plugin part follows core phases 1–4 (registry, header editor, model choice, PDFs from images and upload methods):

1. Field set with converters, registered for `archival-edition`; round-trip tests on the example documents (`examples/`, fixtures).
2. Embedded-description extractor, switch both extractors to `inference.capabilities`.
3. Upload method page, job and API, batch script; manual page with screenshots.
