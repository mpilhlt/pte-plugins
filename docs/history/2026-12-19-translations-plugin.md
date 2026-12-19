# Translations plugin: phases 2 and 3

Implementation of the spec in mpilhlt/pdf-tei-editor#1261 (spec: `docs/history/2026-12/2026-12-18-translation-plugin-spec.md` in the core repository). Needs the core with plugin API 1.26 (catalog sources, review status files, instance catalogs, validation, `translator` role).

## Built

- `plugins/translations`: backend plugin with one page (overview by catalog and language, editor with table and detail panel as in concept 2), the workspace store, publishing on the instance (admins), ZIP export in repository layout, import of i18next JSON as drafts, and the draft job `translations.draft`.
- Review status files `locales/status/de.json` for the German catalogs of all plugins, written with `scripts/dev/i18n-mark-reviewed.js --locale de --root .` of the core (German was approved on 2026-12-17). They reach instances with the next release of each plugin.

## Decisions and differences from the spec

- The plugin is visible only to the roles `translator` and `admin` (`required_roles`), and every route requires one of them; publishing requires `admin` (Christian, 2026-12-18).
- The menu entry is in the Admin group (category `admin-system`), as the spec says. A translator who is not an admin therefore sees the Admin button with this one entry.
- Model of the draft job: the page cannot read the model chosen in the main window for the session, so the draft dialog lists the models the user may use and preselects the instance default.
- The glossary is stored per instance (`data/plugins/translations/glossary/<locale>.txt`); proposing it upstream with the catalogs (`docs/i18n/<locale>/glossary.json` in the core) belongs to phase 4.
- Keys with a plural suffix whose English catalog has no `_other` form (e.g. `delete.done_one` / `delete.done_many` in `file-selection-drawer`) are treated as separate plain messages, not as plural forms; their placeholders differ.
- The page calls its routes with same-origin `fetch()` (cookie and sandbox client header), not `sandbox.callPluginApi()`, so that error details (conflicts) and the ZIP download reach it, also in a window of its own.

## Next

Phase 4: generic pull request helper in the core (C5) and the "Propose upstream" dialog with the three-way merge per key and PR tracking.
