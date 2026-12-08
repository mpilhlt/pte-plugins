# Annotation Review Plugin

Reviews the annotations in the open TEI document against the annotation rules the document itself links to, using a large language model (LLM). Suggestions appear as highlighted passages in the XML editor; each has a "Propose fix" action that shows the change in the merge view. Nothing is changed unless the user accepts a fix.

## For site admins and maintainers

### What it contributes

- A **Review document annotations** item in the AI tools menu (under "Annotation"). It always reviews the whole document with the model selected in **AI tools > Model**, also while node navigation has selected a node. It is enabled only when the open document's `teiHeader/encodingDesc/editorialDecl` contains a rule reference with `subtype="machine"` (a link to a machine-readable rules file, usually raw Markdown). Otherwise it is disabled and a tooltip explains why.
- An **Annotation auto-review** button on the focused node in the XML editor's focus mode, which reviews only that node, without a confirmation dialog. Reviews of different nodes can run at the same time, each with its own progress widget: the button is disabled and shows a spinner only on a node that is being reviewed, and on all nodes while the whole document is reviewed (this needs an editor that supports disabled focus actions, pdf-tei-editor#948). The menu item is disabled while any review of the document runs. A node review replaces only the earlier suggestions inside that node.
- A confirmation dialog naming the provider/model that will be used, then a progress widget (minimizable, with a cancel button) that shows "part i of n" while the document is reviewed piece by piece.
- Suggestions as info-level diagnostics in the diagnostics drawer and the editor gutter, merged with the TEI validation diagnostics. Each carries the model's rationale and a "Propose fix" button; checked suggestions can also be applied in one go with the drawer's **Apply** button, or dismissed.
- A per-tab session cache of the suggestions (browser session storage, keyed by document): after a page reload or after switching documents and back, the suggestions of the document are shown again without a new review. Suggestions whose quoted text no longer occurs exactly once in the loaded document are dropped, so applied ones are removed from the cache; dismissed ones are removed too. The cache is gone when the tab is closed.

