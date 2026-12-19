# Extracting GROBID training data

[GROBID](https://github.com/kermitt2/grobid) recognizes the parts of a scholarly PDF with a series of models: one finds the header, the body and the references on each page, others then split the header into title, authors and affiliations or a reference into its fields. Each model learns from its own training data. With the GROBID extractor, you let GROBID produce training data for a PDF, correct it in the editor and download the corrected data to retrain GROBID.

## Before you start: setting up the GROBID server

The extractor needs a running GROBID server, which an administrator must set up first. Until then, **GROBID Extraction** is not offered in the extraction dialog, and **Download training data**, **Reload feature file** and writing text corrections into the PDF of segmentation documents report that no GROBID server is configured. Documents that already exist keep working without a server: their annotation rules, the schema, the check against the feature file and the enhancements stay available.

Administrators set up the server with **Configure GROBID server** in the **GROBID** section of the **Tools** menu (wrench icon):

- **Server URL**: the base URL of the GROBID server, for example `http://localhost:8070` or the URL of a Hugging Face Space (`https://<owner>-<space>.hf.space`). If the field is empty, the server uses the environment variable `GROBID_SERVER_URL`, if it is set.
- **Hugging Face Space**: for a server on a Hugging Face Space, its name (`owner/repo`). The editor then checks before each extraction whether the Space is sleeping. For `*.hf.space` URLs the name is usually found automatically.
- **Health check timeout** and **Extraction timeout**: how long the editor waits for the server, in seconds. Extracting a long PDF can take minutes.
- **Disable the training data cache**: every extraction then fetches new data from the server instead of reusing the data of an earlier extraction of the same PDF.

**Save** stores the settings and then checks the connection to the server. The dialog shows whether the server is ready or where the connection fails, for example because the host name cannot be resolved or the server refuses the connection. The settings apply at once; reload the page so that the extraction dialog offers the GROBID extractor.

## Choosing a variant and a flavor

Click one of the two buttons in the **Extraction** group of the toolbar (upload a new PDF, or extract from the current PDF) and choose **GROBID Extraction** as the extractor. Two more fields appear:

![The Extraction options dialog with the open list of variants: grobid.training.header.affiliation, grobid.training.header.authors, grobid.training.header.date, grobid.training.header, grobid.training.segmentation (checked), grobid.training.references and more; below it the field GROBID processing flavor with the value default](images/extraction-variants.png)

*The variants of the GROBID extractor.*

**Variant identifier** chooses the model whose training data you want:

| Variant | Training data for |
| --- | --- |
| `grobid.training.segmentation` | Dividing the pages into header, body, footnotes, references, page headers and footers |
| `grobid.training.header` | The fields of the header: title, authors, abstract, keywords and so on |
| `grobid.training.header.authors` | The names of the authors in the header |
| `grobid.training.header.affiliation` | Affiliations and addresses in the header |
| `grobid.training.header.date` | Dates in the header |
| `grobid.training.references.referenceSegmenter` | Splitting the reference section into single references |
| `grobid.training.references` | The fields of a reference: authors, title, journal, year and so on |
| `grobid.training.references.authors` | The names of the authors in references |
| `grobid.training.table` | Tables |
| `grobid.training.figure` | Figures |

The two variants `grobid.service.fulltext` and `grobid.service.references` produce no training data, but GROBID's normal result: the full text, or only the references, as a TEI document.

**GROBID processing flavor** chooses the version of the GROBID models to use. `default` are GROBID's standard models; `article/footnotes-refs` are models for articles that give their references in footnotes, as is common in law and the humanities. The flavor is stored in the document, so that the training data later goes into the right folder.

Each extraction creates a new document of the chosen variant for the PDF. Switch between the variants of a PDF with **Model Variant** in the toolbar. How to correct a document and make the corrected version the gold version is described in the [Extraction Workflow](https://github.com/mpilhlt/pdf-tei-editor/blob/main/docs/user-manual/extraction-workflow.md).

## Page breaks in segmentation documents

In segmentation documents, a page break element `<pb n="…"/>` marks where each PDF page starts. The editor uses them to divide the document into pages, for example in the review and when moving from page to page in the XML editor. The extractor inserts them automatically. Documents extracted with an older version of the plugin may lack them: add them with **Insert page breaks** in the **Enhance TEI** menu, as described in [How to use the LLM Reviewer with GROBID](llm-review-tutorial.md#2-segmentation-documents-add-the-page-breaks).

## Dashes in segmentation documents

GROBID replaces every dash of the PDF, such as `—` and `–`, with a hyphen `-`, and leaves out the space after it. For segmentation documents, the extractor puts the PDF's dashes and the spaces after them back, so that "— II." in the PDF does not become "-II." in the document. A dash is only restored if the text around it can be found exactly once in the PDF's text; otherwise GROBID's hyphen stays. The check against the feature file treats all dashes as hyphens, as GROBID does when it is trained.

## Reload feature file

Besides the training data, GROBID returns a *feature file* with the layout information of each word: on which page and line it stands, its font and so on. The editor keeps it and uses it to check your corrections: when the words of the document no longer match the words GROBID found in the PDF, for example because a word was deleted or typed in by accident, the XML editor marks the place with a warning.

When the feature file is missing, for example because the cache was cleared, the check and **Insert page breaks** do not work. The feature file is out of date when the text layer of the PDF has changed, for example after the text corrections of single pages were written into it, or when GROBID's models have been retrained or swapped. In these cases, reviewers can fetch it again: open the document and choose **Reload feature file** in the **GROBID** section of the **Tools** menu (wrench icon).

![The Tools menu with the sections Document rules, PDF text layer, GROBID (Download training data, Import training data, Reload feature file) and Schema](images/reload-feature-file-menu.png)

*Reload feature file in the Tools menu.*

A dialog first shows what the action does, which document it applies to, and whether the version of GROBID recorded in the document differs from the server's. Nothing happens until you click **Execute**; **Close** cancels.

![The confirmation page Reload GROBID Feature File with a note that the action only re-fetches the training data, never touches the annotation, and is used when the feature file is missing, the text layer of the PDF has changed or a GROBID model was retrained, a table with the document and variant, and the document revision label and current GROBID server revision, both 0707645](images/reload-feature-file-confirm.png)

*The confirmation before the feature file is reloaded.*

Reloading only replaces the layout information. Your annotations stay as they are, no new version is created, and the document is reloaded in the editor afterwards. The action is refused if the PDF was replaced after the extraction, for example by text recognition: the new PDF's layout no longer matches the text of the document, so the document has to be extracted again. A PDF into which the text corrections of single pages were written is not refused: the action then fetches the feature file of the corrected PDF (see the next section).

## Text corrections written into the PDF

When you write the corrections of a segmentation document into the text layer of its PDF with **Tools > Write text corrections to PDF**, the plugin fetches the feature file of the corrected PDF from GROBID, so that the check of your corrections and the page layout keep working. The document gets the labels of the new PDF; its annotations do not change.

The plugin first compares the new feature file with the lines of the document. If a line that matched the words GROBID found in the old PDF no longer matches, the corrections are refused, the lines are listed, and the PDF is not replaced. If the GROBID server cannot be reached, nothing is changed either.

**Write text corrections to PDF** for a single page (the button of a page in the LLM review) writes only that page's corrections and does not fetch a new feature file, which would take as long as for the whole document. Until the feature file is updated, the check shows one note per written page instead of warnings about the corrected words. To update it, run **Reload Feature File** (reviewers), or **Tools > Write text corrections to PDF** for the whole document, which also works when no corrections are left. Reload Feature File compares the new feature file with the lines of the document in the same way and refuses it if a line no longer matches; otherwise the notes and the warnings about the corrected words disappear.

Some changes cannot be written into the PDF, for example characters changed across the boundary of two words of the PDF, a removed line-break hyphen, or any change on a page without a text layer from text recognition. **Write text corrections to PDF** lists them, and the warnings about them stay, since the feature file only knows the text of the PDF. Their message says so: "The change cannot be written to the PDF (…), so reloading the feature file does not resolve it." A change that only removes or adds the space after the first word of a line, such as "( §" corrected to "(§", is not written either, but gets no warning.

## Downloading the training data

When the documents of a collection have been corrected and marked as gold, reviewers download them for retraining GROBID:

1. Choose the collection under **Collection** in the toolbar.
2. Choose **Download training data** in the **GROBID** section of the **Tools** menu (wrench icon).

The editor collects the gold version of each GROBID variant of each document in the collection, together with GROBID's feature files, and downloads them as a ZIP file. Its folders have the layout of GROBID's training data (`grobid-trainer/resources/dataset/`), sorted by model and flavor, so it can be unpacked there directly and the models retrained as described in the [GROBID documentation](https://grobid.readthedocs.io/en/latest/Training-the-models-of-Grobid/).

A progress indicator shows the documents being processed. If GROBID cannot process some documents, the download contains the others and a file `skipped-documents.txt` that names the skipped documents and the reason, and a message names them too.

## Importing training data

Reviewers can import existing GROBID training data, for example a corpus from GROBID's repository, so that it can be reviewed and corrected in the editor. Choose **Import training data** in the **GROBID** section of the **Tools** menu and upload a ZIP file that contains:

- the PDFs, named `{name}.pdf`,
- the annotations, named `{name}.training.{model}.tei.xml` (for example `{name}.training.segmentation.tei.xml` or `{name}.training.references.referenceSegmenter.tei.xml`),
- the feature files, named `{name}.training.{model}` without an extension.

These are the file names that GROBID gives the training data it creates. The files can be in any folder. Text and TSV files, such as a README, are ignored. In the form, choose the collection to import into (it must exist and be part of a project you are a member of, so create it first if needed) and the flavor of the training data, and enter the GROBID revision that the feature files were computed with, if you know it. Without a revision, the documents are labeled `imported`.

Each annotation becomes the gold version of its document and variant. If the document already has a gold version of that variant, the annotation is imported as a new version instead. The imported feature files are used like the ones of an extraction: for checking corrections, for page breaks, which are inserted into segmentation documents during the import, and for the training data download. A document is skipped, and the form tells you why, if its PDF is missing from the ZIP file or if the collection already has a different PDF for it.
