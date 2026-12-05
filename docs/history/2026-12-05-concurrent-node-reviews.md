# Concurrent node reviews in "Annotation auto-review"

Request (Christian, 2026-12-05): disable the "Annotation auto-review" button only for the unit that is being reviewed, so that reviews of other units can be started while one runs.

## Changes (annotation-review extension)

- The single `_running` flag became a map of running reviews keyed by document and navigation xpath (`null` for the whole document).
- The focus-mode button is disabled only while its node or the whole document is reviewed; `onXpathChange()` updates it when the user navigates. The Tools menu item ("Review document annotations") stays disabled while any review of the document runs, since the whole-document review covers all nodes.
- Each review gets its own progress widget (`annotation-review`, `annotation-review-2`, ... reused as runs end, so stored widget positions stay bounded).
- A node review replaces only the earlier findings inside the node's current range instead of clearing all findings, so findings of a review running at the same time are kept.
- Unit marks: when the editor text differs from the text sent for review (e.g. another review wrote its marks into the header meanwhile, or the user edited elsewhere), the chunk position is found again by its text (if it occurs exactly once), so the pages of zone documents are still marked.

## Backend

The `/plan` and `/review` routes are stateless per request; concurrent requests need no change. Unit marks are written synchronously by `unit-review.setMarks()`, so concurrent reviews do not overwrite each other's marks.

## Not changed

Overlapping nodes (e.g. a page and a `<bibl>` inside it, reached by different navigation xpaths) can be reviewed at the same time; their findings are de-duplicated by `FindingsDisplay.append()`.
