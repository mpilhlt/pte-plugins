# PyMuPDF 1.28.2 → 2.2 (Dependabot PR #993): assessment

Date: 2026-12-02. Sources: `changes.txt` from the pymupdf 2.2 sdist, the installed 2.2 wheel, and side-by-side runs of 1.28.2 and 2.2 in separate venvs.

## What 2.x actually is

- MuPDF stays on the 1.28 line (2.2 bundles MuPDF 1.28.6, 1.28.2 bundled 1.28.2). The major version marks packaging, not an API rewrite.
- `pymupdf-layout` (ONNX layout model) and `pymupdf4llm` are now hard dependencies of `pymupdf`. New transitive packages: `onnxruntime`, `networkx`, `flatbuffers`, `protobuf`, `psutil`, `tabulate`, `pyyaml`.
- Installed size: 64 MB (1.28.2) → 257 MB (2.2) of site-packages, of which onnxruntime is 73 MB and the layout model 50 MB.
- Python 3.11–3.15 (we use 3.13).
- `import fitz` warns with `FutureWarning`; we only use `import pymupdf`.
- 2.2: `get_text()` raises on an unknown option instead of falling back to "text". We only pass valid options.
- License unchanged: AGPL / Artifex commercial.

## Where pymupdf is used

| Place | Use | Affected? |
| --- | --- | --- |
| core runtime (`fastapi_app`) | none: OCR, text layer, text corrections, page images use ocrmypdf, pikepdf, pypdfium2, pypdf, pdfminer | no |
| core dev group | `tests/unit/fastapi/test_text_layer.py`: `get_text()` words/rawdict to check written text layer | no (CI green) |
| llamore (llamore-extractor plugin, in `default` extras) | `page.get_pixmap(dpi=…)` only | no; benefits from render hang fixes #5082, #5125 |
| archival-edition plugin | `get_text`, `get_pixmap`, `find_tables()` for the description form | yes, see below |
| OCR / text corrections / PDF info dialog | do not use pymupdf | no |

## Behavior changes that tests do not catch

1. **`find_tables()` now runs the ML layout model by default.** `use_layout=True` already existed in 1.28.2 but was a no-op without `pymupdf-layout`; in 2.x that package is always installed. Effects in archival-edition `parse_form_tables()`:
   - Results identical on both fixtures (sample-letter, schlote-letter-1906).
   - Per page ~0.06 s → ~0.33 s, first call ~0.7 s (model load); whole fixture run ~1 s → ~4–5 s.
   - Process RSS 57 MB → 286 MB once the model is loaded, and it stays loaded in the server worker.
   - If the model finds no table on a page, `find_tables()` returns nothing, even if ruled lines exist. A form whose table the model misses would silently yield no fields.
   - It also globally sets `TOOLS.unset_quad_corrections(True)`, which can change character box heights for later `get_text()` calls in the same process. No difference observed on the fixtures.
   - With `find_tables(use_layout=False)`, 2.2 returns identical fields, runs faster than 1.28.2 (~0.65 s) and RSS stays at 57 MB.
2. **Docker image size.** The Dockerfile's `uv sync --frozen` installs the dev group, and the `default` extras include llamore-extractor, so pymupdf is in every image. Expect roughly +190 MB.
3. Changes to redaction, `clean_contents`, incremental save, fonts, metadata, widgets and TOC do not touch our code (we do not call those APIs).

## New features

Candidates for later use are collected in mpilhlt/pdf-tei-editor#1027.

## Recommendation

- Merging #993 is safe functionally.
- archival-edition uses `page.find_tables(use_layout=False)` (this change): same results, keeps table detection deterministic, avoids loading the ONNX model into server workers. Its `pymupdf` requirement is raised to `>=1.28.2`, the first release with the `use_layout` parameter.
- Accept the image size increase or, if it matters, keep `<2` for now; 2.x cannot be installed without onnxruntime.
