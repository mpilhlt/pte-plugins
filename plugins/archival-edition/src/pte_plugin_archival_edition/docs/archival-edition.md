# Editing archival documents

The archival edition turns photographs of archival documents, such as letters, postcards, telegrams, conference programs, manuscripts and notes, into a TEI edition. You describe the document in a form, a vision model transcribes the photographs page by page, diplomatically and in the languages of the document, and you check and correct the transcription in the editor.

This tutorial takes you through these steps with a real document: a letter that Ernst Schlote, a locksmith working in Tsingtao (Qingdao), wrote to his fiancée Maria Lüdeke in Linden bei Hannover on 10 June 1906. It is written in German Kurrent script on a folded sheet of squared paper, and its last pages add Chinese numerals. The scans are in the public domain (CC0 1.0, from Wikimedia Commons).

You need:

- an account with the role "user" and a collection you can add documents to;
- a language model that reads images, offered by the LLM providers of your installation. The extraction options list the models you can use; if the provider needs your own API key, the editor asks for it.

## Step 1: Download the example

Download the four files of the example from the plugin's repository, [examples/schlote-letter-1906](https://github.com/mpilhlt/pte-plugins/tree/main/plugins/archival-edition/examples/schlote-letter-1906), and save them in one folder:

- [schlote-1906-page-1.jpg](https://github.com/mpilhlt/pte-plugins/raw/main/plugins/archival-edition/examples/schlote-letter-1906/schlote-1906-page-1.jpg): page 1
- [schlote-1906-page-2-3.jpg](https://github.com/mpilhlt/pte-plugins/raw/main/plugins/archival-edition/examples/schlote-letter-1906/schlote-1906-page-2-3.jpg): pages 2 and 3, photographed as a double page
- [schlote-1906-page-4.jpg](https://github.com/mpilhlt/pte-plugins/raw/main/plugins/archival-edition/examples/schlote-letter-1906/schlote-1906-page-4.jpg): page 4
- [description.json](https://github.com/mpilhlt/pte-plugins/raw/main/plugins/archival-edition/examples/schlote-letter-1906/description.json): the description of the letter and the page labels, as saved with **Save draft**

With your own documents, you take the photographs yourself: every page in reading order, including blank pages with stamps or notes, the envelope and the enclosures.

## Step 2: Open the upload dialog

Click the caret next to the upload button in the **Extraction** group of the toolbar and choose **Archival document from images…**.

![The menu of the upload button in the Extraction group of the toolbar, with the entries TEI extraction from PDF and Archival document from images](images/image-upload-menu.png)

*The upload methods in the menu of the upload button.*

The dialog shows the photographs and below them the description form, on one page. The list on the left shows the parts of the form with what is still missing in them; click a part to go to it.

## Step 3: Add the photographs

Drop the three images on the **Photographs** card, or click **browse** and select them. They are listed in the order of their file names, which is the reading order here; otherwise drag the rows or use the arrows, or click **Sort by name**. Rotate a photograph with the arrow buttons if it is on its side.

Each photograph gets a page label. The scheme `1r, 1v, 2r …` fits leaves written on both sides: `1r` is the front (recto) of the first leaf, `1v` its back (verso). The second photograph shows two pages at once, the back of the first leaf and the front of the second, so its label is `1v-2r`, and the third is `2v`. Type these labels into the **Page label** fields. The labels become the page labels of the PDF and the `n` of the page breaks in the TEI document.

## Step 4: Describe the document

Fill in the form as you would fill in a paper form. For the tutorial, click **Load draft…** and choose `description.json`: it fills in the description of the letter and sets the page labels of step 3.

![The dialog Archival document from images: on the left the parts of the form with their status, such as 3 photographs, A2 and A7 with 1 missing field, and parts C and D greyed out because they do not apply to letters; on the right the three photographs of the letter with the page labels 1r, 1v-2r and 2v and the start of section A1 with the document ID EXAMPLE-1906-001 and the document type letter](images/image-upload-dialog.png)

*The dialog with the photographs of the letter and the loaded description.*

Look through the parts of the form to see how the letter is described:

- **A1. Identification**: the document ID `EXAMPLE-1906-001` becomes the ID of the new document; an ID that exists already is refused. The document type `letter` shows part **B. Letters, postcards and telegrams**, with sender, addressee and the places and dates of sending and receipt. Parts C and D apply to printed matter and papers and stay hidden.
- **A3. Date and place of creation**: dates are written as `YYYY-MM-DD`, here `1906-06-10`, with the source of the date, here "on the document".
- **A5. Content**: the languages as codes (`de` for German, `zh` for Chinese), a summary, keywords and the names an annotator should recognise. Persons are written as `Surname, Forename`.

The form has conventions for what you are not sure about: values not written on the document go in square brackets, such as `[1906]`, and uncertain ones get a trailing `?`, such as `1906-06?`. The help text below each field says what to enter.

Two required fields are still empty. The letter is privately owned and has no shelfmark, so leave **Shelfmark** in A2 empty. In **A7. Images and responsibility**, enter your name and today's date in **Form filled in by**.

![Section A7 Images and responsibility of the form: Photographed by Schwabe, Bernd and Form filled in by Muster, Erika, 2026-12-10; below it the start of part B with the sender Schlote, Ernst and the place of sending Lifang (Tsingtao)](images/image-upload-form.png)

*Section A7 with the person who filled in the form.*

**Save draft** downloads the description and the page labels as a JSON file, which **Load draft…** loads again. The dialog also keeps the description you are working on until the document is created.

## Step 5: Check and create the document

Click **Check and create**. The last step shows the pages of the PDF with their labels, a summary with the empty required fields and the entries that do not follow the conventions of the form, and the collection of the new document.

![The step Check and create: the three pages of the PDF labelled 1r, 1v-2r and 2v, the summary with the document ID EXAMPLE-1906-001, 3 pages, 1 missing required field and 32 of 54 fields filled in, the warning The required field Shelfmark is empty, and the Create card with the collection Letters](images/image-upload-check.png)

*The last step before the document is created.*

The warning about the shelfmark is expected. Choose the collection and click **Create PDF and extract…**. Only the document ID, the collection and the photographs are needed to create a document; click **Back** to complete the form first.

The editor builds the PDF in the background. The PDF holds the photographs without loss of quality and the description and the file name of each photograph as embedded metadata, which the **PDF information** dialog of the PDF viewer shows.

## Step 6: Transcribe the photographs

The extraction options open with the extractor **Archival edition (embedded description + transcription)**.

![The dialog Extraction options with the collection Letters, the extractor Archival edition (embedded description + transcription), the variant archival-edition, Transcribe pages yes and the model Claude Opus 5.5](images/extraction-options.png)

*The extraction options for the new document.*

- **Transcribe pages**: with `yes`, the model transcribes each photograph. With `no`, the TEI document only gets the header and one empty page per photograph, for example to transcribe the document yourself.
- **Model**: the model that transcribes the photographs. Only models that read images are offered; the default is the model chosen under **AI tools > Model**.

Click **Extract**. The transcription takes a while, one request to the model per photograph. The new TEI document is the version "Upload from images".

To transcribe the document again later, for example with another model, open it and click the button for extracting from the current PDF in the **Extraction** group, and choose the same extractor.

## Step 7: Review the transcription

The document opens next to the PDF. The header holds the description, the text the transcription, with a `<pb/>` element at the start of each photograph and `<lb/>` at the start of each line.

The photographs have no text that the PDF viewer could search for. Turn on **Locate in PDF** (the crosshair button in the PDF viewer's statusbar): the viewer then shows the photograph of the page the cursor is on, as given by the nearest `<pb/>` before it.

![The PDF viewer showing page 2 of 3, the double page of the letter with the Chinese numerals, next to the XML editor with the transcription of that page; the cursor is in the line with Tsingtau, and the Locate in PDF button is on](images/transcription-page.png)

*With Locate in PDF on, the viewer shows the photograph of the page the cursor is on.*

Compare the transcription with the photographs line by line, following the [review checklist](https://github.com/mpilhlt/pte-plugins/blob/main/plugins/archival-edition/docs/guidelines.md#review-checklist) of the guidelines. In this letter, look for:

- readings the model was unsure about, marked with `<unclear>`: check them against the photograph and remove the element where the reading is certain;
- illegible passages, marked with `<gap>`, and struck-through words, marked with `<del>`;
- the Chinese numerals, which the model marks with `<foreign xml:lang="zh">`;
- words divided across lines, marked with `<lb break="no"/>`.

The guidelines describe all elements of the edition. They are also published at <https://mpilhlt.github.io/pte-plugins/archival-edition/>. The editor validates the document against the schema of the edition and lists the errors in the diagnostics panel.

To read the transcription without the markup, click **View XSL Transformations** (the file icon at the right end of the XML editor's toolbar) and choose **Archival edition (pages)**. It shows the text page by page.

## Step 8: Correct the description

To correct the description, click **Edit header metadata** in the XML editor's toolbar. The header editor shows the fields of the form, grouped as in the upload dialog, and writes changes into the TEI header.

![The dialog Edit header metadata with section A1 Identification: Document ID EXAMPLE-1906-001, Document type letter, an empty Title of document, the Descriptive title of the letter and the author Schlote, Ernst; below it section A2 with the country Germany](images/header-editor.png)

*The header editor with the fields of the description form.*

## Describing many documents

- **New document from this one** in the upload dialog keeps the fields that a box of letters shares (where the original is kept, the rights, who photographed it and filled in the form) and clears the others and the photographs.
- The editor's command line tool [upload-images](https://github.com/mpilhlt/pdf-tei-editor/blob/main/docs/user-manual/cli.md#upload-images) uploads directories of photographs, each with the JSON file of **Save draft** as `description.json`, with a personal access token. The example folder has this layout. For archival documents, pass `--variant archival-edition --extractor archival-edition-embedded --doc-id-field archival.doc_id`.
