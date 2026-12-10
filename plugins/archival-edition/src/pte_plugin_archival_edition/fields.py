"""
Fields of the Document Description Form.

Each field is identified by a stable id and found in the filled-in form by its label
(the text of the "Field" column). Labels are matched after normalization, so line
breaks, extra whitespace, typographic apostrophes and letter case in the PDF text
layer do not matter.

The same definitions drive the upload form (sections, help texts from the "What to
enter" column, required fields in bold in the .docx), the XMP description embedded in
PDFs made from images, and the editor's metadata registry for the archival-edition
variant (see metadata.py). The TEI mapping of each field is in tei_mapping.py.
"""

import re
from dataclasses import dataclass

# Namespace of the plugin's XMP properties, one per field id
AE_NAMESPACE = "https://mpilhlt.github.io/pte-plugins/archival-edition/ns/description/1.0/"
AE_PREFIX = "ae"
DC_NAMESPACE = "http://purl.org/dc/elements/1.1/"
DC_PREFIX = "dc"

SECTIONS: dict[str, str] = {
    "A1": "A1. Identification",
    "A2": "A2. Where the original is kept",
    "A3": "A3. Date and place of creation",
    "A4": "A4. Physical description",
    "A5": "A5. Content",
    "A6": "A6. Rights and sensitivity",
    "A7": "A7. Images and responsibility",
    "B": "B. Letters, postcards and telegrams",
    "C": "C. Conference programs and other printed matter",
    "D": "D. Papers, talks and manuscripts",
}

# Document types (form entries) whose part B, C or D applies
PART_DOC_TYPES: dict[str, tuple[str, ...]] = {
    "B": ("letter", "postcard", "telegram"),
    "C": ("conference program", "printed paper or offprint"),
    "D": ("manuscript of paper or talk", "notes"),
}


@dataclass(frozen=True)
class FormField:
    """One row of the Document Description Form."""

    id: str
    label: str
    part: str  # "A" (all documents), "B" (letters), "C" (printed matter), "D" (papers)
    section: str = ""  # key of SECTIONS
    help: str = ""  # the "What to enter" column
    required: bool = False  # bold in the form, except the fields that apply only to some documents ("Only if ...")
    kind: str = "text"  # text, textarea, date, choice, languages, keywords, identifier
    choices: tuple[str, ...] = ()  # the entries of kind "choice"; suggestions for text fields that also take "other: ..."
    repeatable: bool = False  # a semicolon-separated list, a list of values in the XMP and the registry
    dc: str = ""  # Dublin Core property for the XMP, else ae:<id>
    xmp_type: str = "Text"  # XMP value type: Text, Seq, Bag, LangAlt


DOC_TYPE_CHOICES = (
    "letter", "postcard", "telegram", "conference program", "manuscript of paper or talk", "printed paper or offprint",
    "notes", "other",
)

