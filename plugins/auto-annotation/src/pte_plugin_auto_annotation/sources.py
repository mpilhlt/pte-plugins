"""
Server side: resolving the inputs of an evaluation from the editor's data.

Given a document id and a variant, finds the reference version (the document's gold version of the
variant, or any version given by its stable id), the version the model corrects (by default the
extraction the reference was derived from, else the earliest extraction of the same document and
variant; see versions.is_extraction), the variant's unit path (from the extractors' `reviewUnits`) and the rules (the machine refs of the
reference version's editorialDecl, without user overrides, so that every model sees the same text).
For zone documents (see zones.py), also the zone labels and the line layout.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlparse

from fastapi_app.lib.core.url_cache import UrlCache
from fastapi_app.lib.extraction.registry import ExtractorRegistry
from fastapi_app.lib.i18n.messages import ParamValue, UserMessage, user_message
from fastapi_app.lib.models.models import FileMetadata
from fastapi_app.lib.permissions.access_control import check_file_access
from fastapi_app.lib.repository.file_repository import FileRepository
from fastapi_app.lib.storage.file_storage import FileStorage
from fastapi_app.lib.utils.annotation_rules_utils import extract_annotation_rule_refs, fetch_rule_excerpt

from .versions import is_extraction
from .zones import ZONES_AVAILABLE, ZoneLayout

try:
    from fastapi_app.plugin_api import get_line_layout
except ImportError:  # editor older than plugin API 1.5: no zone documents
    pass

logger = logging.getLogger(__name__)

class SourceError(Exception):
    """
    An input of the evaluation cannot be resolved; `status` is the HTTP status to answer with. The
    message is a text, or a message for the user with its code (`user_message`), whose English text
    is the exception text.
    """

    def __init__(self, message: str | UserMessage, status: int = 422):
        self.user_message = message if isinstance(message, UserMessage) else None
        super().__init__(message.message if isinstance(message, UserMessage) else message)
        self.status = status

    @property
    def detail(self) -> str | dict[str, str | dict[str, ParamValue]]:
        """The `detail` of the HTTP error: the message with its code if it has one, else the text."""
        return self.user_message.model_dump() if self.user_message is not None else str(self)


@dataclass(frozen=True)
class ResolvedSource:
    """The inputs of an evaluation (see evaluation.EvalSource)."""

    doc_id: str
    reference_stable_id: str
    reference_is_gold: bool
    input_stable_id: str
    input_choice: str  # how the input was chosen: "given", "lineage" or "earliest"
    input_is_extraction: bool
    variant: str | None
    unit_path: str | None
    gold_xml: str
    input_xml: str
    rules: list[tuple[str, str, str]]  # (category, text, url)
    segmenting: bool = False
    # For zone documents: the zone labels and the line layout (see zones.py)
    zones: ZoneLayout | None = None


def is_safe_fetch_url(url: str) -> bool:
    """
    Plain http(s) to a globally routable address only, failing closed. The rule refs come from
    document content, which users edit, so they are not fetched from internal addresses. Same check
    as the annotation-review plugin's; a candidate for the core.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except (socket.gaierror, UnicodeError, ValueError):
        return False
    return all(ipaddress.ip_address(info[4][0]).is_global for info in infos)


def review_unit_path(variant: str | None, registry: ExtractorRegistry | None = None) -> str | None:
    """The unit path an extractor declares for the variant, or None for the automatic default."""
    if not variant:
        return None
    for info in (registry or ExtractorRegistry.get_instance()).list_extractors(available_only=False):
        path = (info.get("reviewUnits") or {}).get(variant)
        if path:
            return str(path)
    return None


def is_segmenting_variant(variant: str | None, registry: ExtractorRegistry | None = None) -> bool:
    """
    Whether an extractor declares the variant as segmenting (`segmentingVariants` in its info): its
    review units may be split and merged by a correction.
    """
    if not variant:
        return False
    return any(
        variant in (info.get("segmentingVariants") or [])
        for info in (registry or ExtractorRegistry.get_instance()).list_extractors(available_only=False)
    )


