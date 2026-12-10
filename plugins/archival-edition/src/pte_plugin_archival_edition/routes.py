"""
Routes of the upload method "Archival document from images".

- GET  /api/plugins/archival-edition/upload                 the upload page (form + photographs)
- POST /api/plugins/archival-edition/documents              create a document from images and a description
- GET  /api/plugins/archival-edition/documents/jobs/{id}    status and result of the job of a POST

The upload page runs with the plugin session cookie, which only covers /api/plugins/; it therefore
gets the field list, collections and models embedded in the page and polls its job here instead of
through /api/v1/jobs. Scripts (scripts/upload_documents.py) may use either.
"""

import json
import logging
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi_jobqueue import Job, JobManager, JobNotFound
from pydantic import BaseModel, Field

from fastapi_app.lib.jobs import get_job_manager
from fastapi_app.lib.permissions.user_utils import get_user_collections, user_has_collection_access
from fastapi_app.lib.plugins.plugin_tools import load_plugin_html
from fastapi_app.lib.utils.collection_utils import get_collections_with_details, validate_collection
from fastapi_app.plugin_api import (
    ExtractAfter,
    FieldValue,
    FileRepository,
    FromImagesError,
    FromImagesParams,
    LLMProviderRegistry,
    MetadataField,
    StagedFile,
    check_new_doc_id,
    get_file_repository,
    get_settings,
    new_staging_dir,
    require_authenticated_user,
    submit_from_images_job,
)

from .config import EMBEDDED_EXTRACTOR_ID, PLUGIN_ID, UPLOAD_VERSION_LABEL, VARIANT_ID
from .fields import FIELD_IDS, FIELDS_BY_ID, PART_DOC_TYPES
from .metadata import FIELD_PREFIX, METADATA_FIELDS, field_id, form_values

logger = logging.getLogger(__name__)

router = APIRouter(prefix=f"/api/plugins/{PLUGIN_ID}", tags=[PLUGIN_ID])

IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".heif", ".bmp", ".gif")
CHUNK = 1024 * 1024


class UploadDescription(BaseModel):
    """The `metadata` part of an upload."""

    collection: str = Field(..., min_length=1)
    fields: dict[str, FieldValue] = Field(default_factory=dict, description="Form entries by field id (doc_id, ...) or registry id (archival.doc_id, ...)")
    options: dict[str, str] = Field(default_factory=dict, description="transcribe (yes/no), provider_id, model_id")
    pages: list[dict[str, str | int]] = Field(default_factory=list, description="Per uploaded image, in page order: label, rotation")


class UploadJobStatus(BaseModel):
    """The state of an upload job, for the upload page."""

    id: str
    status: str
    phase: str = ""
    done: int | None = None
    total: int | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


def entries_from_fields(fields: dict[str, FieldValue]) -> dict[str, str]:
    """Form entries (field id -> entry as typed) from form ids or registry ids; lists joined with semicolons."""
    entries: dict[str, str] = {}
    for key, value in fields.items():
        form_key = key.removeprefix(FIELD_PREFIX)
        if form_key not in FIELD_IDS:
            continue  # core.* and unknown ids: derived from the form entries
        if isinstance(value, list):
            text = "; ".join(str(v).strip() for v in value if isinstance(v, str) and v.strip())
        else:
            text = str(value).strip()
        if text:
            entries[form_key] = text
    return entries


def zip_image_names(path: Path) -> list[str]:
    """The base names of the images in a ZIP archive, in the natural order of their paths (as the core orders them)."""
    def natural(name: str) -> list[int | str]:
        return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]

    with zipfile.ZipFile(path) as archive:
        names = [
            n for n in archive.namelist()
            if not n.endswith("/") and "__MACOSX" not in n and not Path(n).name.startswith(".") and n.lower().endswith(IMAGE_SUFFIXES)
        ]
    return [Path(n).name for n in sorted(names, key=natural)]


def _http_error(error: FromImagesError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=str(error))