FORM_FIELDS: tuple[FormField, ...] = (
    # A1. Identification
    FormField("doc_id", "Document ID", "A", "A1", "Your own running number, e.g. NL-Meyer-0042", True, kind="identifier", dc="identifier"),
    FormField("doc_type", "Document type", "A", "A1", "One of: letter, postcard, telegram, conference program, manuscript of paper or talk, printed paper or offprint, notes, other (say what)", True, choices=DOC_TYPE_CHOICES),
    FormField("title", "Title of document", "A", "A1", "Only if the document has one; copy it exactly, leave empty if no title", dc="title", xmp_type="LangAlt"),
    FormField("supplied_title", "Descriptive title", "A", "A1", 'Only if there is no title; e.g. "Letter from A to B, 12 March 1962"'),
    FormField("authors", "Author(s)", "A", "A1", 'Person(s) who wrote or created the document, or "Unknown"', True, repeatable=True, dc="creator", xmp_type="Seq"),
    FormField("corporate_author", "Corporate author", "A", "A1", "Institution, society or committee, if the author is not a person", repeatable=True, xmp_type="Seq"),
    # A2. Where the original is kept
    FormField("country", "Country", "A", "A2", "Country of the holding institution", True),
    FormField("city", "City", "A", "A2", "City of the holding institution", True),
    FormField("repository", "Holding institution", "A", "A2", "Archive, library or private owner", True),
    FormField("collection", "Estate or collection", "A", "A2", 'Name as used by the holder, e.g. "Nachlass Meyer"', True),
    FormField("shelfmark", "Shelfmark", "A", "A2", "Box, folder and item number, as used by the holder", True),
    # A3. Date and place of creation
    FormField("date", "Date", "A", "A3", "When the document was written or produced", True, kind="date", dc="date", xmp_type="Seq"),
    FormField("date_evidence", "Source of the date", "A", "A3", "One of: on the document, postmark, inferred from content, other (say what)", True, choices=("on the document", "postmark", "inferred from content", "other")),
    FormField("place", "Place", "A", "A3", 'Where the document was written or produced or "unknown"', True),
    # A4. Physical description
    FormField("extent", "Extent", "A", "A4", 'Number of leaves and written pages, e.g. "2 leaves, 3 pages written"', True),
    FormField("material", "Material and format", "A", "A4", "E.g. letter paper, postcard, printed brochure; give the size if unusual"),
    FormField("form", "Original or copy", "A", "A4", "One of: original, carbon copy, photocopy, draft, transcript by someone else", True, kind="choice", choices=("original", "carbon copy", "photocopy", "draft", "transcript by someone else")),
    FormField("writing", "Writing", "A", "A4", "One of: handwritten, typewritten, printed, mixed", True, kind="choice", choices=("handwritten", "typewritten", "printed", "mixed")),
    FormField("letterhead", "Letterhead, stamps, seals", "A", "A4", "Short description", kind="textarea"),
    FormField("later_additions", "Later additions", "A", "A4", "Handwritten notes, underlinings or marginalia added later, and by whom if known", True, kind="textarea"),
    FormField("damage", "Damage", "A", "A4", "Tears, fading, missing pages, loss of text", True, kind="textarea"),
    FormField("enclosures", "Enclosures", "A", "A4", "Envelope, clippings, photographs. Say whether they are photographed here or as a separate document (give its ID)", kind="textarea"),
    # A5. Content
    FormField("languages", "Language(s)", "A", "A5", "All languages used in the document", True, kind="languages", repeatable=True, dc="language", xmp_type="Bag"),
    FormField("summary", "Summary", "A", "A5", "Two to four sentences: what is the document about?", kind="textarea", dc="description", xmp_type="LangAlt"),
    FormField("keywords", "Keywords", "A", "A5", "Three to six topics, separated by semicolons", kind="keywords", repeatable=True, dc="subject", xmp_type="Bag"),
    FormField("names", "Names mentioned", "A", "A5", "Persons, institutions and events an annotator should recognise", repeatable=True, xmp_type="Seq"),
    FormField("related", "Related documents", "A", "A5", 'E.g. "reply to no. 0041", "draft of no. 0050"', repeatable=True, xmp_type="Seq"),
    # A6. Rights and sensitivity
    FormField("publishable", "May it be published?", "A", "A6", "Yes, no or unclear", kind="choice", choices=("yes", "no", "unclear")),
    FormField("restriction", "Reason for any restriction", "A", "A6", "E.g. author still in copyright, living persons mentioned, private content, condition set by the archive", kind="textarea"),
    FormField("rights_holder", "Rights holder", "A", "A6", "Heirs, archive or publisher, if known", dc="rights", xmp_type="LangAlt"),
    # A7. Images and responsibility
    FormField("image_files", "Image files", "A", "A7", "File names in reading order with the page or side, e.g. IMG_0231 = 1r", kind="textarea"),
    FormField("not_photographed", "Pages not photographed", "A", "A7", "Blank or missing pages, if any"),
    FormField("photographed_by", "Photographed by", "A", "A7", "Name and date", True),
    FormField("form_filled_by", "Form filled in by", "A", "A7", "Name and date", True),
    FormField("remarks", "Other remarks", "A", "A7", "Anything else worth noting", kind="textarea"),
    # B. Letters, postcards and telegrams
    FormField("senders", "Sender(s)", "B", "B", "Person or institution that sent the letter", True, repeatable=True, xmp_type="Seq"),
    FormField("sent_place", "Place of sending", "B", "B", "As given in the letter or on the postmark"),
    FormField("sent_date", "Date of sending", "B", "B", "As given in the letter or on the postmark", True, kind="date"),
    FormField("addressees", "Addressee(s)", "B", "B", "Person or institution the letter is addressed to", True, repeatable=True, xmp_type="Seq"),
    FormField("received_place", "Place of receipt", "B", "B", "Address the letter was sent to"),
    FormField("received_date", "Date of receipt", "B", "B", "Only if noted, e.g. by a receipt stamp", kind="date"),
    FormField("replies_to", "Answers which letter?", "B", "B", "ID or description of the earlier letter"),
    FormField("replied_by", "Answered by which letter?", "B", "B", "ID or description of the later letter"),
    FormField("scribe", "Written on behalf of someone?", "B", "B", "Name of the secretary or other person who wrote it, if not the sender", repeatable=True, xmp_type="Seq"),
    # C. Conference programs and other printed matter
    FormField("event", "Name of the event", "C", "C", "Conference, congress, workshop or lecture series", True),
    FormField("event_dates", "Date(s) of the event", "C", "C", "First and last day", True, kind="date"),
    FormField("event_place", "Place of the event", "C", "C", "City and venue", True),
    FormField("organisers", "Organiser(s)", "C", "C", "Society, institute or persons", repeatable=True, xmp_type="Seq"),
    FormField("publisher", "Publisher or printer", "C", "C", "Name and place, if printed"),
    FormField("creator_role", "Role of the estate's creator", "C", "C", "One of: speaker, chair, organiser, participant, unknown", kind="choice", choices=("speaker", "chair", "organiser", "participant", "unknown")),
    # D. Papers, talks and manuscripts
    FormField("stage", "Stage of the text", "D", "D", "One of: notes, draft, fair copy, version sent for publication, printed offprint", True, kind="choice", choices=("notes", "draft", "fair copy", "version sent for publication", "printed offprint")),
    FormField("occasion", "Occasion", "D", "D", "Conference, lecture series or journal it was written for", True),
    FormField("published_as", "Later published?", "D", "D", "Full reference, if known"),
    FormField("differs", "Differs from the published version?", "D", "D", "One of: unknown, minor differences, substantial differences", kind="choice", choices=("unknown", "minor differences", "substantial differences")),
)

FIELD_IDS: tuple[str, ...] = tuple(f.id for f in FORM_FIELDS)
FIELDS_BY_ID: dict[str, FormField] = {f.id: f for f in FORM_FIELDS}


def xmp_property(field: FormField) -> tuple[str, str, str]:
    """(namespace URI, prefix, local name) of a field's XMP property."""
    if field.dc:
        return DC_NAMESPACE, DC_PREFIX, field.dc
    return AE_NAMESPACE, AE_PREFIX, field.id


def normalize_label(label: str) -> str:
    """Normalize a field label for matching: lower case, single spaces, straight apostrophes."""
    label = label.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", label).strip().lower()


FIELDS_BY_LABEL: dict[str, FormField] = {normalize_label(f.label): f for f in FORM_FIELDS}
