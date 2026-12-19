# GROBID plugin available without a server

The plugin reported itself unavailable when `plugin.grobid.server.url` was not set, so in the demo container (no GROBID server) the GROBID demo documents lost the plugin's annotation rules, schema, grobid-sync diagnostics and enhancements.

The plugin-level `is_available()` is removed. The extractor keeps its own `is_available()` (server URL from config or `GROBID_SERVER_URL`), so extraction is not offered without a server, and the server-dependent routes (training download, feature file reload) already answer with `server_not_configured`.
