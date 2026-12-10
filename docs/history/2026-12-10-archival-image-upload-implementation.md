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
| Upload method | `plugin.py` | Endpoint with category `upload` and `image_upload` settings (variant, embedded-description extractor, `version_label`, document ID field `archival.doc_id`, label scheme); the core "Document from images" dialog does the rest |
| Batch upload | core `bin/upload-images.py` | One directory per document with `description.json` (the format of "Save draft") |
| Form checks | `checks.py`, `metadata.py` | Dates, person names and languages checked against the form conventions; parts B-D visible by document type (`visible_when`); fields kept for a batch (`shared`) |

## Deviations from the spec

- No job type `archival-edition.create`: the core job `files.from-images` builds the PDF and runs the extractor as its last step (`ExtractAfter`), which is the same sequence.
- The document type and the source of the date are text fields with suggestions, not selects, since the form allows "other (say what)".
- Values of part B, C or D are not sent when the document type changes to one without that part (hidden fields are left out of the form values).

## Generic parts moved to core

Christian, 2026-12-10: "every generalizable piece of code should be in core - the archival plugin is a specific use case for it." The plugin first had its own upload page, upload route, job-status route, batch script, TEI path helpers and model resolution. These moved to core (pdf-tei-editor, branch `claude/project-thread-8mc98f`, plugin API 1.17):

| Was in the plugin | Now in core |
| --- | --- |
| Path steps, child order, element creation and pruning in `tei_mapping.py` | `PathStep`, `parse_write_path` (`[not(@x)]`), `CHILD_ORDER`, `insert_child`, `new_element`, `ensure_path`, `find_path`, `prune_empty` in `fastapi_app/lib/metadata/fields.py`; the plugin keeps its own child order additions and the mappings |
| `_resolve_model` in archival-edition and llamore-extractor | `resolve_inference_model(options, capabilities)` in `fastapi_app/lib/llm/resolve.py` |
| Upload page, `POST /documents`, job status route | "Document from images" dialog (`app/src/plugins/image-upload`), opened for upload endpoints with `image_upload` settings |
| Conditional parts, derived values, batch-shared fields, warnings in the page script | `MetadataField` attributes `visible_when`, `derived`, `read_only`, `shared`, `check`; `normalize_values`, `check_field_values`, `POST /metadata/check` |
| `ae:pages` written by the plugin | `pte:pageImages` written by the images-to-PDF builder, `read_page_images()` |
| `scripts/upload_documents.py` | `bin/upload-images.py` |

The core fields the form does not use (journal, DOI, ...) are marked `derived` for this variant, without XMP property, so that the dialog and the header editor show only the form fields.
