# How to translate the PDF-TEI Editor into a new language

The Translations plugin lets you translate the interface of the PDF-TEI Editor and of its plugins. A language model writes a first draft of the new language, you correct and review it message by message, an administrator puts it on this instance so that everyone can try it, and you propose it to the developers so that it ships with the next release. This tutorial walks you through these steps with Spanish as the example.

You need:

- the role **translator** (or **admin**). If you don't see **Translations** in the **Admin** menu, ask your administrator to give you the role under **Admin > Users & access**.
- a language model for the draft. If the **Model** list of the draft dialog is empty, ask your administrator to set up a model provider.
- to propose the translation upstream: a GitHub account and a GitHub token, stored under **GitHub** in **API Keys** of the user menu.

## 1. Open the translation editor

Click the **Admin** button in the toolbar and choose **Translations**. The editor opens in a dialog; **Open in window** gives it the whole screen.

![The open Admin menu with the entry Translations in the group System](images/admin-menu.png)

*Translations in the Admin menu.*

The **Overview** shows every catalog of the application, of the server and of the installed plugins, with one column per language. Each cell shows how much of the catalog is translated: green for reviewed messages, orange for drafts. "Changes here" counts the messages that were changed on this instance and are not part of the shipped catalogs yet. Click a cell to open the catalog in the **Editor**.

## 2. Add the language and let the model draft it

Click **Add language…** and fill in the dialog:

- **Language code**: the code of the language (BCP 47), such as `es` for Spanish or `pt-BR` for Brazilian Portuguese. The name of the language appears below the field.
- **Messages** and **Catalogs**: for a new language, keep **Missing messages** and **All catalogs**. The estimate below shows how many messages the model will translate.
- **Model**: the language model that writes the draft.
- **Form of address**: whether users are addressed formally (Spanish "usted") or informally ("tú").
- **Reference translation**: an existing language the model sees next to English. This helps with short, ambiguous messages; leave it at **None** if you don't know the other language.
- **Glossary**: one term per line, as `English = translation`. The model uses these translations everywhere, so that the same thing has the same name in all parts of the interface.
- **Notes for the model**: anything else the model should know, such as a regional variety.

![The Add a language dialog with the language code es (Spanish), Missing messages, All catalogs (about 3336 messages), the model Translate Large, the formal form of address, no reference translation and a glossary with three terms](images/add-language.png)

*Adding Spanish.*

Click **Start draft**. The model translates the messages in batches; a bar above the overview shows the progress, and you can close the editor meanwhile. The texts of the model are checked like your own edits: a translation that drops or renames a placeholder such as `{{title}}` is not stored. When the draft is done, the new language has its own column, with orange bars for the drafts.

![The overview after the draft: the column Spanish (es) next to German (de), every catalog at 100 % with orange bars and the number of changes made on this instance](images/overview-drafted.png)

*The draft is done: every message has a translation, and none is reviewed yet.*

## 3. Correct and review the messages

Click a cell of the new language, or switch to the **Editor** tab. The editor has three parts:

- on the left, the catalogs with their progress,
- in the middle, the messages of the catalog with key, English text, translation and state. Filter them by state, by text, or to the messages changed on this instance,
- on the right, the selected message: the English text, the translation, the neighbouring messages for context, and the actions.

![The editor with the catalog bookmarks: the message search with the English text "Search" and the draft "Búsqueda" is selected, the detail panel shows the translation field with the state Draft and the actions Mark reviewed, Mark as draft, Revert to shipped and Redraft](images/editor.png)

*The draft "Búsqueda" (the noun) for the button "Search": a button needs the verb.*

To correct a translation, change the text in the field and press Ctrl+Enter (Cmd+Enter on a Mac) or leave the field. The change is saved at once and the message is marked **Reviewed**. Keep the placeholders in double curly braces, such as `{{title}}`, as they are: they are replaced by values when the message is shown. For a message that depends on a number, the panel shows one field per plural form of the language (for example "one", "many" and "other" in Spanish).

![The detail panel after the correction: the translation "Buscar" with the state Reviewed and the note "Changed by tina, not published"](images/edited.png)

*The corrected message is reviewed.*

When a draft is right as it is, click **Mark reviewed**. To review several messages at once, check them in the table and click **Mark selected reviewed**. **Mark as draft** sets a message back to draft, **Revert to shipped** throws away the changes made on this instance, and **Redraft** (or **Redraft selected**) asks the model again, for example after you have added a term to the glossary.

![The editor with four checked draft messages (title, all_documents, this_document, none) and the button Mark selected reviewed](images/review-selected.png)

*Reviewing several messages at once.*

Work through the catalogs one by one. Set the state filter to **Draft** to see what is left to review. Several translators can work on the same language: every change is stored on this instance with your name, and if someone else changed a message after you opened it, the editor shows both versions and asks which one to keep.

## 4. Try the language on this instance

The changes are stored on this instance, but users don't see them until an administrator publishes them. An administrator selects the language and clicks **Publish on this instance**.

![The confirmation "Publish the translations of Spanish (es) on this instance? Users see them after reloading the page." with the buttons Cancel and OK](images/publish-confirm.png)

*Publishing is a step for administrators.*

After reloading the page, every user finds the language under **Language** in the user menu. Choose it to check the translation where it is used: a text can read well in the table and still be too long for its button. Correct what you find in the editor; the administrator publishes again to show the corrections.

![The user menu with the submenu Language, listing English, Deutsch and Español](images/language-menu.png)

*The published language in the language menu.*

![The user menu in Spanish, with the entry Marcadores instead of Bookmarks](images/spanish-menu.png)

*The interface in Spanish. In this example, only the Bookmarks catalog was translated.*

## 5. Propose the translation upstream

So that the language ships with the next release of the PDF-TEI Editor and its plugins, propose it to the developers. Click **Propose upstream…**. The dialog compares the changes of the language on this instance with the current files in the repositories and shows one card per repository, with the catalogs that change, the number of added and changed messages, and the drafts that no one has reviewed yet.

![The dialog Propose Spanish (es) upstream with the card of the repository mpilhlt/pdf-tei-editor, target branch devel, and a table of the catalogs with their added, changed, draft and missing messages](images/propose.png)

*One pull request per repository.*

If a message was changed both here and in the repository since this instance was installed, the card lists it as a conflict: choose which version to keep. Check the title and the description of the pull request and click **Open pull request**. The pull request is opened with your GitHub token, from a copy (fork) of the repository in your account if you can't write to the repository. Unreviewed drafts are marked as such in the files, so the developers know which messages still need a look. If you propose the language again later, the open pull request is updated instead of a new one being opened. The list at the bottom of the dialog shows your earlier proposals and whether they were merged.

If you don't have a GitHub account, click **Export ZIP** instead: the ZIP contains the changed files in the layout of their repositories, and you can send it to the developers.

## 6. Keep the language up to date

New versions of the editor and its plugins add messages and change English texts. After an upgrade, the overview shows the new messages as missing and the changed ones as outdated; the editor shows the old English text next to the new one. Click **Draft with model…**, choose **Missing messages** or **Outdated messages**, and review the new drafts as in step 3. Messages that you wrote or reviewed are never replaced by the model, unless you redraft them yourself.
