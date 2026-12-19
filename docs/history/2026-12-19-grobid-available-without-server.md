# GROBID plugin available without a server

The plugin reported itself unavailable when `plugin.grobid.server.url` was not set, so in the demo container (no GROBID server) the GROBID demo documents lost the plugin's annotation rules, schema, grobid-sync diagnostics and enhancements.

The plugin-level `is_available()` is removed. The extractor keeps its own `is_available()` (server URL from config or `GROBID_SERVER_URL`), so extraction is not offered without a server, and the server-dependent routes (training download, feature file reload) already answer with `server_not_configured`.

## Configuring the server in the editor

Since the plugin is always active, administrators set up the server in the editor instead of an environment variable: the frontend extension `grobid-config.js` adds **Configure GROBID server** to the GROBID section of the Tools menu (admins only). Its dialog edits all `plugin.grobid.*` config keys through `/api/v1/config/set`, validates the URL, the Space name and the timeouts, and after saving runs the existing admin-only `GET /api/plugins/grobid/diagnostics` against the saved settings and shows the first failing check. A route that checks a URL before it is saved was left out: it would make the server request an arbitrary URL from a request parameter (server-side request forgery). The tutorial "Extracting GROBID training data" says that an administrator must set up the server first.

## Core E2E suite with an active GROBID plugin

The editor's E2E suite (run by this repository's CI with all plugins installed) had only run with the GROBID plugin unavailable. With it active, its document rules provider handled the GROBID fixtures: the document-rules drift check opened "Document rules outdated" over the page after loading (the fixtures have no `editorialDecl`) and resolved the rule refs against GitHub, blocking the server, and the rule editor reported the refs of the two-layer fixture (`ident="GROBID"`) as behind upstream. Fourteen tests failed. The editor's shared E2E fixture now answers the refresh preview with "nothing to change" in every browser context, and the two-layer fixture uses a test-only extractor ident (mpilhlt/pdf-tei-editor#1277).
