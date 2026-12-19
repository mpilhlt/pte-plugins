# Translations plugin: phases 2 to 4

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

## Phase 4: upstream pull requests

Needs the core with plugin API 1.27 (mpilhlt/pdf-tei-editor#1267: generic GitHub pull request helper moved out of the document rules, updating an open pull request with a merge commit).

- "Propose upstream…" in the editor opens a dialog with one card per repository: changed files, counts of new, changed and removed messages, conflicts with a choice per message, editable title and description, and "Open pull request".
- Three-way merge per key: base is the shipped catalog, ours the workspace, theirs the upstream file at the head of the target branch. Keys removed upstream are dropped; new upstream keys stay. Files are written in the key order of the upstream English catalog with the indentation of the upstream file.
- Branch `pdf-tei-editor/i18n-<locale>-<user>`; a second proposal adds a merge commit to it and updates the open pull request instead of force-pushing. The merge is computed again when the pull request is opened, and the base head is checked once more before the commit; if it moved in between, the request fails and the user tries again.
- Title: `feat(i18n): add <Language> translation (draft)` for a new language, `fix(i18n): update the <Language> translation` otherwise. In pte-plugins, the release filter counts an `i18n` commit for every plugin whose files it changes (Christian, 2026-12-19: listing all plugin ids in the scope made titles of several hundred characters).
- Without a stored GitHub token the routes answer 428 and the dialog asks the user to store one under "GitHub" in their API keys.

## Tutorial in the user manual

`docs/translation-tutorial.md` (manifest `manual`, slot `tutorials`, roles `translator`; admins see it too) walks a translator through adding a language with a model draft, correcting and reviewing, publishing on the instance (admin), proposing upstream and keeping the language up to date. Screenshots taken on a local instance with a demo model provider that answers Spanish for the Bookmarks catalog; the propose dialog was shown with a mocked preview (no GitHub token).
