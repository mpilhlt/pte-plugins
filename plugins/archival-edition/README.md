# Archival Edition

A plugin for the [PDF-TEI-Editor](https://github.com/mpilhlt/pdf-tei-editor) for editing archival documents (letters, postcards, telegrams, conference programs, manuscripts of papers and talks, notes). It was developed in the separate repository `cboulanger/pte-edition-plugin` and is now part of [pte-plugins](../../README.md).

It contains:

- **an upload method** "Archival document from images…" (in the menu of the editor's upload button): the editor's "Document from images" dialog configured with the form fields of this variant and the embedded-description extractor. The editor creates the PDF (photographs stored losslessly, description and image file names in its XMP metadata, page labels) and then extracts the TEI document; the editor's command line tool `bin/upload-images.py` does the same for batches;
- **two extractors**: `archival-edition-embedded` for PDFs whose description is embedded in their XMP (those of the upload method), and `archival-edition` for PDFs whose first pages are a filled-in description form, followed by photographs of the document. The description goes into the TEI header; the photographs are transcribed page by page by a vision model chosen in the extraction options, diplomatically, in all languages the model supports;
- **the metadata fields** of the form, registered with the editor's metadata registry for the variant `archival-edition` (`metadata.py`, `tei_mapping.py`): the header editor, the upload dialog, the PDF information dialog and the file list labels use them. [docs/metadata-and-schema.md](docs/metadata-and-schema.md) documents each field with its XMP property and TEI location;
- **a schema**, [tei-archival.rng](docs/schema/tei-archival.rng): a lightweight RELAX NG schema written from scratch (no ODD), derived from the schemas of [fossil](https://github.com/mpilhlt/fossil) and extended for archival material (`msDesc`, `correspDesc`, `facsimile`, diplomatic transcription), described in [docs/metadata-and-schema.md](docs/metadata-and-schema.md#the-tei-schema);
- **annotation guidelines**, [docs/guidelines.md](docs/guidelines.md), which also document how each form field maps to TEI.

The schema and guidelines are published at <https://mpilhlt.github.io/pte-plugins/archival-edition/>. Documents created before the move refer to the schema at `https://cboulanger.github.io/pte-edition-plugin/schema/tei-archival.rng` or `https://cboulanger.github.io/pte-plugins/archival-edition/schema/tei-archival.rng`; the plugin validates them with the bundled schema as well.

## Installation

Install the package into the editor's environment (see the [repository README](../../README.md#installing-plugins)). It needs plugin API 1.17 (metadata registry with form attributes, PDFs from images, the "Document from images" dialog, model resolution) and an LLM provider with vision models for the transcription, e.g. the `anthropic-llm` plugin:

```bash
uv pip install "pte-plugin-archival-edition @ git+https://github.com/mpilhlt/pte-plugins#subdirectory=plugins/archival-edition"
```

The package declares the editor versions and plugin API versions it works with in `pte-plugin.json`; an incompatible plugin is shown as "Incompatible" in the plugin manager and not loaded.

Configuration:

1. The transcription uses the provider and model chosen in the extraction options, among the models with image input of all configured providers; the default is the model of AI tools > Model. Providers that need the user's own key ask for it.
2. Optional: set `ARCHIVAL_EDITION_AUTHORITY` (or the config key `plugin.archival-edition.authority`) to the project responsible for the edition; it goes into `publicationStmt/authority`.

After a restart, "Archival Edition" appears in the Plugin Manager, the two extractors are offered in the extraction dialog and "Archival document from images…" in the menu of the upload button.

Besides the editor's own dependencies, the plugin needs PyMuPDF, which the package declares.

## User manual

The plugin adds the tutorial [Editing archival documents](src/pte_plugin_archival_edition/docs/archival-edition.md) to the Tutorials of the editor's user manual (`manual` in `pte-plugin.json`). It works through the upload dialog, the transcription, the review and the header editor with the example [examples/schlote-letter-1906](examples/schlote-letter-1906/README.md): the photographs of a handwritten letter from 1906 (CC0 1.0) and its description as a `description.json` draft. The screenshots in `docs/images/` were taken with this example and a canned transcription instead of a real model.

## Metadata mapping and TEI schema

[docs/metadata-and-schema.md](docs/metadata-and-schema.md) describes the field definitions, the conventions of the form, the XMP property and TEI location of every field, the mapping classes, the modules of the schema and what to change to adapt the plugin to another kind of material.

## How it works

```text
PDF ──► form pages (text layer) ──► form_parser.py ──► field values ──► header_builder.py ──► teiHeader
   └──► photo pages ──► transcriber.py (one model request per page, JPEG ≤ 2000 px,
                         with the form data and the end of the previous page as context)
                         ──► <pb/> + TEI blocks per page ──► text/body/div

"Document from images" dialog / bin/upload-images.py ──► form entries + photographs ──► core files.from-images job:
   PDF (photographs, XMP description from metadata.py, page labels) ──► archival-edition-embedded
   (description from the XMP instead of the form pages, all pages photographs) ──► TEI "Upload from images"
```

| File | Purpose |
| --- | --- |
| [plugin.py](src/pte_plugin_archival_edition/plugin.py) | Registers the extractors, the metadata fields, the upload method and the document rules provider (schema URL, guidelines) |
| [extractor.py](src/pte_plugin_archival_edition/extractor.py) | Assembles the TEI document (both extractors) |
| [metadata.py](src/pte_plugin_archival_edition/metadata.py), [tei_mapping.py](src/pte_plugin_archival_edition/tei_mapping.py) | The form fields in the editor's metadata registry: XMP properties (Dublin Core, else the namespace `https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/`, prefix `ae`), reading and writing each field in the TEI header, overrides of `core.title`, `core.authors`, `core.date` (the other core fields are derived for this variant, so that forms show only the form fields); form attributes: parts B-D shown by document type, fields kept for a batch |
| [description.py](src/pte_plugin_archival_edition/description.py) | Reads the description embedded in a PDF |
| [checks.py](src/pte_plugin_archival_edition/checks.py) | Checks of the form conventions (dates, person names, languages), shown as warnings before an upload |
| [fields.py](src/pte_plugin_archival_edition/fields.py), [values.py](src/pte_plugin_archival_edition/values.py) | Form fields and their conventions (`[inferred]`, `?`, dates, names) |
| [form_parser.py](src/pte_plugin_archival_edition/form_parser.py) | Reads the form's tables from the text layer, or asks the model for scanned forms |
| [header_builder.py](src/pte_plugin_archival_edition/header_builder.py) | Maps form fields to the TEI header |
| [transcriber.py](src/pte_plugin_archival_edition/transcriber.py), [prompts/](src/pte_plugin_archival_edition/prompts) | Page-by-page transcription with one repair round for malformed XML |
| [extensions/pb-sync.js](src/pte_plugin_archival_edition/extensions/pb-sync.js) | Autosearch fallback: the photographs have no text layer, so the PDF viewer scrolls to the page of the nearest preceding `<pb/>` (after the form pages). Needs the `pdfSearch.fallback` extension point of the editor |
| [extensions/tei-html-view.js](src/pte_plugin_archival_edition/extensions/tei-html-view.js), [static/archival-edition-to-html.xsl](src/pte_plugin_archival_edition/static/archival-edition-to-html.xsl) | Reading view in the XML editor's XSL viewer ("Archival edition (pages)"): the transcription as HTML, one box per page delimited by `<pb/>` |
| [schema/](schema) | Composable RNG source of the schema |

[examples/sample-letter.tei.xml](examples/sample-letter.tei.xml) shows the output for the test PDF (with a canned transcription instead of a real model).

[examples/schlote-letter-1906](examples/schlote-letter-1906/README.md) holds the photographs and the description of a real handwritten letter from 1906 (German Kurrent script with Chinese numerals, CC0 1.0), for the upload dialog and for the command line tool `upload-images`.

## Development

The tests run with the tests of the other plugins (see the [repository README](../../README.md#development)). The commands below run from this directory, with `PTE_ROOT` pointing to the editor checkout whose environment the plugins are installed into.

After editing anything in `schema/`, regenerate the flattened schema (written to `docs/schema/` and the plugin's `static/schema/`):

```bash
"$PTE_ROOT/.venv/bin/python" scripts/build_schema.py
```

Regenerate the example output after changing the extractor:

```bash
"$PTE_ROOT/.venv/bin/python" scripts/make_example_tei.py
```

The schema and guidelines are published to GitHub Pages from the `docs/` directory on the `main` branch, by the repository's [pages workflow](../../.github/workflows/pages.yml).
