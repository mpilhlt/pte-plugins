# Translations Plugin

Backend plugin for translating the interface of the PDF-TEI-Editor: edit the catalogs of the application and of its plugins, draft new languages with a language model, try them on the instance and propose them to the upstream repositories as pull requests. Design: [mpilhlt/pdf-tei-editor#1261](https://github.com/mpilhlt/pdf-tei-editor/issues/1261).

Only users with the role `translator` or `admin` see the plugin and may use its routes. The plugin adds the `translator` role to `roles.json` when it starts.

## Features

- **Overview**: every catalog (application, server, plugins) by language, with the share of reviewed, draft, outdated and missing messages and the number of changes made on this instance. A click on a cell opens the editor.
- **Editor**: catalogs with progress in a sidebar; a table of the messages with English, translation and state, filtered by state, text and "changed here"; a detail panel with the English text (and the English text a translation was made from, if it is outdated), placeholder chips, one field per plural category of the language (`Intl.PluralRules`), neighbouring messages and the actions "Mark reviewed", "Mark as draft", "Revert to shipped" and "Redraft".
- **Workspace**: every edit is stored at once on this instance, with user and time. The catalog checks of the core (placeholders as in English) run on every edit; an invalid message is not stored. Two translators editing the same message: the later save gets the other version and can keep its own. A manual edit is `reviewed`, a text of the model or an import is `draft`.
- **Drafts by a language model**: "Add language…" and "Draft with model…" start a job that sends the missing (or outdated, or selected) messages in batches of up to 60 messages to the chosen model, with the form of address, a glossary, notes and optionally a reference translation. Answers are checked like manual edits; invalid ones are retried once, batches that fail at the provider are split. Results are stored as drafts; messages a person wrote or reviewed are not replaced, except by "Redraft" on selected messages. Calls appear in the inference usage statistics as feature `translations`.
- **Publish on this instance** (admins): writes the messages of a language that differ from the shipped ones to the instance catalogs (`data/locales/`), which the editor serves over the shipped catalogs. After a reload, users see the language in the language chooser. "Unpublish" removes them.
- **Export ZIP**: the catalog file and the review status file (`locales/status/<locale>.json`) of each changed catalog, in the layout of its repository (`<owner>/<repo>/<path>/`), ready to be copied into a checkout.
- **Propose upstream**: one pull request per repository with the changed catalogs, their review status files and, for the core, the glossary (`docs/i18n/<locale>/glossary.json`). Each message is merged in three ways: the version shipped with the instance, the workspace and the current upstream file. A message changed both here and upstream is shown as a conflict, and the translator chooses which version to keep. The pull request is opened with the GitHub token the user stored in their secrets (the same one the document rule editor uses), from a fork if the user cannot push to the repository. A second proposal for the same language updates the open pull request. The core repository is targeted at `devel`, other repositories at their default branch; the config key `plugin.translations.target-branch.<owner>/<repo>` overrides it. The dialog lists earlier proposals with their state.
- **Import**: an i18next JSON catalog for the catalog open in the editor; its valid messages become drafts.
- After an upgrade that ships a message unchanged, the plugin removes it from the workspace and the instance catalogs on start.

## Usage

1. Open the "Admin" menu of the toolbar
2. Select "Translations"; "Open in window" gives the editor the whole screen

The tutorial [How to translate the PDF-TEI Editor into a new language](src/pte_plugin_translations/docs/translation-tutorial.md) is listed under "Tutorials" in the user manual for translators and administrators.

## Routes

All under `/api/plugins/translations`:

- `GET /view` - the page
- `GET /overview` - catalogs with counts per language
- `GET /catalog?namespace=&locale=&plurals=` - rows of the editor
- `PUT /message`, `POST /state`, `POST /revert` - edit the workspace
- `POST /publish`, `POST /unpublish` - instance catalogs (admins)
- `GET /export?locale=` - ZIP; `POST /import` - import as drafts
- `GET /glossary`, `PUT /glossary` - glossary of a language
- `GET /models` - models for drafts
- `GET /proposal?locale=`, `POST /proposal` - preview and open the pull requests; `GET /proposals` - earlier proposals with their state
- `POST /draft`, `GET /draft/{job_id}`, `POST /draft/{job_id}/cancel` - draft job (`translations.draft`)

## Implementation

- **Plugin file**: [plugin.py](src/pte_plugin_translations/plugin.py)
- **Routes**: [routes.py](src/pte_plugin_translations/routes.py)
- **Workspace store**: [workspace.py](src/pte_plugin_translations/workspace.py) (`data/plugins/translations/workspace/<locale>/<namespace>.json`)
- **Catalog views, publishing, export, import**: [catalogs.py](src/pte_plugin_translations/catalogs.py)
- **Upstream merge and pull requests**: [upstream.py](src/pte_plugin_translations/upstream.py) (proposals recorded in `data/plugins/translations/proposals.json`)
- **Draft job**: [drafting.py](src/pte_plugin_translations/drafting.py)
- **Page**: [static/view.html](src/pte_plugin_translations/static/view.html), [static/view.js](src/pte_plugin_translations/static/view.js), [static/styles.css](src/pte_plugin_translations/static/styles.css)
- **Manual page**: [docs/translation-tutorial.md](src/pte_plugin_translations/docs/translation-tutorial.md), screenshots in `docs/images/`
- **Tests**: [tests/](src/pte_plugin_translations/tests/)

## Technical Details

- Category: `admin-system`
- Requires: role `translator` or `admin`; publishing requires `admin`
- Plugin API: 1.27 (catalog sources, review status, instance catalogs, validation, GitHub pull requests)
