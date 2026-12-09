# Archival edition: creating documents from images and a web form

Spec, 2026-12-09. Status: proposal, not implemented.

## Goal

Today the archival-edition extractor needs a PDF that the annotator assembles by hand: the [Document Description Form](../../plugins/archival-edition/src/pte_plugin_archival_edition/tests/fixtures/document-description-form.docx), filled in in Word and exported to PDF, followed by the photographs of the document. The extractor reads the form's tables back from the text layer, builds the TEI header and transcribes the photographs.

The new workflow removes the manual assembly:

1. An HTML page of the plugin offers the description form as a web form, with an upload of several images or one ZIP file of images.
2. An HTTP API does the same for scripts, so that documents can be created in batches.
3. The plugin builds the PDF: generated description pages, followed by one page per image.
4. The plugin creates the TEI document from it: the form data goes into the `teiHeader` (as the extractor does today) and, as a new part, into `text/front`, one `<pb/>` per description page, so that the TEI pages match the PDF pages.

## Overview

```text
web form / API ──► metadata (field id -> entry) ──┬──► validation (required fields, dates, names, languages)
                                                  │
images / ZIP ──► ordered images + page labels ────┤
                                                  ▼
                       job "archival-edition.create"
                       1. normalize images (EXIF orientation, rotation, multi-page TIFF)
                       2. draw description pages (text layer, ruled tables) ──┐
                       3. append one page per image ─────────────────────────┴─► PDF + embedded metadata JSON
                       4. save the PDF as a new document in the collection
                       5. run the extractor with the metadata (no form reading)
                          header + front (description) + facsimile + body (<pb/> per image, transcription)
                       6. save the TEI as the first version, open it in the editor
```