@router.post("/documents", response_model=Job, status_code=202)
async def create_document(
    http_request: Request,
    metadata: str = Form(..., description="JSON: {collection, fields, options, pages}"),
    images: list[UploadFile] = File(default=[], description="The photographs, in page order"),
    archive: UploadFile | None = File(default=None, description="A ZIP archive of the photographs instead of images"),
    repo: FileRepository = Depends(get_file_repository),
    manager: JobManager = Depends(get_job_manager),
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> Job:
    """
    Create an archival document from photographs and a description: a job builds the PDF (the
    images losslessly, the description in its XMP metadata, the page labels as PDF page labels) and
    extracts the TEI from it with the embedded-description extractor, as the version "Upload from
    images". Only new document IDs are accepted (409 otherwise). The job's result is that of
    `files.from-images`: `{stable_id, doc_id, pages, labels, skipped, xml, extraction_error}`.
    """
    try:
        description = UploadDescription.model_validate_json(metadata)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid metadata: {e}") from e
    entries = entries_from_fields(description.fields)
    try:
        doc_id = check_new_doc_id(repo, entries.get("doc_id", ""))
    except FromImagesError as e:
        raise _http_error(e) from e
    entries["doc_id"] = doc_id
    settings = get_settings()
    if not validate_collection(description.collection, settings.db_dir):
        raise HTTPException(status_code=400, detail=f"Unknown collection: {description.collection}")
    if not user_has_collection_access(user, description.collection, settings.db_dir):
        raise HTTPException(status_code=403, detail=f"No access to collection: {description.collection}")

    uploads = [u for u in images if u.filename]
    if archive is not None and archive.filename:
        if uploads:
            raise HTTPException(status_code=400, detail="Upload either images or one ZIP archive")
        if not archive.filename.lower().endswith(".zip"):
            raise HTTPException(status_code=400, detail=f"{archive.filename}: not a ZIP archive")
        uploads = [archive]
    if not uploads:
        raise HTTPException(status_code=400, detail="No photographs")
    for upload in uploads:
        name = (upload.filename or "").lower()
        if upload is not archive and not name.endswith(IMAGE_SUFFIXES):
            raise HTTPException(status_code=400, detail=f"{upload.filename}: not an image")
    if description.pages and archive is None and len(description.pages) != len(uploads):
        raise HTTPException(status_code=400, detail=f"{len(description.pages)} pages described for {len(uploads)} images")

    labels = [str(p.get("label") or "") for p in description.pages] or None
    rotations = [int(p.get("rotation") or 0) for p in description.pages] or None
    if rotations and any(r % 90 for r in rotations):
        raise HTTPException(status_code=400, detail="Rotations must be multiples of 90 degrees")

    directory = new_staging_dir()
    try:
        staged: list[StagedFile] = []
        for index, upload in enumerate(uploads):
            name = upload.filename or f"file-{index}"
            stored = f"{index:05d}{Path(name).suffix.lower()}"
            with (directory / stored).open("wb") as out:
                while chunk := await upload.read(CHUNK):
                    out.write(chunk)
            staged.append(StagedFile(stored=stored, name=name))

        # the image files and their page labels: "Image files" of the form, ae:pages in the XMP
        names = zip_image_names(directory / staged[0].stored) if archive is not None and uploads[0] is archive else [s.name for s in staged]
        page_labels = labels or [str(i + 1) for i in range(len(names))]
        entries["image_files"] = "; ".join(f"{n} = {page_labels[i]}" if i < len(page_labels) and page_labels[i] else n for i, n in enumerate(names))

        values = form_values(entries)
        options = {k: v for k, v in description.options.items() if k in ("transcribe", "provider_id", "model_id") and v}
        params = FromImagesParams(
            staging=directory.name,
            files=staged,
            doc_id=doc_id,
            collection=description.collection,
            order="given",
            labels=labels,
            rotations=rotations,
            title=str(values.get("core.title") or doc_id),
            variant=VARIANT_ID,
            metadata=values,
            extract=ExtractAfter(extractor=EMBEDDED_EXTRACTOR_ID, options={**options, "version_label": UPLOAD_VERSION_LABEL}),
            base_url=str(http_request.base_url).rstrip("/"),
        )
        job = await submit_from_images_job(manager, params, user)
    except FromImagesError as e:
        shutil.rmtree(directory, ignore_errors=True)
        raise _http_error(e) from e
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    logger.info("Archival edition: job %s creates document %s from %d upload(s)", job.id, doc_id, len(staged))
    return job


@router.get("/documents/jobs/{job_id}", response_model=UploadJobStatus)
async def upload_job_status(
    job_id: str,
    manager: JobManager = Depends(get_job_manager),
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> UploadJobStatus:
    """The state of an upload job of the user (404 for other jobs)."""
    try:
        job = await manager.get(job_id)
    except JobNotFound as e:
        raise HTTPException(status_code=404, detail="Job not found") from e
    if job.owner != user.get("username") and "*" not in user.get("roles", []):
        raise HTTPException(status_code=404, detail="Job not found")
    progress = job.progress
    error = job.error.message if job.error else None
    result = job.result if isinstance(job.result, dict) else None
    return UploadJobStatus(
        id=job.id, status=str(job.status), phase=(progress.phase or "") if progress else "",
        done=progress.done if progress else None, total=progress.total if progress else None,
        result=result, error=error,
    )


def field_info(field: MetadataField) -> dict[str, Any]:
    """A field as the metadata form component expects it (as GET /api/v1/metadata/fields lists it)."""
    return {
        "id": field.id, "label": field.label, "kind": field.kind, "help": field.help, "section": field.section,
        "order": field.order, "required": field.required, "repeatable": field.repeatable, "choices": list(field.choices),
        "xmp": field.xmp.qname if field.xmp else None,
    }


def page_context(user: dict[str, Any]) -> dict[str, Any]:
    """Data embedded in the upload page: form fields, parts by document type, collections, vision models."""
    settings = get_settings()
    accessible = get_user_collections(user, settings.db_dir)
    collections = [
        {"id": c["id"], "name": c.get("name") or c["id"]}
        for c in (get_collections_with_details(settings.db_dir) or [])
        if accessible is None or c.get("id") in accessible
    ]
    models: list[dict[str, str]] = []
    for provider in LLMProviderRegistry.get_instance().list_providers(available_only=True):
        try:
            for model in provider.list_models():
                if "vision" in model.get("capabilities", ()):
                    models.append({"provider_id": provider.id, "model_id": model["id"], "label": f"{provider.label}: {model.get('label') or model['id']}"})
        except Exception as e:  # one unreachable provider must not break the page
            logger.warning("Cannot list the models of %s: %s", provider.id, e)
    fields = [field_info(f) for f in METADATA_FIELDS if f.id.startswith(FIELD_PREFIX) and f.id != field_id("image_files")]
    parts = {field_id(f.id): f.part for f in FIELDS_BY_ID.values()}
    return {"fields": fields, "parts": parts, "partDocTypes": PART_DOC_TYPES, "collections": collections, "models": models}


@router.get("/upload", response_class=HTMLResponse)
async def upload_page(user: dict[str, Any] = Depends(require_authenticated_user)) -> HTMLResponse:
    """The upload page of "Archival document from images"."""
    page = load_plugin_html(__file__, "upload.html")
    # embedded in <script type="application/json">, whose content is not HTML-decoded
    data = json.dumps(page_context(user), ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(page.replace("__ARCHIVAL_UPLOAD_CONTEXT__", data))
