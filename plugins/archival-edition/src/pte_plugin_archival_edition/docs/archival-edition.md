# Editing archival documents

The archival edition turns photographs of archival documents, such as letters, postcards, telegrams, conference programs, manuscripts and notes, into a TEI edition. You describe the document in a form, and a vision model transcribes the photographs page by page, diplomatically and in the languages of the document. You then check and correct the transcription in the editor.

There are two ways to start: upload the photographs and fill in the description in the editor, or prepare a PDF that starts with the filled-in Word form.

## Uploading photographs

Open the menu of the caret next to the upload button in the **Extraction** group of the toolbar and choose **Archival document from images…**. The page shows the description form of the [Document Description Form](https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/src/pte_plugin_archival_edition/tests/fixtures/document-description-form.docx) on one page, with the photographs at the top:

![The upload page: the collection, the photographs card with three photographs labelled 1r, 1v and 2r, links to the sections A1 to A7 and B of the form, and the fields of section A1 with their help texts; at the bottom the buttons New document from this one, Save draft and Create PDF and TEI](images/upload-page.png)

*The upload page with the photographs of a letter and the start of the description.*

1. Choose the collection of the new document.
2. Drop the photographs, or a ZIP archive of them, on the photographs card. Put them in reading order (drag them or use the arrows, or **Sort by name**), rotate them where needed and check the page labels: the scheme `1r, 1v, 2r, 2v …` fits leaves written on both sides; you can type in other labels, such as `1v-2r` for a photographed opening. The labels become the page labels of the PDF and the `n` of the page breaks in the TEI.
3. Fill in the form as on paper. Part B, C or D appears when the document type is a letter, printed matter or a paper. The conventions of the form apply: `[inferred]` values in square brackets, a trailing `?` for uncertain ones, dates as `YYYY-MM-DD`, persons as `Surname, Forename`.
4. Click **Create PDF and TEI…**. The dialog lists the pages, the new document ID, the collection, the model and what is missing or does not follow the conventions of the form. Required fields that are empty are warnings; only the document ID, the collection and the photographs are needed.

![The dialog Create PDF and TEI with the three pages and their labels, the document ID NL-Meyer-0042 marked as new, the collection, the option to transcribe the pages and the model select](images/upload-confirm.png)

*The confirmation before the document is created.*

**Create** builds the PDF and the TEI document in the background. The PDF holds the photographs without loss of quality and the description as embedded metadata, which the **PDF information** dialog of the PDF viewer shows. The TEI document is the version "Upload from images", with the description in its header and, if you chose so, the transcription. **Open document** opens it. A document ID that exists already is refused; choose another one.

- **Save draft** downloads the description and the page labels as a JSON file, **Load draft…** loads one. The page also keeps the description you are working on until the document is created.
- **New document from this one** keeps the fields that a box of letters shares (where the original is kept, the rights, who photographed it and filled in the form) and clears the others and the photographs.

To create many documents, the script [upload_documents.py](https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/scripts/upload_documents.py) uploads directories of photographs, each with the JSON file of **Save draft**, with a personal access token.

## Preparing a PDF with the form

1. Fill in the [Document Description Form](https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/src/pte_plugin_archival_edition/tests/fixtures/document-description-form.docx) for the document: who wrote it, when and where, to whom, in which languages, which persons are named, and so on. The form explains each field. Export it to PDF from Word.
2. Append the photographs of the document to the PDF, one per page and in reading order.

[schlote-letter-1906.pdf](https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/src/pte_plugin_archival_edition/tests/fixtures/schlote-letter-1906.pdf) is an example: the filled-in form followed by the scans of a handwritten letter from 1906.

If the form was printed, filled in by hand and scanned, it can be used as well: the model then reads the form, too.

## Running the extractor

Upload the PDF with the button for a new PDF in the **Extraction** group of the toolbar, or open it and click the button for extracting from the current PDF. Choose **Archival edition (description form + transcription)** as the extractor. For a PDF made by the upload page, which has the description embedded, choose **Archival edition (embedded description + transcription)**, for example to transcribe it again with another model.

- **Model**: the model that transcribes the photographs. Only models that read images are offered; the default is the model chosen under AI tools > Model.
- **Transcribe pages**: with `no`, the extractor only builds the header from the form and one page per photograph, without calling the model, for example to transcribe the document yourself.
- **Form pages**: the number of pages of the form at the start of the PDF. Leave it empty to detect them: the pages of a form exported from Word have text, the photographs do not.

The transcription takes a while, one request to the model per page.

## Model and API key

The transcription runs on the model chosen in the extraction options or on the upload page, through the LLM providers of your installation. If the provider needs your own API key and you have not stored it, the editor asks for it and stores it encrypted; you can change or remove it under **API Keys** in the user menu.

## Reviewing the transcription

The document opens next to the PDF. The header holds the data of the form, the text the transcription with a `<pb/>` element at the start of each photographed page.

![The PDF viewer showing page 7 of 8, the photograph of a letter starting "Budapest, 1962. márc. 12.", next to the XML editor with the transcription; the cursor is in the paragraph after the first pb element and Autosearch is on](images/transcription-page.png)

*With Autosearch on, the PDF viewer shows the photograph of the page the cursor is on.*

The photographs have no text that the PDF viewer could search for. When **Autosearch** is on, the viewer therefore shows the photograph of the page the cursor is on, as given by the nearest `<pb/>` before it.

Check the transcription against the photographs, following the [review checklist](https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/docs/guidelines.md#review-checklist) of the guidelines. Unclear readings are marked with `<unclear>`; the guidelines describe all elements of the edition and how the fields of the form map to the TEI header. They are also published at <https://mpilhlt.github.io/pte-plugins/archival-edition/>.

To read the transcription without the markup, click **View XSL Transformations** (the file icon at the right end of the XML editor's toolbar) and choose **Archival edition (pages)**. It shows the text page by page.
