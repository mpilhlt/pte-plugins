# RelaxNG Schema Generator Plugin

Generates a RelaxNG schema from the structure of the currently open TEI document.

## Features

- Collects all elements, their children and attributes used in the document
- Keeps namespace prefixes and declares the `xml` namespace for `xml:id` and similar attributes
- Makes attributes optional ("balanced" strictness), so the schema validates documents with a similar but not identical structure
- Downloads the schema as `<doc_id>-<variant>.rng`

## Usage

1. Open a TEI document
2. Open the "Tools" menu (wrench icon) of the toolbar
3. Select "Generate RelaxNG schema"
4. Click "Export" in the result dialog to download the schema

## Routes

- `GET /api/plugins/rng-converter/info` - Description page shown in the result dialog ([static/info.html](src/pte_plugin_rng_converter/static/info.html))
- `GET /api/plugins/rng-converter/download?file_id=<stable_id>&variant=<variant>` - Generate and download the schema. Checks collection access for the document.

## Implementation

- **Plugin file**: [plugin.py](src/pte_plugin_rng_converter/plugin.py)
- **Routes file**: [routes.py](src/pte_plugin_rng_converter/routes.py)
- **Schema generation**: [rng_generator.py](src/pte_plugin_rng_converter/rng_generator.py) (`generate_rng_schema()`, `SchemaAnalyzer`)
- **Tests**: [tests/](src/pte_plugin_rng_converter/tests/)

## Technical Details

- Category: `converter`
- Requires: Reviewer role or higher
- State parameters: `xml`, `variant`
