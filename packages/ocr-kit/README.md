# ocr-kit

Text recognition for PDFs, and checks of their text layer, as a package that several applications can share. [PDF-TEI-Editor](https://github.com/mpilhlt/pdf-tei-editor) and [Bibliograph](https://github.com/cboulanger/bibliograph) use it.

The library knows neither a web framework nor a database nor jobs. The application says which file to read and where to write the result, and passes in functions that show the progress and cancel a run.

| Module | Content |
| --- | --- |
| `base` | `OcrEngine`, the base class of an engine, with the description of its options, and `OcrUserError` |
| `ocrmypdf` | `OcrmypdfEngine`, with OCRmyPDF and Tesseract. Needs the extra `ocrmypdf` |
| `text_quality` | `analyze_text_layer()`: is there a text layer, and is it usable? |
| `layout_check` | Compares the text layer with the words that an engine recognizes on the page |
| `progress` | `progress_reporter()`, to receive the progress of a run and to cancel it |
| `messages` | Messages with a code, parameters and an English text. Applications can translate the code |
| `languages` | Codes of languages: `de` and `zh-Hans`, from `deu`, `ger` and others |

## Use

```python
from ocr_kit import analyze_text_layer, progress_reporter
from ocr_kit.ocrmypdf import OcrmypdfEngine

if analyze_text_layer(path).status == "missing":
    engine = OcrmypdfEngine()
    with progress_reporter(show_progress, check_cancelled):
        result = engine.recognize(path, target, ["de", "en"], {})
    print(result.message)
```

`recognize()` blocks, so call it in a thread. `check_cancelled` raises an error that is only a `BaseException`, such as `JobCancelled` of fastapi-jobqueue.

## The engine

`OcrmypdfEngine` needs the program `tesseract` with its languages, and Ghostscript (`gs`) to replace a damaged text layer without turning the pages into images. On Debian these are the packages `tesseract-ocr`, `tesseract-ocr-<language>` and `ghostscript`. `is_available()` says whether it can run.

It chooses what to do from the state of the text layer: read only pages without text, replace an old recognition, or replace damaged text. It also corrects footnote numbers that Tesseract has read as punctuation. The best models of Tesseract are used if they are in the subdirectory `best/` of its directory of languages and the option `model` says so.

## Tests

```bash
uv run --isolated --package ocr-kit --extra ocrmypdf --with pytest pytest -q -c /dev/null packages/ocr-kit/tests
```

Tests that need `tesseract`, `gs` or `pdftotext` are skipped where these are missing.
