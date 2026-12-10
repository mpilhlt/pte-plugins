# Archival edition tutorial and metadata documentation

Date: 2026-12-10

## Request

- Update the user manual page "Editing archival documents": outdated screenshots, move it from the extraction workflow to the Tutorials, make it a real tutorial with the existing fixture.
- Copy the images of the PDF fixture into the example directory, for the tutorial.
- Remove the references to the Word document description form and the Word document itself.
- Document the metadata mapping and the TEI schema in detail, as the parts of the plugin to adapt for other use cases.

## Changes

- `examples/schlote-letter-1906/`: the three scans of `tests/fixtures/schlote-letter-1906.pdf` (JPEG streams extracted unchanged), `description.json` in the format of **Save draft** (also the format of `upload-images`), README with source and licence (CC0 1.0). "Shelfmark" (the letter has none) and "Form filled in by" are left empty, so the tutorial shows a warning and a field to fill in.
- `docs/archival-edition.md`: tutorial in eight steps with this example (download, open the dialog, photographs and page labels, description via Load draft, check and create, extraction options, review with Locate in PDF, header editor), plus batch work. Manifest slot `tutorials` (order 200).
- Screenshots taken against a local editor instance with the plugin and a screenshot-only LLM provider that returns a fixed transcription of the letter (the transcription in the screenshots was made for this purpose; a real model's will differ).
- Removed `tests/fixtures/document-description-form.docx`, `scripts/make_sample_pdf.py` and `scripts/make_handwritten_example.py` (they filled in the Word form).
- `docs/guidelines.md`: workflow with the upload dialog and the header editor.
- `docs/metadata-and-schema.md`: field definitions, conventions, a table of all fields with XMP property and TEI location (generated from `METADATA_FIELDS`), mapping classes, schema modules, where the schema is used, steps to adapt the plugin.

## Core

pdf-tei-editor: `<pte-photographs>` `setLabel()` did not update the label input of the row, so page labels set by **Load draft…** showed the old labels in the table (the check step used the new ones).

## Form-based extractor removed

Christian confirmed that the Word form is no longer needed, so the extractor `archival-edition` for PDFs that start with a filled-in description form went as well:

- Removed `form_parser.py`, the option `form_pages`, `MAX_SCANNED_FORM_PAGES`, `normalize_label`/`FIELDS_BY_LABEL` and the fixtures `sample-letter.pdf`, `schlote-letter-1906.pdf`.
- One extractor class `ArchivalEditionExtractor` with the id `archival-edition-embedded` (kept, since the upload method, `bin/upload-images.py` and existing documents use it). It no longer writes the `form-pages` label.
- The document rules provider is still registered for the old id `archival-edition`, so older documents keep their schema and guidelines. `pb-sync.js` still honours a `form-pages` label if a document has one.
- Tests build their PDFs as the upload dialog does (`tests/pdfs.py`: stand-in photographs with the fictional letter, or the Schlote example from `examples/schlote-letter-1906`). `test_form_and_header.py` became `test_header_builder.py`.
- `scripts/make_example_tei.py` regenerates `examples/sample-letter.tei.xml` from such a PDF; the example now carries all fields of the fictional letter and no `form-pages` label.
