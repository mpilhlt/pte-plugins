"""
Routes of the translation plugin under ``/api/plugins/translations``. All of them require the role
``translator`` or ``admin``; publishing on the instance requires ``admin``.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse, Response
from fastapi_jobqueue import Job, JobManager, Principal
from fastapi_jobqueue.errors import JobNotFound
from pydantic import BaseModel, Field

from fastapi_app.lib.i18n.messages import user_error
from fastapi_app.lib.jobs import get_job_manager
from fastapi_app.lib.permissions.acl_utils import user_is_admin
from fastapi_app.plugin_api import (
    GITHUB_SECRET_SERVICE,
    CatalogSource,
    GitHubError,
    InstanceCatalogError,
    MissingSecretError,
    ModelAccessDenied,
    find_source,
    github_pull_request_state,
    list_instance_locales,
    load_plugin_html,
    open_github_pull_request,
    require_translator_or_admin,
    require_user_secret,
    resolve_inference_model,
    shipped_locales,
)

from . import catalogs, upstream
from .drafting import DRAFT_JOB_TYPE, DraftParams, current_sources
from .workspace import WorkspaceError, list_locales, read_glossary, write_glossary

logger = logging.getLogger(__name__)

PLUGIN_ID = "translations"
router = APIRouter(prefix=f"/api/plugins/{PLUGIN_ID}", tags=[PLUGIN_ID])

User = dict[str, Any]


def get_sources() -> list[CatalogSource]:
    """The catalog sources (dependency, so tests can replace it)."""
    return current_sources()


def _source(sources: list[CatalogSource], namespace: str) -> CatalogSource:
    source = find_source(sources, namespace)
    if source is None:
        raise user_error(404, "plugin.translations:errors.unknown_source", namespace=namespace)
    return source


def _view(sources: list[CatalogSource], namespace: str, locale: str) -> catalogs.CatalogView:
    source = _source(sources, namespace)
    if locale == catalogs.ENGLISH:
        raise user_error(400, "plugin.translations:errors.english")
    try:
        return catalogs.load_view(source, locale)
    except (WorkspaceError, InstanceCatalogError) as error:
        raise user_error(400, "plugin.translations:errors.invalid", error=str(error))


def _require_admin(user: User) -> None:
    if not user_is_admin(user):
        raise user_error(403, "plugin.translations:errors.admin_required")


def _locales(sources: list[CatalogSource]) -> list[str]:
    locales = [locale for locale in shipped_locales(sources) if locale != catalogs.ENGLISH]
    for extra in list_instance_locales() + list_locales():
        if extra not in locales:
            locales.append(extra)
    return locales


@router.get("/view", response_class=HTMLResponse)
async def view(user: User = Depends(require_translator_or_admin)) -> HTMLResponse:
    """The page of the plugin (overview and editor)."""
    return HTMLResponse(content=load_plugin_html(__file__, "view.html"))


@router.get("/overview")
def overview(
    locale: list[str] = Query(default=[]),
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, object]:
    """The sources with their counts per locale, the locales and the published locales."""
    locales = _locales(sources)
    for extra in locale:
        if extra != catalogs.ENGLISH and extra not in locales:
            locales.append(extra)
    published = list_instance_locales()
    return {
        "locales": locales,
        "published": published,
        "is_admin": user_is_admin(user),
        "sources": [
            {
                "namespace": source.namespace,
                "label": source.label,
                "origin": source.origin,
                "plugin_id": source.plugin_id,
                "repository": source.repository,
                "path": source.path,
                "locales": {loc: catalogs.summary(catalogs.load_view(source, loc)) for loc in locales},
            }
            for source in sources
        ],
    }


@router.get("/catalog")
def catalog(
    namespace: str,
    locale: str,
    plurals: str = "one,other",
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, object]:
    """The rows of the editor for a source and locale; ``plurals`` are the locale's plural categories."""
    view_ = _view(sources, namespace, locale)
    categories = [category for category in plurals.split(",") if category]
    return {"namespace": namespace, "locale": locale, "summary": catalogs.summary(view_), "rows": catalogs.rows(view_, categories)}


