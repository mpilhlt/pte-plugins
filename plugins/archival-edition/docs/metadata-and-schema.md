# Metadata mapping and TEI schema

This page describes the parts of the archival edition plugin that define what an archival document is: the fields of the description form, where each field is stored in the XMP metadata of the PDF and in the TEI header, and the TEI schema of the edition. These are the parts to adapt when the plugin is used as a template for another kind of material (photographs of a different collection, a different description form, another TEI customisation). The generic machinery, the upload dialog, the PDF creation, the header editor and the metadata registry, belongs to the PDF-TEI-Editor and is configured by these definitions; see [Document Metadata](https://github.com/mpilhlt/pdf-tei-editor/blob/devel/docs/code-assistant/document-metadata.md) and [PDFs from Images](https://github.com/mpilhlt/pdf-tei-editor/blob/devel/docs/code-assistant/pdf-from-images.md) in the editor's documentation.

## Overview

```text
fields.py           FORM_FIELDS: id, label, section, help, required, kind, choices, list, XMP property
   │
   ├── metadata.py  MetadataField per form field (archival.<id>) + overrides of core.title/authors/date
   │                → register_metadata_fields(["archival-edition"], ...) in plugin.py
   │                → upload dialog form, header editor, XMP of new PDFs, PDF information dialog,
   │                  file list labels (via the core overrides)
   │
   ├── tei_mapping.py   MAPPINGS: read/write/locate one field in an existing TEI header
   │                    (header editor, metadata API, reading values back for the XMP)
   │
   └── header_builder.py  builds the whole teiHeader and the facsimile at extraction time
                          (also encodingDesc with the document type taxonomy)

values.py    the conventions of the form: [inferred], trailing "?", dates, "Surname, Forename", authority ids
checks.py    warnings about entries that do not follow the conventions (shown before an upload)
schema/      the RELAX NG schema tei-archival.rng the documents are validated against
```

`tei_mapping.py` and `header_builder.py` produce the same markup for a field. The tests check this: writing the values read from a built header into an empty header gives the built header again (`test_tei_mapping.py`), and the values read from the TEI equal the values normalized from the form (`test_metadata.py`). A change to the TEI location of a field changes both files.

## Field definitions

Each row of the form is a `FormField` in `fields.py`:

| Attribute | Meaning |
| --- | --- |
| `id` | Stable id; the registry id is `archival.<id>`, the XMP property of the plugin's namespace is `ae:<id>` |
| `label` | Label in the form; the extractor `archival-edition` also finds the field in a PDF form by this label |
| `part`, `section` | Part A applies to all documents; parts B, C and D only to some document types (`PART_DOC_TYPES`); `section` is a key of `SECTIONS` |
| `help` | Help text below the field ("What to enter") |
| `required` | Required field: marked in the form, missing ones listed before an upload; a document can still be created without them |
| `kind` | Widget: `text`, `textarea`, `date` (free text such as `[1906?]`), `choice`, `languages`, `keywords`, `identifier` |
| `choices` | Entries of a `choice` field; suggestions for a text field that also accepts other entries (document type) |
| `repeatable` | A list of entries: several inputs in the form, a list in the XMP and in the registry |
| `dc`, `xmp_type` | Dublin Core property for the XMP, else `ae:<id>`; XMP value type `Text`, `Seq`, `Bag` or `LangAlt` |

`metadata.py` turns each `FormField` into a `MetadataField` of the editor's registry and adds the form behaviour:

- `visible_when`: the fields of part B are shown only for the document types `letter`, `postcard` and `telegram`, those of part C for `conference program` and `printed paper or offprint`, those of part D for `manuscript of paper or talk` and `notes`;
- `shared` (`SHARED_FIELDS`): kept by **New document from this one** in the upload dialog: where the documents are kept (A2), the rights (A6) and who photographed and described them;
- `check`: warnings from `checks.py` for dates, person names and language codes;
- `read_only`: the image files are shown but not edited; the editor records the file name and page label of each photograph itself.

The registry also holds three overrides of core fields, so that the file list shows archival documents with their title, authors and date: `core.title` (the title, else the descriptive title), `core.authors` (the persons among the authors) and `core.date` (the date of creation as `YYYY-MM-DD`, `YYYY-MM` or `YYYY`). They are `derived`: the editor fills them from the form fields through their TEI mappings, and they carry `dc:title`, `dc:creator` and `dc:date` in the XMP. The other core fields (journal, DOI, …) are registered as derived without an XMP property, so that the forms show only the fields of the description form.

## Values and conventions

The value of a field is the entry as typed in the form, a string or, for list fields, a list of strings. The mappings turn the conventions of the form into TEI attributes and back (`values.py`):

| Entry | TEI | Example |
| --- | --- | --- |
| `[value]`: not written on the document | `@ana="#inferred"`, brackets removed | `[Budapest]` → `<placeName ana="#inferred">Budapest</placeName>` |
| `value?`: uncertain | `@cert="low"`, question mark removed | `1962-03?` → `<date when="1962-03" cert="low">1962-03</date>` |
| `YYYY-MM-DD`, `YYYY-MM`, `YYYY` | `@when` | `<origDate when="1906-06-10">1906-06-10</origDate>` |
| `start/end` | `@notBefore`, `@notAfter` | `1962-03/1962-05` |
| `Surname, Forename` | `persName` with `surname` and `forename` | `Schlote, Ernst` |
| a name without a comma | `orgName` | `Magyar Tudományos Akadémia` |
| GND, VIAF or Wikidata id after a name | `@ref` with the authority URI | `Goethe, Johann Wolfgang von GND:118540238` |
| choices | attribute values: `original` → `original`, `carbon copy` → `carbon-copy` …; `yes`/`no`/`unclear` → `free`/`restricted`/`unknown`; `on the document`/`postmark`/`inferred from content` → `internal`/`postmark`/`conjecture` | |

## Fields, XMP properties and TEI locations

The XMP namespace of the plugin is `https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/` (prefix `ae`). Dublin Core (`dc`) is used where a property fits. TEI paths are given from `teiHeader` with the intermediate elements left out where they are unique (`msIdentifier` is `fileDesc/sourceDesc/msDesc/msIdentifier`); the full paths are in `MAPPINGS` at the end of `tei_mapping.py`.

| Section | Field id | Label | Kind | XMP property | TEI |
| --- | --- | --- | --- | --- | --- |
| A1 | `doc_id` | Document ID | identifier, required | `dc:identifier` (Text) | `publicationStmt/idno[@type="document-id"]` |
| A1 | `doc_type` | Document type | text, required | `ae:doc_type` (Text) | `textClass/catRef/@target` (`#doctype-letter` …); "other: …" adds `notesStmt/note[@type="doctype"]` |
| A1 | `title` | Title of document | text | `ae:title` (Text) | `titleStmt/title[@level="a"][not(@type)]` |
| A1 | `supplied_title` | Descriptive title | text | `ae:supplied_title` (Text) | `titleStmt/title[@level="a"][@type="supplied"]` |
| A1 | `authors` | Author(s) | text, required, list | `ae:authors` (Seq) | `titleStmt/author/persName`, mirrored in `msItem/author` |
| A1 | `corporate_author` | Corporate author | text, list | `ae:corporate_author` (Seq) | `titleStmt/author/orgName` |
| A2 | `country` | Country | text, required, shared | `ae:country` (Text) | `msIdentifier/country` |
| A2 | `city` | City | text, required, shared | `ae:city` (Text) | `msIdentifier/settlement` |
| A2 | `repository` | Holding institution | text, required, shared | `ae:repository` (Text) | `msIdentifier/repository` |
| A2 | `collection` | Estate or collection | text, required, shared | `ae:collection` (Text) | `msIdentifier/collection` |
| A2 | `shelfmark` | Shelfmark | text, required | `ae:shelfmark` (Text) | `msIdentifier/idno[@type="shelfmark"]` |
| A3 | `date` | Date | date, required | `ae:date` (Text) | `origin/origDate` (`@when`, `@notBefore`/`@notAfter`) |
| A3 | `date_evidence` | Source of the date | text, required | `ae:date_evidence` (Text) | `origDate/@evidence` |
| A3 | `place` | Place | text, required | `ae:place` (Text) | `origin/origPlace` |
| A4 | `extent` | Extent | text, required | `ae:extent` (Text) | `supportDesc/extent` |
| A4 | `material` | Material and format | text | `ae:material` (Text) | `supportDesc/support` |
| A4 | `form` | Original or copy | choice, required | `ae:form` (Text) | `objectDesc/@form` |
| A4 | `writing` | Writing | choice, required | `ae:writing` (Text) | `handNote[@xml:id="hand-main"]` and/or `typeDesc/typeNote` |
| A4 | `letterhead` | Letterhead, stamps, seals | textarea | `ae:letterhead` (Text) | `physDesc/additions[@type="letterhead"]` |
| A4 | `later_additions` | Later additions | textarea, required | `ae:later_additions` (Text) | `physDesc/additions[@type="later"]`, plus `handNote[@xml:id="hand-later"]` for handwritten documents |
| A4 | `damage` | Damage | textarea, required | `ae:damage` (Text) | `supportDesc/condition` |
| A4 | `enclosures` | Enclosures | textarea | `ae:enclosures` (Text) | `physDesc/accMat` |
| A5 | `languages` | Language(s) | languages, required, list | `dc:language` (Bag) | `langUsage/language/@ident` |
| A5 | `summary` | Summary | textarea | `dc:description` (LangAlt) | `abstract/p` |
| A5 | `keywords` | Keywords | keywords, list | `dc:subject` (Bag) | `textClass/keywords/term` |
| A5 | `names` | Names mentioned | text, list | `ae:names` (Seq) | `notesStmt/note[@type="entities"]` with `persName`/`orgName` |
| A5 | `related` | Related documents | text, list | `ae:related` (Seq) | `notesStmt/relatedItem/bibl` |
| A6 | `publishable` | May it be published? | choice, shared | `ae:publishable` (Text) | `availability/@status` |
| A6 | `restriction` | Reason for any restriction | textarea, shared | `ae:restriction` (Text) | `availability/p` |
| A6 | `rights_holder` | Rights holder | text, shared | `dc:rights` (LangAlt) | `availability/licence` |
| A7 | `image_files` | Image files | textarea, list | – | `facsimile/surface/@n` and `graphic/@url` (read only) |
| A7 | `not_photographed` | Pages not photographed | text | `ae:not_photographed` (Text) | `supportDesc/foliation` |
| A7 | `photographed_by` | Photographed by | text, required, shared | `ae:photographed_by` (Text) | `titleStmt/respStmt[resp="photography"]` |
| A7 | `form_filled_by` | Form filled in by | text, required, shared | `ae:form_filled_by` (Text) | `titleStmt/respStmt[resp="metadata"]` |
| A7 | `remarks` | Other remarks | textarea | `ae:remarks` (Text) | `notesStmt/note[not(@type)]` |
| B | `senders` | Sender(s) | text, required, list | `ae:senders` (Seq) | `correspAction[@type="sent"]/persName` or `orgName` |
| B | `sent_place` | Place of sending | text | `ae:sent_place` (Text) | `correspAction[@type="sent"]/placeName` |
| B | `sent_date` | Date of sending | date, required | `ae:sent_date` (Text) | `correspAction[@type="sent"]/date` |
| B | `addressees` | Addressee(s) | text, required, list | `ae:addressees` (Seq) | `correspAction[@type="received"]/persName` or `orgName` |
| B | `received_place` | Place of receipt | text | `ae:received_place` (Text) | `correspAction[@type="received"]/placeName` |
| B | `received_date` | Date of receipt | date | `ae:received_date` (Text) | `correspAction[@type="received"]/date` |
| B | `replies_to` | Answers which letter? | text | `ae:replies_to` (Text) | `correspContext/ref[@type="replyTo"]` |
| B | `replied_by` | Answered by which letter? | text | `ae:replied_by` (Text) | `correspContext/ref[@type="repliedBy"]` |
| B | `scribe` | Written on behalf of someone? | text, list | `ae:scribe` (Seq) | `correspAction[@type="sent"]/persName[@role="scribe"]` |
| C | `event` | Name of the event | text, required | `ae:event` (Text) | `biblStruct[@type="printed"]/monogr/meeting` (leading text) |
| C | `event_dates` | Date(s) of the event | date, required | `ae:event_dates` (Text) | `meeting/date` |
| C | `event_place` | Place of the event | text, required | `ae:event_place` (Text) | `meeting/placeName` |
| C | `organisers` | Organiser(s) | text, list | `ae:organisers` (Seq) | `monogr/respStmt[resp="organiser"]` |
| C | `publisher` | Publisher or printer | text | `ae:publisher` (Text) | `monogr/imprint/publisher` |
| C | `creator_role` | Role of the estate's creator | choice | `ae:creator_role` (Text) | `notesStmt/note[@type="participation"]` |
| D | `stage` | Stage of the text | choice, required | `ae:stage` (Text) | `msItem/note[@type="stage"]` |
| D | `occasion` | Occasion | text, required | `ae:occasion` (Text) | `profileDesc/creation` |
| D | `published_as` | Later published? | text | `ae:published_as` (Text) | `additional/listBibl/bibl[@type="published"]` (leading text) |
| D | `differs` | Differs from the published version? | choice | `ae:differs` (Text) | `bibl[@type="published"]/note[@type="differences"]` |

Kinds: "list" fields are lists of entries, "shared" fields are kept for a batch of documents.

## Mapping classes

`MAPPINGS` in `tei_mapping.py` assigns each field a mapping object with the editor's `TeiMapping` protocol: `read(tei)`, `write(tei, value)`, `is_structured(tei)` (the element holds markup that cannot be written back without loss, so the header editor does not overwrite it) and `locate(tei)` (the elements the value comes from). They write only the elements of their field, create missing elements in schema order (`ORDER`, the core's `CHILD_ORDER` with the plugin's own orders) and remove containers that a removal leaves empty (`PRUNABLE`).

| Class | Use |
| --- | --- |
| `TextMapping(path)` | One element with the entry as text and the `[…]`/`?` markers as attributes |
| `DateMapping(path)` | A date: the text keeps the entry, `@when` or `@notBefore`/`@notAfter` the normalized date |
| `PlaceMapping(path)` | `origPlace`; `unknown` gets `@cert="unknown"` |
| `ChoiceAttrMapping(path, attribute, values)` | A choice stored as an attribute value (`objectDesc/@form`, `availability/@status`) |
| `NamesMapping(container or wrapper)` | A list of `persName`/`orgName`, either in one container element or each in a wrapper (`author`); `mirror` writes the same names to a second place (`msItem/author`), `role` marks them (`@role="scribe"`) |
| `ListMapping(container, item)` | One element per list entry (`keywords/term`, `relatedItem/bibl`) |
| `LanguagesMapping` | `langUsage/language/@ident` with the label as text if it is not the code |
| `RespStmtMapping(resp)` | `titleStmt/respStmt` with the given `resp`, the entry `Name, YYYY-MM-DD` as `persName` and `resp/@when` |
| `DocTypeMapping` | The document type as `catRef/@target` pointing into the taxonomy in `encodingDesc/classDecl` |
| `WritingMapping` | Hand and type: `handNote[@xml:id="hand-main"]` for handwritten, `typeDesc/typeNote` for typewritten or printed documents |
| `LaterAdditionsMapping` | `additions[@type="later"]`, with a `handNote[@xml:id="hand-later"]` that transcriptions refer to with `@hand` |
| `MixedTextMapping(path)` | The leading text of an element that also has child elements (`meeting`, `bibl[@type="published"]`) |
| `PrefixedTextMapping(path, prefix)` | A text written with a fixed prefix |
| `OrganisersMapping` | One `monogr/respStmt` with resp "organiser" per organiser |

A field whose value cannot be expressed by a path gets a mapping class of its own with the same four methods, like `FacsimileMapping` in `metadata.py`, which reads the image files from `<facsimile>`.

## The TEI schema

`tei-archival.rng` is a RELAX NG schema written for the edition, without an ODD. It is a subset of TEI P5 that keeps the TEI element names and their meaning, derived from the schemas of [fossil](https://github.com/mpilhlt/fossil) and extended for archival material. The elements and attribute classes carry `a:documentation` annotations, which the XML editor shows in its autocompletion.

The source in `schema/` is split into modules:

| File | Content |
| --- | --- |
| `schema/tei-archival.rng` | Start element `TEI`: `teiHeader`, optional `facsimile`, optional `text`; includes the modules |
| `schema/shared/common.rng` | Attribute classes used by all modules (`att.global` with `xml:id`, `xml:lang`, `n`, `rend`, `cert`, `resp`, `ana`, `source`, `facs`, `corresp`; `att.typed`, `att.canonical` with `@ref`, `att.datable`, `att.handFeatures`) and the phrase-level elements: names (`persName`, `orgName`, `placeName`), `date`, `idno`, `title`, `author`, `respStmt`, `note`, `ref`, `hi`, `foreign`, `bibl` |
| `schema/shared/tei-header.rng` | The header: `fileDesc` (`titleStmt`, `publicationStmt` with `availability`, `notesStmt`, `sourceDesc`), `encodingDesc` (extractor, editorial declarations with the guidelines, `classDecl` with the document types), `profileDesc` (`abstract`, `creation`, `langUsage`, `textClass`, `correspDesc`), `revisionDesc` |
| `schema/shared/ms-desc.rng` | `msDesc`: `msIdentifier`, `msContents`, `physDesc` (`objectDesc` with `supportDesc`, `handDesc`, `typeDesc`, `additions`, `accMat`), `history` with `origin`, `additional` with published versions |
| `schema/shared/bibl-struct.rng` | `biblStruct` for printed matter: `monogr` with `meeting` and `imprint` |
| `schema/shared/transcription.rng` | `facsimile` with `surface`/`graphic`, and the text: `body`, `div`, letter parts (`opener`, `closer`, `dateline`, `salute`, `signed`, `postscript`, `address`), `p`, `ab`, `head`, `list`, `table`, `figure`, `fw`, milestones (`pb`, `lb`, `cb`), editorial and transcriptional elements (`unclear`, `gap`, `del`, `add`, `subst`, `choice` with `abbr`/`expan`/`sic`/`corr`/`orig`/`reg`, `supplied`, `damage`, `space`, `metamark`) |

`scripts/build_schema.py` inlines the modules into one file, checks that no definition occurs twice and that lxml compiles it, and writes it to `docs/schema/tei-archival.rng` (published at <https://mpilhlt.github.io/pte-plugins/archival-edition/schema/tei-archival.rng>) and to the package's `static/schema/`. Never edit the generated files.

The documents refer to the published URL in an `xml-model` processing instruction (`SCHEMA_URL` in `config.py`). The plugin registers its bundled copy for this URL with the editor (`register_bundled_schema`), so the editor validates against the schema of the installed plugin version without downloading it; `LEGACY_SCHEMA_URLS` lists earlier URLs that are mapped to the bundled copy too. The document rules provider in `plugin.py` names the schema and the [annotation guidelines](guidelines.md) for "Refresh document rules".

## Where the schema is used

A change to the schema usually needs changes in these places, too:

- `header_builder.py` and `tei_mapping.py`, for elements of the header;
- the transcription prompts in `prompts/transcription-system.md`, which list the elements the model may use, and `transcriber.py`, which parses its answer;
- `NAVIGATION_XPATH`, `ANNOTATION_TAG_ROOT`, `ANNOTATION_TAG_EXCLUDE` and `ANNOTATION_TAG_EXPAND` in `config.py`: the entries of the XML editor's node navigation and the elements shown as chips in its visual mode;
- the reading view `static/archival-edition-to-html.xsl`;
- the [annotation guidelines](guidelines.md), which describe the elements for annotators.

## Adapting the plugin to another use case

1. Copy the plugin and give it its own ids: `PLUGIN_ID`, `VARIANT_ID`, the extractor ids, the field prefix (`FIELD_PREFIX` in `metadata.py`), the XMP namespace and prefix (`AE_NAMESPACE`, `AE_PREFIX` in `fields.py`) and the schema and guideline URLs in `config.py`.
2. Define the form in `fields.py`: `SECTIONS`, `PART_DOC_TYPES` and `FORM_FIELDS`. Choose Dublin Core properties where they fit, so that other tools can read the PDF's metadata.
3. Give every field a TEI location in `MAPPINGS` (`tei_mapping.py`) and build the same markup in `header_builder.py`. The tests `test_every_field_except_images_has_a_mapping`, `test_write_built_header_is_identical` and `test_xmp_round_trip` show whether both sides agree.
4. Adapt the conventions (`values.py`) and the checks (`checks.py`) if the form uses others, and `SHARED_FIELDS` for the fields a batch of documents shares.
5. Change the schema modules in `schema/`, run `scripts/build_schema.py`, and follow the list in [Where the schema is used](#where-the-schema-is-used).
6. Adapt the transcription prompts to the material (languages, scripts, document types).