def zone_label_entries(variant: str | None, registry: ExtractorRegistry | None = None) -> list[dict[str, object]] | None:
    """
    The zone labels an extractor declares for the variant (`zoneLabels` in its info), or None if it
    is not a zone document or the editor cannot read zone documents (before plugin API 1.5).
    """
    if not variant or not ZONES_AVAILABLE:
        return None
    for info in (registry or ExtractorRegistry.get_instance()).list_extractors(available_only=False):
        entries = (info.get("zoneLabels") or {}).get(variant)
        if isinstance(entries, list):
            return [dict(e) for e in entries]
    return None


def zone_layout(
    xmls: list[str], doc_id: str, variant: str | None, registry: ExtractorRegistry | None = None
) -> ZoneLayout | None:
    """
    The zone labels and line layout of a zone document, from the first of its versions `xmls` whose
    layout the editor finds; None if the variant is not a zone document.

    Raises:
        SourceError: the layout is missing.
    """
    labels = zone_label_entries(variant, registry)
    if labels is None:
        return None
    for xml in xmls:
        layout = get_line_layout(xml, doc_id, variant)
        if layout is not None:
            return ZoneLayout(labels, list(layout.pages), [list(h) for h in layout.hints])
    raise SourceError(user_message("plugin.auto-annotation:errors.missing_layout"))


def gather_rules(
    xml: str, cache: UrlCache, is_safe: Callable[[str], bool] | None = None
) -> list[tuple[str, str, str]]:
    """
    (category, text, url) for every editorialDecl category, from its machine ref, else its human ref.

    Raises:
        SourceError: no rule could be fetched.
    """
    is_safe = is_safe or is_safe_fetch_url
    rules: list[tuple[str, str, str]] = []
    for entry in extract_annotation_rule_refs(xml):
        refs = sorted(entry["refs"], key=lambda r: r["subtype"] != "machine")
        if not refs:
            continue
        url = refs[0]["target"]
        if not is_safe(url):
            logger.warning(f"auto-annotation: skipping rule category '{entry['category']}' - unsafe URL {url!r}")
            continue
        try:
            rules.append((entry["category"], fetch_rule_excerpt(url, cache, allow_redirects=False), url))
        except Exception as e:  # noqa: BLE001 - one unreachable category is skipped, not fatal
            logger.warning(f"auto-annotation: skipping rule category '{entry['category']}' - {url}: {e}")
    if not rules:
        raise SourceError(user_message("plugin.auto-annotation:errors.no_rules"))
    return rules


def read_tei(storage: FileStorage, file: FileMetadata) -> str:
    """The content of a TEI file.

    Raises:
        SourceError: the content is missing.
    """
    content = storage.read_file(file.id, "tei")
    if content is None:
        raise SourceError(user_message("plugin.auto-annotation:errors.no_content", {"stable_id": file.stable_id}), 404)
    return content.decode("utf-8")


def tei_file(repo: FileRepository, stable_id: str) -> FileMetadata:
    """The TEI file with the stable id.

    Raises:
        SourceError: there is none.
    """
    file = repo.get_file_by_stable_id(stable_id)
    if file is None or file.file_type != "tei":
        raise SourceError(user_message("plugin.auto-annotation:errors.no_tei_file", {"stable_id": stable_id}), 404)
    return file


def find_reference(
    repo: FileRepository, doc_id: str | None, variant: str | None, reference_stable_id: str | None
) -> FileMetadata:
    """
    The reference version: the one given by its stable id, else the document's gold version of the
    variant.

    Raises:
        SourceError: neither a document nor a reference is given, a document without a variant, the reference belongs to another
            document or variant, or the document has no or several gold versions of the variant.
    """
    if reference_stable_id:
        reference = tei_file(repo, reference_stable_id)
        if doc_id and reference.doc_id != doc_id:
            raise SourceError(f"{reference_stable_id} belongs to document {reference.doc_id}, not {doc_id}")
        if variant and reference.variant != variant:
            raise SourceError(f"{reference_stable_id} is of variant {reference.variant!r}, not {variant!r}")
        return reference
    if not doc_id:
        raise SourceError("Pass a document id or the stable id of a reference version")
    if not variant:
        raise SourceError("Pass the variant of the document's gold version, or the stable id of a reference version")
    golds = [
        f for f in repo.get_files_by_doc_id(doc_id)
        if f.file_type == "tei" and f.variant == variant and f.is_gold_standard
    ]
    if len(golds) != 1:
        found = "no gold version" if not golds else f"{len(golds)} gold versions ({', '.join(f.stable_id for f in golds)})"
        raise SourceError(f"Document {doc_id} has {found} of variant {variant!r}; pass the reference version explicitly", 404 if not golds else 422)
    return golds[0]


