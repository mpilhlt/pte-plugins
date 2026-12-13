# Collection Coverage Overview Plugin

Backend plugin that shows gold-standard coverage and annotation lifecycle progress for every collection/variant combination the current user can access.

## Features

- One row per collection and annotation variant, with document count, gold-standard count and average lifecycle progress
- Summary figures: collections in scope, documents tracked, combinations, rows needing attention
- Facet filters for collection and variant, and a "needs attention only" toggle (low average progress or no dominant lifecycle stage)
- "Open progress" link per row that shows the [Annotation Progress](../annotation-progress/README.md) view for that collection and variant in the same dialog, with a Back button to the overview (in a window of its own, the overview opens it in another window); rows without a variant show the documents without a variant
- CSV export of the full, unfiltered overview

## Usage

1. Open the "Reports" menu (chart icon) of the toolbar
2. Select "Collection coverage"

The view is not scoped to the currently selected collection or document.

## Routes

- `GET /api/plugins/collection-overview/view` - HTML page shell
- `GET /api/plugins/collection-overview/data` - Rows and lifecycle order as JSON
- `GET /api/plugins/collection-overview/export` - CSV download (`collection-coverage-overview.csv`)

## Implementation

- **Plugin file**: [plugin.py](src/pte_plugin_collection_overview/plugin.py)
- **Routes file**: [routes.py](src/pte_plugin_collection_overview/routes.py)
- **View**: [static/view.html](src/pte_plugin_collection_overview/static/view.html), [static/view.js](src/pte_plugin_collection_overview/static/view.js), [static/styles.css](src/pte_plugin_collection_overview/static/styles.css)
- **Tests**: [tests/test_collection_overview.py](src/pte_plugin_collection_overview/tests/test_collection_overview.py)

## Technical Details

- Category: `collection`
- Requires: User role or higher
- Depends on: `annotation-progress`
- State parameters: none
- Accessible collections are resolved via project membership (`get_user_collections()`)
- Row data comes from `build_overview_rows()` in `src/pte_plugin_collection_overview/statistics.py`; lifecycle stages come from the `annotation.lifecycle.order` config key