The extractor stays the single place that builds TEI. The job calls it with the form data instead of letting it read the form from the PDF. The PDF stays self-contained: it carries the form data as an embedded file, so running the extractor on it again (from the editor's extraction dialog) gives the same header without the web form.

## Visual concepts

All three concepts share the same fields, validation, image handling and result. They differ in how the about 55 fields and the images are arranged. The screenshots use the CC0 Schlote letter of the test fixtures.

### Concept A: one page like the paper form

![Concept A: the form on one long page, a table of contents on the left with a check mark or "1 missing" per section, the photographs card at the top with three thumbnails, each with its page label, and a sticky footer with Save draft and "Create PDF and TEI…"](2026-12-09-archival-image-upload/concept-A-one-page.png)

*Concept A: sections A1–A7 and the part of the document type in the order of the paper form, with the photographs first.*

- The sections and labels are those of the .docx, so annotators who know the paper form find every field where they expect it, and the guidelines' section names still apply.
- The table of contents on the left shows per section whether required fields are missing; parts C and D are hidden when the document type is a letter.
- The help text of the "What to enter" column is shown under each field; the TEI path is shown on hover of a small "TEI" badge (not in the screenshot), so it does not distract.
- Fastest for experienced annotators: everything is reachable by scrolling and Tab.

### Concept B: form with live preview of the PDF

![Concept B: the form in tabs (Identification, Holding, Date & place, Physical, Content, Rights, Credits, Letter), the Physical tab open with segmented buttons for Original or copy and Writing; on the right a list of the PDF pages (generated description, then three images with drag handles and page labels) and a preview of the first description page](2026-12-09-archival-image-upload/concept-B-live-preview.png)

*Concept B: tabs for the sections, the page list and a preview of the generated description page on the right.*

- The right column always shows what the PDF will contain: the generated description pages first, then the images in order.
- Choice fields (original or copy, writing, …) are segmented buttons, with checkboxes for "inferred" (`[…]`) and "uncertain" (`?`) instead of typing the brackets.
- Takes the most screen width; on small screens the preview has to collapse.

### Concept C: step by step

![Concept C, step 1: a step bar with Photographs, Document, Origin & holding, Physical, Content, Letter, Rights & credits, Check & create; the photographs step shows a ZIP upload with a warning about two skipped entries and a table of the images with file, size and page label, and a choice of label schemes](2026-12-09-archival-image-upload/concept-C-step1-photographs.png)

*Concept C, step 1: images from a ZIP file, in natural order of their names, with generated page labels.*

![Concept C, last step: thumbnails of the five pages of the PDF (two description pages and three photographs with their labels), a summary of the document, and a Create card with collection, transcription on or off, Claude model, and the buttons "Download PDF only" and "Create PDF and TEI"](2026-12-09-archival-image-upload/concept-C-last-step-check.png)

*Concept C, last step: the pages of the PDF, a summary and the options of the creation.*

- Guides annotators who fill in the form rarely; one step per screen.
- Slower for those who know the form, and more clicks per document in a long series.

### Result (all concepts)

![The generated PDF's first page, "Document Description" with two-column tables per section, next to the TEI: revisionDesc with a change "Created from the web form …", facsimile with two description surfaces and one surface per image, text/front with pb n="d1" and a div type="description" with one div and list type="gloss" per section, then body with pb n="1r" and the transcription](2026-12-09-archival-image-upload/result-pdf-and-tei.png)

*The generated description page and the TEI with the description in `front`.*

### Recommendation

Concept A for the form, with two parts of concept C:

- the photographs card of C step 1 (ZIP warnings, label schemes, table view for many images) as the photographs section of A;
- C's last step as the confirmation dialog of "Create PDF and TEI…" (page thumbnails, collection, transcription options).

B's live preview could later be a "Preview PDF" button, which costs no screen width.

## The form page

`GET /api/plugins/archival-edition/new?collection=<id>` returns the page. It is opened from the editor like other plugin pages (launch token, `sandbox.openControlledWindow()`), so it authenticates with the plugin session cookie (see core `docs/code-assistant/backend-plugins.md`, "Authentication of Plugin Pages").

Entry points:

- an endpoint of the plugin with a category that puts it into the toolbar's Extraction group or the Tools menu ("New archival document from images…"); the endpoint returns the page as `outputUrl` or opens it in a window;
- a link on the plugin's manual page.

Behaviour:

- **Fields from one definition.** `fields.py` already lists all fields with their labels and parts. It gains `section`, `required`, `kind` (`text`, `textarea`, `choice` with "other (say what)", `date`, `names`, `languages`, `keywords`), `help` (the "What to enter" text) and `tei` (the path of the "TEI path" column). The page renders from `GET /api/plugins/archival-edition/form-schema`, so the page, the API validation, the generated PDF and the form reader share one list.
- **Required fields** (bold in the .docx) are checked before submitting, the rest stays optional. A document can still be created with missing required fields after a confirmation, because the paper form allows it too ("Empty is fine"); the missing fields are listed in the confirmation.
- **Value checks while typing**, with the parsers the header builder uses (`values.py`): dates (`YYYY-MM-DD`, `YYYY-MM`, `YYYY`, ranges, `[…]`, `?`), names (`Surname, Forename`, authority IDs), language names or codes. A value the header builder would not understand gets a warning, not an error.
- **Document type** shows part B, C or D.
- **Drafts** are saved in the browser (`localStorage`, per user) while typing, and can be saved as a JSON file and loaded again.
- **Series of documents.** "New document from this one" keeps the fields that are the same for a box of letters (A2 holding, A6 rights, A7 photographed by / form filled in by) and clears the rest. This is the most common case: one form per letter, many letters from the same box.
- After creation, the page shows the progress of the job and, when it ends, opens the document in the editor window that opened the page.

## Images

- **Upload**: several image files, or one ZIP file. Formats: JPEG, PNG, TIFF (every page of a multi-page TIFF becomes a page), WebP. HEIC (iPhone photos) needs `pillow-heif`, see the open questions.
- **Order**: the natural order of the file names (`IMG_2` before `IMG_10`; paths inside the ZIP included), changed by drag and drop on the page, or by the order of the parts in the API request.
- **Page labels** fill the field "Image files" (`IMG_0313 = 1r; …`), which the extractor already turns into `facsimile/surface/@n` and `pb/@n`. The page offers the schemes `1r, 1v, 2r …`, `1, 2, 3 …` and the file names, then single labels can be edited (`1v-2r` for a double-page photo). An "Image files" value typed into the API wins over the scheme.
- **ZIP handling**: entries are read into temporary files with generated names (never with the entry's path), directories, `__MACOSX/`, dot files and non-images are skipped and listed as warnings, and the upload is rejected if the uncompressed size exceeds the limit (zip bomb guard).
- **Normalization**: EXIF orientation is applied; a rotation chosen on the page is applied; nothing else changes. JPEGs are embedded in the PDF as they are (no recompression, PyMuPDF `insert_image` keeps the stream); other formats are embedded losslessly.
- **Limits** in the plugin configuration: maximum upload size (default 500 MB) and number of images (default 500).
- The original image files are not stored apart from the PDF; `graphic/@url` keeps the uploaded file name, as the form asks for it today.

## The PDF

Pages:

1. **Description pages**, drawn by the plugin with PyMuPDF: a title "Document Description", a line with the document ID, the generation date, the user and the number of photographs, then one two-column table (Field, Entry) per section, only with the filled-in fields and only with the part of the document type. Long entries wrap; a table that crosses a page break repeats nothing, the form reader already joins continuation rows.
2. **One page per image**, the page size taken from the image size at its stored resolution (300 dpi if none), no margins.

The description pages have a text layer, so the PDF viewer can search them and "Locate in PDF" works for the front. Fonts: an embedded Unicode font with Latin, Greek and Cyrillic (Noto Sans), and a CJK fallback font subset to the characters used, so that entries such as Chinese or Hungarian names print correctly.

A prototype on 2026-12-09 showed that PyMuPDF's `Story` HTML layout mis-lays-out tables (column widths only in `px`, label and entry overlapping with percentages, artefacts on the next page). The description pages should therefore be drawn row by row with `insert_htmlbox()` per cell and drawn rules, which also gives the ruled lines `find_tables(use_layout=False)` needs.

Metadata:

- The form data is embedded as a PDF file attachment `archival-description.json` (field id -> entry, plus the form version). The extractor prefers it to reading the tables, so re-running the extractor on the PDF is lossless. The table reader also learns the two-column layout (today it takes the entry from the third column of the four-column .docx tables), for PDFs whose attachment was stripped.
- The PDF document info and XMP get title (title or descriptive title), author, subject (document ID), creator ("PDF-TEI-Editor archival-edition <version>") and the creation date, following the project rule that PDF-only facts go into the PDF metadata.

## The TEI document

The job saves the PDF as a new document of the chosen collection, with the document ID of the form as `doc_id` (encoded as the editor encodes ids) and title, authors and date in the document fields. It then runs `ArchivalEditionExtractor` with two new options:

- `form_fields`: the form data, used instead of `_read_form()`;
- `description_pages`: the number of description pages and, per page, the first section or row on it, as returned by the PDF layout.

Changes to the extractor output:

- **`text/front`** gets a `<div type="description">` with a `<head>`, and one `<div type="section" n="A1">` per section with a `<list type="gloss">` of `<label>` (the field label) and `<item n="<field id>">` (the entry). The schema already allows `front`, `list`, `label`, `item` and `pb` in lists. A `<pb n="d1" type="description" facs="#surface-d1"/>` starts each description page, at the place where the page break falls in the PDF.
- **`facsimile`** gets one `<surface type="description" n="d1">` per description page before the image surfaces; image surfaces get `graphic/@width` and `@height` in pixels.
- **`teiHeader`** is built from the form as today. The respStmt "metadata" names the form filler; a new respStmt "upload" names the user who created the document, if different.
- **`revisionDesc`** gets one `change` with `status="extraction"` and `who` = the user: "Created from the web form (description filled in by …) and N images; transcription by Claude / <model>" (or "no transcription").
- **Version**: the TEI is the first version of the document, labelled with its own name ("Upload from description form"), not "Extraction", following the project rule that whole-document automated runs create a named version.
- The encodingDesc label `form-pages` becomes `description-pages`; documents with the old label keep working.

The description in `front` is a record of the form as submitted, like the PDF page it transcribes. Corrections later go into the header, which is the maintained metadata; the front is not kept in sync (see open questions).

`pb-sync.js` today maps the n-th `<pb/>` to PDF page `form-pages + n`. With `<pb/>` elements in `front`, every page of the PDF has its `<pb/>`, so the mapping becomes "n-th `<pb/>` of the text = PDF page n" for documents with a description in `front`, and stays as it is for the others.

The existing upload path (a hand-made PDF with the Word form) can produce the same `front` from the parsed form, so that both paths give the same structure. This is a small addition to the same code and is part of phase 2.

## HTTP API

All routes are under `/api/plugins/archival-edition` and use the editor's authentication dependencies (`require_authenticated_user`; write access to the collection is checked). Scripts authenticate with a personal access token, like the other API clients.

| Method and path | Purpose |
| --- | --- |
| `GET /new?collection=<id>` | The form page (HTML) |
| `GET /form-schema` | Sections and fields: id, label, part, section, required, kind, choices, help, TEI path, form version |
| `POST /documents/validate` | JSON body `{"fields": {...}}`; returns errors (missing required fields) and warnings (values the header builder does not understand) per field |
| `POST /documents/preview` | Multipart like `/documents` without images: returns the description pages as PDF |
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
    "model": "claude-opus-5-5",
    "if_exists": "fail"
  }
}
```

Errors are answered before the job starts: `400` for invalid metadata or no images, `409` if a document with the document ID exists in the collection (`if_exists: "fail"`, the default), `413` above the size limits, `428` (`secret_required`) if transcription is requested and the user has no Anthropic key, as `POST /api/v1/extract/job` does.

The job reports phases and progress through the job API (`GET /api/v1/jobs/{id}`, job events): preparing images (i of n), building the PDF, saving, transcribing page i of n, saving the TEI. Its result is `{doc_id, pdf_stable_id, tei_stable_id, pages, warnings}`. Cancelling before the PDF is saved creates nothing; cancelling later keeps the PDF (the user can run the extractor on it, which reads the embedded form data) and saves no TEI. The uploaded files are kept in the job's directory until it ends, so the job can resume after a worker restart (fastapi-jobqueue resumable jobs).

A script `plugins/archival-edition/scripts/upload_documents.py` creates documents in batches from a directory with one subdirectory per document (`metadata.json` or `metadata.yaml` with the field ids, plus the images), with `--token`, `--collection`, `--no-transcribe` and `--dry-run` (validate only).

```bash
uv run python plugins/archival-edition/scripts/upload_documents.py --token "$API_TOKEN" --collection kulcsar-papers ./box-11/
```

## Testing

- Unit: fields -> description pages -> form reader gives the same fields (with and without the embedded JSON), for all parts and for long entries crossing a page break; ZIP handling (order, skipped entries, size limit); front/facsimile/pb structure and schema validity of the output; pb-sync mapping with description pages.
- API: create with images and with a ZIP, `409` on an existing document ID, `428` without key, validation errors; transcription mocked as in the extractor tests.
- E2E: fill the form, upload three images, create without transcription, the document opens with the PDF page and `pb` in sync.

## Phases

1. Field definition in `fields.py`, PDF builder, `POST /documents` + job, extractor options `form_fields` / `description_pages`, front and facsimile, pb-sync, batch script, tests.
2. The form page (concept chosen below), drafts, "New document from this one", entry point in the editor, manual page with screenshots; front for the hand-made PDF path.
3. Optional: HEIC, "Import a filled-in .docx form" into the web form, "Preview PDF".

## Open questions

1. Which concept for the form page: A (recommended, with parts of C), B or C?
2. Should `front` be regenerated from the header when the header changes (an action "Update description pages"), or stay the record of the form as submitted (proposed)? Regenerating would also have to replace the PDF's description pages, which means a new PDF version.
3. Document ID that already exists in the collection: fail (proposed default), or add the images as a new PDF of the existing document with a new TEI version?
4. HEIC support: adds `pillow-heif` (with libheif, about 10 MB) to the plugin's dependencies. Worth it for phone photos, or ask annotators to export JPEG?
5. Should the original image files be kept (for example as job output or in a separate storage) in addition to the PDF, for archival quality, or is the PDF with the unrecompressed JPEGs enough?
6. Entry point in the editor: the Extraction group of the toolbar (next to "new PDF"), or the Tools menu?