def lineage(repo: FileRepository, reference: FileMetadata) -> list[FileMetadata]:
    """
    The versions the reference was derived from (following parent_stable_id) with the same
    document and variant, oldest first.
    """
    ancestors: list[FileMetadata] = []
    seen = {reference.stable_id}
    parent_id = reference.parent_stable_id
    while parent_id and parent_id not in seen:
        seen.add(parent_id)
        parent = repo.get_file_by_stable_id(parent_id)
        if parent is None or parent.file_type != "tei" or parent.doc_id != reference.doc_id or parent.variant != reference.variant:
            break
        ancestors.append(parent)
        parent_id = parent.parent_stable_id
    return ancestors[::-1]


def find_input(repo: FileRepository, storage: FileStorage, reference: FileMetadata) -> tuple[FileMetadata, str, str]:
    """
    The extraction the reference was derived from (the oldest extraction in its lineage), else the
    earliest extraction of the document and variant.

    Returns:
        (version, how it was chosen: "lineage" or "earliest", its XML)

    Raises:
        SourceError: the document has no extraction of the variant.
    """
    for version in lineage(repo, reference):
        xml = read_tei(storage, version)
        if is_extraction(xml):
            return version, "lineage", xml
    # get_all_versions() leaves out gold versions; a non-gold reference is left out here
    versions = sorted(
        (v for v in repo.get_all_versions(reference.doc_id, reference.variant) if v.stable_id != reference.stable_id),
        key=lambda v: (v.version or 0, str(v.created_at)),
    )
    for version in versions:
        xml = read_tei(storage, version)
        if is_extraction(xml):
            return version, "earliest", xml
    raise SourceError(
        user_message("plugin.auto-annotation:errors.no_extraction", {"doc_id": reference.doc_id, "variant": reference.variant}),
        404,
    )


def resolve_source(
    doc_id: str | None,
    variant: str | None,
    reference_stable_id: str | None,
    input_stable_id: str | None,
    user: dict[str, object],
    repo: FileRepository,
    storage: FileStorage,
    cache: UrlCache,
    with_rules: bool = True,
) -> ResolvedSource:
    """
    Resolve the reference version (see find_reference), the input version, the unit path and the rules.
    The input version is the given one, else the extraction found by find_input.

    Raises:
        SourceError: a file is missing or not readable by the user, or no reference, input version
            or rule can be found.
    """
    reference = find_reference(repo, doc_id, variant, reference_stable_id)
    if not check_file_access(reference, user, "read"):
        raise SourceError(user_message("plugin.auto-annotation:errors.no_read_access", {"stable_id": reference.stable_id}), 403)

    if input_stable_id:
        source = tei_file(repo, input_stable_id)
        if source.doc_id != reference.doc_id:
            raise SourceError(user_message("plugin.auto-annotation:errors.other_document", {"stable_id": input_stable_id, "reference": reference.stable_id}))
        if not check_file_access(source, user, "read"):
            raise SourceError(user_message("plugin.auto-annotation:errors.no_read_access", {"stable_id": source.stable_id}), 403)
        input_xml = read_tei(storage, source)
        input_choice = "given"
    else:
        source, input_choice, input_xml = find_input(repo, storage, reference)
        if not check_file_access(source, user, "read"):
            raise SourceError(user_message("plugin.auto-annotation:errors.no_read_access", {"stable_id": source.stable_id}), 403)

    gold_xml = read_tei(storage, reference)
    zones = zone_layout([input_xml, gold_xml], reference.doc_id, reference.variant)
    return ResolvedSource(
        doc_id=reference.doc_id,
        reference_stable_id=reference.stable_id,
        reference_is_gold=bool(reference.is_gold_standard),
        input_stable_id=source.stable_id,
        input_choice=input_choice,
        input_is_extraction=is_extraction(input_xml),
        variant=reference.variant,
        unit_path=review_unit_path(reference.variant),
        gold_xml=gold_xml,
        input_xml=input_xml,
        rules=gather_rules(gold_xml, cache) if with_rules else [],
        segmenting=is_segmenting_variant(reference.variant),
        zones=zones,
    )