**Zone documents** (variants whose extractor declares `zoneLabels`, such as GROBID's `grobid.training.segmentation`) are reviewed by page (`zones.py`, editor plugin API 1.5): the model gets windows of two whole pages of the document's line layout as numbered lines with zone labels and layout hints, plus five lines of context, and answers with a JSON list of label changes (`{"lines": "0413-0420", "label": "body", "rationale": ...}` or `{"line": "0412", "pieces": "[page]12 [note:headnote]...", "rationale": ...}`). Changes outside the window, with unknown labels, changed text or without effect are dropped. The server turns each change into a suggestion of the usual form, whose quoted text runs from the zone tags before the changed lines to those after them, widened until it occurs only once; suggestions whose texts touch are merged. Every page of a reviewed window is marked in review mode. **Annotation auto-review** in focus mode on a zone reviews the pages the zone lies on. Without the layout (no cached feature file of the document's extraction), the menu item and the focus action are disabled with the reason as tooltip.

The rules to review against are taken from the document, not from server configuration: every `editorialDecl` category with a machine-readable ref is fetched (via the shared rule cache in `data/annotation-rules/cache`) and included in the prompt.

### Requirements

- At least one LLM provider must be configured. Providers are separate plugins that register with the core LLM registry:

  | Provider | Plugin | Secret |
  | --- | --- | --- |
  | KISSKI Academic Cloud | `kisski` | `KISSKI_API_KEY` |
  | Anthropic Claude | `anthropic_llm` | `ANTHROPIC_API_KEY` |
  | Google Gemini | `google_llm` | `GEMINI_API_KEY` |

- The server must be able to reach the URLs of the rule files (see [Security](#security)).

### Choosing and restricting models

The administrator page [LLM Reviewer: models and cost](src/pte_plugin_annotation_review/docs/models-and-cost.md) in the editor's user manual (section "Choosing a language model", `manual` in `pte-plugin.json`, admins only) describes the default model, which models users can use, the include/exclude filters, cost and duration, and what to tell users when a review fails. The model is chosen in the **AI tools > Model** menu (core `inference-settings` plugin); non-admins can only select free models plus the default, which the `/review` route enforces on the server.

Config keys (all under `config.json`, editable in the Configuration Editor):

| Key | Env var | Meaning |
| --- | --- | --- |
| `llm.default-model.provider` / `.model` | `LLM_DEFAULT_PROVIDER` / `LLM_DEFAULT_MODEL` | Default model for everyone |
| `llm.model-filter.include` | `LLM_MODEL_FILTER_INCLUDE` | If set, only matching models are listed and usable |
| `llm.model-filter.exclude` | `LLM_MODEL_FILTER_EXCLUDE` | Matching models are never listed or usable; wins over include |

Long documents are reviewed in chunks of about 8000 characters, one LLM call per chunk, sequentially, with the rule excerpts sent with every chunk.

### Security

The rule URLs come from the (client-supplied) document, so the server fetches them defensively: only `http`/`https`, the host must resolve to a globally routable address (no loopback, private, link-local or CGNAT ranges), and redirects are not followed. A known residual risk is DNS rebinding (the address is checked at request time, not pinned at connect time).

### Failure behavior

- The provider is unreachable or rejects the request (overload, rate limit, invalid model): the review stops with an error naming the failing part; suggestions from earlier parts stay visible. The user can simply run the review again.
- The model returns something that is not a JSON list: the review fails with the error "The model did not return a valid JSON list, and it could not be repaired (response starts with: …)" (earlier versions said "…a valid JSON list of findings…"). A response cut off mid-list keeps the complete suggestions and logs a warning.
- Suggestions whose quoted text does not occur exactly once in the document (or, when reviewing a single node, in that node) are dropped (logged as a warning, with the count of kept versus returned suggestions per chunk in `app.log`).

### Tests

```bash
uv run --project "$PTE_ROOT" python -m pytest plugins/annotation-review/src/pte_plugin_annotation_review
node --test plugins/annotation-review/src/pte_plugin_annotation_review/tests/annotation-review.test.js
```

The extension tests are not picked up by `npm run test:unit:js` and therefore not run in CI.

## For developers

### Layout

```text
annotation_review/
  plugin.py                    Plugin class; registers the frontend extension
  routes.py                    POST /plan and POST /review
  review_logic.py              text extraction, rule gathering, review orchestration
  chunking.py                  splits <text> into review-sized raw substrings
  prompts.py                   prompt building and finding validation
  zones.py                     page-window review of zone documents
  extensions/annotation-review.js   frontend extension (menu, progress, unit review marks)
  tests/                       Python unit tests and the extension's node tests
```

The design rationale is in `docs/superpowers/specs/2026-09-24-llm-annotation-review-design.md` (Parts C to F).

### Request flow

```text
AI tools > Review document annotations
  -> confirm dialog (model label)
  -> POST /plan {xml}                       -> {chunk_count}
  -> for i in 0..n-1:
       POST /review {xml, provider_id, model_id, chunk_index: i}
         check_model_access()               (filter, free/default rule)
         extract_text_content(xml)          raw <text>...</text> substring
         split_into_chunks() -> chunk i
         gather_rule_excerpts(xml)          one excerpt per category
         complete_with_retry(...)           core: LLM call, one retry if all dropped
           validate_findings(raw, whole <text>)
       -> {findings, chunk_count}
       extension merges diagnostics after each chunk
```

The frontend drives the loop and sends the full (possibly unsaved) editor content with every call, so the backend is stateless. `/plan` only counts chunks, which lets the progress bar be determinate from the start.

### Key design points

- **Raw substrings, not re-serialization.** `extract_text_content()` validates the XML with lxml but returns the `<text>` element exactly as it appears in the request string, and `split_into_chunks()` only cuts that string. A finding's `old` snippet therefore matches the editor's text byte for byte, which the frontend relies on to place highlights.
- **Chunking.** `split_into_chunks()` tokenizes tags with a regex, computes the element depth at every closing tag, and picks the shallowest depth at which every unit fits `CHUNK_MAX_CHARS`; units are then packed greedily. Concatenating the chunks yields the input. An oversized unit stays whole. Chunks may start or end with unbalanced tags, which the prompt mentions.
- **Anti-hallucination validation.** A finding is kept only if it is an object with string `old`, `new` and `rationale`, and `old` occurs exactly once in the whole `<text>` (not only in the chunk, because the editor needs a unique location). When a single node is reviewed (`scope`), `old` must occur exactly once in that node instead; if the node shares that text with another element (the same reference cited twice), `old` and `new` are widened with the node's surrounding characters until `old` is unique in the document. A finding that would wrap the whole content of an element in another element of the same name (e.g. `<author><author>...</author></author>`, when the model proposes to "add" an annotation that is already there) is dropped too. Everything else is dropped and logged. The system prompt asks for the smallest unique snippet, verbatim, and one non-overlapping finding per problem.
- **Tolerant parsing** (core, `fastapi_app/lib/llm/json_response.py`). `extract_json_list()` finds a JSON list anywhere in the response (markdown fences, prose), fixes unescaped double quotes (typically in XML attribute values such as `unit="issue"`) and invalid backslash escapes inside strings, and recovers the complete objects of a list cut off by the output token limit. No list at all raises `UnusableResponseError`, which is a failed review, not "no issues".
- **Retry** (core, `fastapi_app/lib/llm/review_call.py`). `complete_with_retry()` calls the model and, if every finding (or zone change) it proposed was dropped, calls it once more with `build_retry_note()` (or `zones.build_retry_note()`) appended to the prompt.
- **Error mapping** (`routes.py`, with core's `llm_http_error()` from `fastapi_app/lib/llm/http_errors.py`): 404 unknown provider, 403 model not permitted, 422 malformed XML or no machine rules or bad `chunk_index`, 429 rate limit, 502 for provider failures (`LLMProviderError`, `requests` errors, unusable response).
- **Page windows** of zone documents: `window_lines()` and `window_range()` of core's `fastapi_app/lib/tei/zone_lines.py`.
- **Blocking work off the event loop.** Rule fetching (`requests`, DNS) runs in `asyncio.to_thread`.

### Frontend extension

`extensions/annotation-review.js` is transformed into an IIFE by the frontend-extension mechanism (imports are stripped, only the default class is registered; see `docs/development/frontend-extensions.md`), and it extends `FrontendExtensionPlugin`. Dependencies it uses through `getDependency()`: `xmleditor`, `tools`, `lint-utils`, `tei-utils`, `sl-utils`, `dialog`, `progress`, `inference-settings`, `session-storage`, `llm-findings`.

The display of the findings is core's `FindingsDisplay` of `app/src/modules/llm-findings.js` (shared with other LLM reviews), which the extension creates on first use and attaches in `start()`; it also provides `locateFinding()` and `buildModifiedText()`.

- `review(override, hooks)` runs `/plan` and the chunk loop and returns all findings (or null after a notified failure); `hooks.onStart`, `hooks.onProgress` and `hooks.isCancelled` let `runReview()` drive the progress widget.
- `runReview()` shows the confirmation, creates the progress widget with an `onCancel` callback, displays findings incrementally, and reports the result.
- **Diagnostics merging** (`FindingsDisplay`). CodeMirror keeps a single global diagnostic set that each `setDiagnostics` replaces. The extension tags its diagnostics `source: 'annotation-review'` and merges them with the foreign ones through `app/src/modules/lint-utils.js` (`applyMergedDiagnostics`). When another source (TEI validation) replaces the set, the extension re-merges from an update listener, deferred with `setTimeout` because dispatching inside a listener is illegal. The diagnostics drawer is expanded only for the first batch of findings and when cached findings are restored.
- **Stale findings** (`FindingsDisplay`). After document edits (debounced 300 ms), findings whose `old` no longer occurs exactly once, for example after an accepted fix, are dropped.
- **Propose fix.** `buildModifiedText()` builds the document text with only that finding applied and passes it to `xmleditor.showMergeView()`.
- The exported helper `unitMarksForChunk` is pure and unit-tested without a DOM; it takes core's `locateFinding` as its first argument. The extension's node tests load `llm-findings.js` from the editor checkout through `scripts/core.js` and register it as the `llm-findings` dependency.

### Related core pieces

- `fastapi_app/lib/llm/` - provider registry, `LLMModel` (with `free`), `LLMProviderError`, model filter, default model, `check_model_access()`.
- `fastapi_app/routers/llm.py` - `GET /api/v1/llm/providers`, `GET`/`PUT /api/v1/llm/default-model`.
- `app/src/plugins/inference-settings/plugin.js` - the AI tools > Model menu, default vs. session model, `getDefaultModel()` and `getModelLabel()`.
- `app/src/plugins/progress/plugin.js` - the progress widget (`show`, `setValue`, `setLabel`, `hide`, `onCancel`).
- `fastapi_app/lib/utils/annotation_rules_utils.py` - `extract_annotation_rule_refs()` and `fetch_rule_excerpt()`.

### Extending

- **New provider:** implement `LLMProvider` in its own plugin and register it in the registry; set `free` on each `LLMModel`. No change is needed here.
- **Chunk size:** `CHUNK_MAX_CHARS` in `chunking.py`. Smaller chunks give faster, shorter responses and more calls.
- **Prompt changes:** `build_system_prompt()` in `prompts.py`; keep the "verbatim and unique" contract, because the validation depends on it.
