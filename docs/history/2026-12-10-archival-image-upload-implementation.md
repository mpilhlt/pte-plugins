# Archival edition: image upload, field set and embedded-description extractor

Implementation, 2026-12-10, of the plugin part of the spec in pte-plugins PR #115 (`docs/history/2026-12-09-archival-image-upload.md`) on top of core PR #1147 (metadata registry, header editor) and core PR #1149 (PDFs from images, upload methods, `<pte-photographs>`, `<pte-metadata-form>`).

## What was built

| Part | Where | Notes |
| --- | --- | --- |
| TEI mappings of all 54 form fields | `tei_mapping.py` | `read`/`write`/`is_structured`/`locate` per field, values are the form entries as typed; writing produces the markup of `header_builder.py`. Round-trip tests on five example documents (read built header, write unchanged = no change, write into empty header = same markup, schema-valid) |
| Field definitions | `fields.py` | Section, help text ("What to enter"), required (bold in the .docx, except title and corporate author, which apply only to some documents), kind, choices, XMP property |
| Registry fields | `metadata.py` | `archival.<id>` per form field; `archival.image_files` is `ae:pages` and read-only (facsimile). Overrides of `core.title` (title or supplied title), `core.authors` (persons), `core.date` (normalized date) carry `dc:title`, `dc:creator`, `dc:date`; the form fields that would also map there use `ae:` |
| Embedded-description extractor | `extractor.py`, `description.py` | `archival-edition-embedded`, `metadata_sync: prefer-pdf`, `form-pages` 0, `graphic/@width`/`@height` from the page images, revisionDesc label from the option `version_label` |
| Model choice | `extractor.py` | Both extractors declare `inference: {capabilities: ["vision"]}` and resolve `provider_id`/`model_id` (else the default model) through the core provider registry; the plugin's own Anthropic provider and the `model` option are gone, and so is the dependency on `anthropic-llm` |
| Upload method | `plugin.py`, `routes.py`, `static/upload.html` | Endpoint with category `upload`; the page embeds the field list, collections and vision models (the plugin session cookie does not cover `/api/v1/`) and polls its job through the plugin route. `POST /documents` submits the core job `files.from-images` with the XMP values and `extract` = the embedded-description extractor, instead of a job type of its own |
| Batch script | `scripts/upload_documents.py` | Standard library only; one directory per document with `description.json` (the format of "Save draft") |

## Deviations from the spec

- No job type `archival-edition.create`: the core job `files.from-images` builds the PDF and runs the extractor as its last step (`ExtractAfter`), which is the same sequence.
- The document type and the source of the date are text fields with suggestions, not selects, since the form allows "other (say what)".
- Values of part B, C or D are dropped from the page when the document type changes to one without that part.
