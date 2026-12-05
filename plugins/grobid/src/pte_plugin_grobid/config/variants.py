"""Supported GROBID variant and flavor lists."""

SUPPORTED_VARIANTS: list[str] = [
    # Training variants (use /api/createTraining endpoint)
    "grobid.training.header.affiliation",
    "grobid.training.header.authors",
    "grobid.training.header.date",
    "grobid.training.header",
    "grobid.training.segmentation",
    "grobid.training.references",
    "grobid.training.references.authors",
    "grobid.training.references.referenceSegmenter",
    "grobid.training.table",
    "grobid.training.figure",

    # Service variants (use direct API endpoints)
    "grobid.service.fulltext",
    "grobid.service.references",
]

VARIANT_INFO: dict[str, dict[str, str]] = {
    "grobid.training.segmentation": {
        "label": "Document segmentation",
        "description": "Training data for the GROBID model 'segmentation', which divides the pages of a document into zones: cover, header, body, footnotes, page headers and footers, bibliography, annexes and acknowledgements.",
    },
    "grobid.training.header": {
        "label": "Header",
        "description": "Training data for the GROBID model 'header', which identifies the bibliographic metadata of a document in its header zone: title, authors, affiliations, abstract, keywords, dates and publication details.",
    },
    "grobid.training.header.authors": {
        "label": "Header author names",
        "description": "Training data for the GROBID model 'name-header', which splits the author names of the document header into forenames, surnames, titles and other name parts.",
    },
    "grobid.training.header.affiliation": {
        "label": "Header affiliations",
        "description": "Training data for the GROBID model 'affiliation-address', which splits the affiliations of the document header into institutions, departments and address parts.",
    },
    "grobid.training.header.date": {
        "label": "Header dates",
        "description": "Training data for the GROBID model 'date', which splits the dates of the document header into day, month and year.",
    },
    "grobid.training.references.referenceSegmenter": {
        "label": "Reference segmentation",
        "description": "Training data for the GROBID model 'reference-segmenter', which splits the bibliography and footnote zones into individual references.",
    },
    "grobid.training.references": {
        "label": "References",
        "description": "Training data for the GROBID model 'citation', which identifies the fields of a single reference: authors, title, container title, editors, volume, pages, date, publisher and so on.",
    },
    "grobid.training.references.authors": {
        "label": "Reference author names",
        "description": "Training data for the GROBID model 'name-citation', which splits the author and editor names of references into forenames, surnames and other name parts.",
    },
    "grobid.training.table": {
        "label": "Tables",
        "description": "Training data for the GROBID model 'table', which identifies the parts of a table: label, heading, content, notes.",
    },
    "grobid.training.figure": {
        "label": "Figures",
        "description": "Training data for the GROBID model 'figure', which identifies the parts of a figure: label, heading, caption and content.",
    },
    "grobid.service.fulltext": {
        "label": "Full text",
        "description": "Full TEI document from the GROBID service processFulltextDocument, which runs the whole model cascade (segmentation, header, full text, references and more).",
    },
    "grobid.service.references": {
        "label": "Reference list",
        "description": "Bibliography of the document from the GROBID service processReferences, which runs the models 'segmentation', 'reference-segmenter', 'citation' and 'name-citation'.",
    },
}
"""Display metadata of the variants for the Model Variant menu (``variantInfo`` of the extractor info)."""

PROCESSING_FLAVORS: list[str] = [
    "default",
    "article/footnotes-refs",
]