class MessageRequest(BaseModel):
    """A translator's message."""

    namespace: str
    locale: str
    key: str
    text: str
    base: str | None = Field(default=None, description="The message the client started from, for the conflict check")
    state: Literal["reviewed", "draft"] = "reviewed"


@router.put("/message")
def save_message(
    body: MessageRequest,
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, object]:
    """Store a message in the workspace (409 if it changed since the client loaded it)."""
    view_ = _view(sources, body.namespace, body.locale)
    try:
        catalogs.save_message(view_, body.key, body.text, body.base, body.state, user["username"])
    except catalogs.InvalidMessage as error:
        raise user_error(400, "plugin.translations:errors.invalid", error="; ".join(error.problems))
    except catalogs.EditConflict as error:
        raise user_error(409, "plugin.translations:errors.conflict", current=error.current or "")
    return catalogs.form_row(view_, body.key)


class KeysRequest(BaseModel):
    """Keys of a source and locale."""

    namespace: str
    locale: str
    keys: list[str]


class StateRequest(KeysRequest):
    """New state of keys."""

    state: Literal["reviewed", "draft"] = "reviewed"


@router.post("/state")
def set_state(
    body: StateRequest,
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, int]:
    """Mark messages reviewed or draft."""
    view_ = _view(sources, body.namespace, body.locale)
    return {"changed": catalogs.set_state(view_, body.keys, body.state, user["username"])}


@router.post("/revert")
def revert(
    body: KeysRequest,
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, int]:
    """Remove messages from the workspace, so that the shipped ones apply again."""
    view_ = _view(sources, body.namespace, body.locale)
    return {"removed": catalogs.revert(view_, body.keys)}


class LocaleRequest(BaseModel):
    """A locale."""

    locale: str


@router.post("/publish")
def publish(
    body: LocaleRequest,
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, int]:
    """Copy the workspace of a locale to the instance layer (admins)."""
    _require_admin(user)
    messages = namespaces = 0
    for source in sources:
        count = catalogs.publish(_view(sources, source.namespace, body.locale))
        messages += count
        namespaces += 1 if count else 0
    logger.info(f"{user['username']} published {messages} messages of {body.locale} in {namespaces} namespaces")
    return {"messages": messages, "namespaces": namespaces}


@router.post("/unpublish")
def unpublish(body: LocaleRequest, user: User = Depends(require_translator_or_admin)) -> dict[str, int]:
    """Remove the instance catalogs of a locale (admins)."""
    _require_admin(user)
    try:
        return {"namespaces": catalogs.unpublish(body.locale)}
    except InstanceCatalogError as error:
        raise user_error(400, "plugin.translations:errors.invalid", error=str(error))


@router.get("/export")
def export(
    locale: str,
    scope: Literal["changed", "all"] = "changed",
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> Response:
    """A ZIP of the catalog and status files of a locale in repository layout."""
    views = [_view(sources, source.namespace, locale) for source in sources]
    views = [v for v in views if (v.workspace if scope == "changed" else v.effective)]
    if not views:
        raise user_error(404, "plugin.translations:errors.nothing_to_export")
    return Response(
        content=catalogs.export_zip(views),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="translations-{locale}.zip"'},
    )


class ImportRequest(BaseModel):
    """An i18next JSON catalog for a source and locale."""

    namespace: str
    locale: str
    catalog: dict[str, Any]


@router.post("/import")
def import_catalog(
    body: ImportRequest,
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, object]:
    """Import messages as drafts."""
    return catalogs.import_catalog(_view(sources, body.namespace, body.locale), body.catalog, user["username"])


@router.get("/glossary")
def get_glossary(locale: str, user: User = Depends(require_translator_or_admin)) -> dict[str, str]:
    """The glossary of a locale."""
    try:
        return {"locale": locale, "text": read_glossary(locale)}
    except WorkspaceError as error:
        raise user_error(400, "plugin.translations:errors.invalid", error=str(error))


class GlossaryRequest(BaseModel):
    """The glossary of a locale."""

    locale: str
    text: str


@router.put("/glossary")
def put_glossary(body: GlossaryRequest, user: User = Depends(require_translator_or_admin)) -> dict[str, str]:
    """Store the glossary of a locale."""
    try:
        write_glossary(body.locale, body.text)
    except WorkspaceError as error:
        raise user_error(400, "plugin.translations:errors.invalid", error=str(error))
    return {"locale": body.locale, "text": read_glossary(body.locale)}


@router.get("/models")
def models(user: User = Depends(require_translator_or_admin)) -> dict[str, object]:
    """The models the user may run drafts on, and the instance default."""
    from fastapi_app.lib.llm.default_model import get_default_model
    from fastapi_app.routers.llm import list_providers

    default = get_default_model()
    providers = [
        {"id": p.id, "label": p.label, "key_required": p.key_required, "error": p.error, "models": [{"id": m.id, "label": m.label} for m in p.models]}
        for p in list_providers(current_user=user)
    ]
    return {"providers": providers, "default": {"provider_id": default[0], "model_id": default[1]} if default else None}


@router.post("/draft", status_code=202)
async def start_draft(
    body: DraftParams,
    user: User = Depends(require_translator_or_admin),
    manager: JobManager = Depends(get_job_manager),
) -> Job:
    """Start a draft job; the model is checked first, so that a missing key is reported at once."""
    if body.locale == catalogs.ENGLISH:
        raise user_error(400, "plugin.translations:errors.english")
    try:
        resolve_inference_model({"provider_id": body.provider_id, "model_id": body.model_id, "username": user["username"]})
    except MissingSecretError:
        raise user_error(400, "plugin.translations:errors.key_required")
    except ModelAccessDenied:
        raise user_error(403, "plugin.translations:errors.model_denied")
    except ValueError as error:
        raise user_error(400, "plugin.translations:errors.invalid", error=str(error))
    return await manager.submit(DRAFT_JOB_TYPE, body, owner=user["username"])


async def _own_draft_job(job_id: str, user: User, manager: JobManager) -> Job:
    try:
        job = await manager.get(job_id)
    except JobNotFound:
        raise user_error(404, "plugin.translations:errors.job_not_found")
    principal = Principal(id=user["username"], is_admin=user_is_admin(user))
    if job.type != DRAFT_JOB_TYPE or not manager.can_view(principal, job):
        raise user_error(404, "plugin.translations:errors.job_not_found")
    return job


@router.get("/draft/{job_id}")
async def draft_status(job_id: str, user: User = Depends(require_translator_or_admin), manager: JobManager = Depends(get_job_manager)) -> Job:
    """The state of a draft job, for the page's polling."""
    return await _own_draft_job(job_id, user, manager)


@router.post("/draft/{job_id}/cancel")
async def cancel_draft(job_id: str, user: User = Depends(require_translator_or_admin), manager: JobManager = Depends(get_job_manager)) -> Job:
    """Cancel a draft job."""
    job = await _own_draft_job(job_id, user, manager)
    return await manager.cancel(job.id)


# --- upstream proposals ----------------------------------------------------------------------------


def _github_token(user: User) -> str | None:
    """The user's GitHub token, None if they have not stored one."""
    try:
        return require_user_secret(user["username"], GITHUB_SECRET_SERVICE)
    except MissingSecretError:
        return None


def _views_by_repository(sources: list[CatalogSource], locale: str) -> tuple[dict[str, list[catalogs.CatalogView]], list[str]]:
    """The changed catalogs of a locale by repository, and the namespaces that have no upstream on GitHub."""
    by_repository: dict[str, list[catalogs.CatalogView]] = {}
    unavailable: list[str] = []
    for source in sources:
        view_ = _view(sources, source.namespace, locale)
        if not view_.workspace:
            continue
        if source.repository and source.path:
            by_repository.setdefault(source.repository, []).append(view_)
        else:
            unavailable.append(source.namespace)
    return by_repository, unavailable


def _github_error(error: GitHubError) -> Exception:
    return user_error(error.status_code, "plugin.translations:errors.github", error=error.message)


def _proposal_json(proposal: upstream.RepositoryProposal) -> dict[str, object]:
    return {
        "repository": proposal.repository,
        "branch": proposal.branch,
        "title": proposal.title,
        "body": proposal.body,
        "files": len(proposal.changed_files()),
        "catalogs": [
            {
                "namespace": f.namespace, "label": f.label, "path": f.path, "new_file": f.new_file,
                "added": f.added, "changed": f.changed, "drafts": f.drafts, "missing": f.missing, "dropped": f.dropped,
                "conflicts": [{"key": c.key, "base": c.base, "ours": c.ours, "theirs": c.theirs} for c in f.conflicts],
            }
            for f in proposal.files
        ],
    }


@router.get("/proposal")
def preview_proposal(
    locale: str,
    language: str = "",
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, object]:
    """What "Propose upstream" would send for a locale: one pull request per repository, with conflicts to resolve."""
    token = _github_token(user)
    by_repository, unavailable = _views_by_repository(sources, locale)
    repositories: list[dict[str, object]] = []
    try:
        for repository, views in by_repository.items():
            proposal = upstream.build_proposal(token, repository, views, locale, {})
            proposal.title, proposal.body = upstream.default_text(proposal, locale, language or locale, user["username"])
            repositories.append(_proposal_json(proposal))
    except GitHubError as error:
        raise _github_error(error)
    return {"locale": locale, "has_token": token is not None, "repositories": repositories, "unavailable": unavailable}


class ProposalRequest(BaseModel):
    """A pull request for one repository."""

    locale: str
    language: str = ""
    repository: str
    title: str = ""
    body: str = ""
    choices: dict[str, dict[str, Literal["ours", "theirs"]]] = Field(default_factory=dict, description="Resolved conflicts by namespace and key")


@router.post("/proposal")
def open_proposal(
    body: ProposalRequest,
    user: User = Depends(require_translator_or_admin),
    sources: list[CatalogSource] = Depends(get_sources),
) -> dict[str, object]:
    """Open (or update) the pull request of a locale for one repository with the user's GitHub token."""
    token = _github_token(user)
    if token is None:
        raise user_error(428, "plugin.translations:errors.github_token_required")
    by_repository, _ = _views_by_repository(sources, body.locale)
    views = by_repository.get(body.repository)
    if not views:
        raise user_error(404, "plugin.translations:errors.nothing_to_propose")
    try:
        proposal = upstream.build_proposal(token, body.repository, views, body.locale, body.choices)
        if proposal.conflicts:
            raise user_error(409, "plugin.translations:errors.unresolved_conflicts", count=proposal.conflicts)
        files = proposal.changed_files()
        if not files:
            raise user_error(404, "plugin.translations:errors.nothing_to_propose")
        title, text = upstream.default_text(proposal, body.locale, body.language or body.locale, user["username"])

        def unchanged(base_sha: str) -> None:
            if base_sha != proposal.base_sha:
                raise GitHubError(409, "The repository changed while the proposal was prepared. Try again.")

        result = open_github_pull_request(
            token, body.repository, proposal.branch, files, body.title.strip() or title, body.body.strip() or text,
            upstream.branch_name(body.locale, user["username"]), update_existing=True, check_base=unchanged,
        )
    except GitHubError as error:
        raise _github_error(error)
    upstream.record_proposal(body.repository, body.locale, user["username"], result.number, result.url, result.branch)
    logger.info(f"{user['username']} proposed {len(files)} files of {body.locale} to {body.repository} (#{result.number})")
    return {"url": result.url, "number": result.number, "branch": result.branch, "fork": result.fork, "updated": result.updated}


@router.get("/proposals")
def list_proposals(user: User = Depends(require_translator_or_admin)) -> dict[str, object]:
    """The recorded pull requests with their state on GitHub (null where it cannot be read)."""
    token = _github_token(user)
    proposals = upstream.read_proposals()[:30]

    def state(proposal: dict[str, object]) -> str | None:
        try:
            return github_pull_request_state(token, str(proposal["repository"]), int(str(proposal["number"])))
        except (GitHubError, KeyError, ValueError):
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        states = list(pool.map(state, proposals))
    return {"proposals": [{**proposal, "state": s} for proposal, s in zip(proposals, states)]}
