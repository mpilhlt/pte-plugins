#!/usr/bin/env python3
"""
Upload archival documents from directories of photographs to a PDF-TEI-Editor.

Each document is a directory with its photographs and a `description.json`, the file that
"Save draft as file" of the upload page writes:

    {
      "fields": {"doc_id": "NL-Meyer-0042", "doc_type": "letter", "date": "[1962-03?]", ...},
      "pages": [{"file": "IMG_0231.jpg", "label": "1r"}, {"file": "IMG_0232.jpg", "label": "1v", "rotation": 90}],
      "collection": "meyer",
      "options": {"transcribe": "yes", "provider_id": "anthropic", "model_id": "claude-opus-5-5"}
    }

`fields` holds the entries of the Document Description Form by field id (see fields.py), as typed.
Without `pages`, all images of the directory are uploaded in the natural order of their names,
numbered 1, 2, ... A directory with a single ZIP file instead of images uploads the ZIP. Without
`doc_id`, the directory name is the document ID. `--defaults` names a JSON file whose `fields`,
`collection` and `options` apply to every document unless its description sets them, e.g. the
holding institution and shelfmark prefix of a box of letters.

Each document is sent to POST /api/plugins/archival-edition/documents, which creates the PDF and
the TEI in a background job. Documents whose ID exists already are reported and skipped. The
script authenticates with a personal access token (--token or API_TOKEN in the environment or
in a .env file of the current directory) and uses only the Python standard library.

Usage:
    python upload_documents.py --url https://editor.example.org --collection meyer batch/*/
    python upload_documents.py --defaults box-12.json --no-wait batch/
"""

import argparse
import json
import mimetypes
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".heif"}
DESCRIPTION_FILE = "description.json"
UPLOAD_PATH = "/api/plugins/archival-edition/documents"
FINISHED = {"done", "error", "cancelled", "expired"}


@dataclass
class Document:
    """One document to upload."""

    directory: Path
    fields: dict[str, str]
    collection: str
    options: dict[str, str]
    images: list[Path] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    rotations: list[int] = field(default_factory=list)
    archive: Path | None = None

    @property
    def doc_id(self) -> str:
        return self.fields.get("doc_id", "")


def natural_key(name: str) -> list[int | str]:
    """Sort key that orders IMG_2 before IMG_10."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def read_env_token() -> str:
    """API_TOKEN from the environment or a .env file in the current directory."""
    token = os.environ.get("API_TOKEN", "")
    env_file = Path(".env")
    if not token and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "API_TOKEN":
                token = value.strip().strip("'\"")
    return token


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def collect_document(directory: Path, defaults: dict[str, Any], collection: str, options: dict[str, str]) -> Document:
    """Read a document directory and its description."""
    description_path = directory / DESCRIPTION_FILE
    description = load_json(description_path) if description_path.is_file() else {}
    fields = {**defaults.get("fields", {}), **description.get("fields", {})}
    fields = {k: str(v).strip() for k, v in fields.items() if str(v).strip()}
    fields.setdefault("doc_id", directory.name)
    document = Document(
        directory=directory,
        fields=fields,
        collection=str(description.get("collection") or defaults.get("collection") or collection),
        options={**defaults.get("options", {}), **options, **description.get("options", {})},
    )

    images = sorted((p for p in directory.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES), key=lambda p: natural_key(p.name))
    archives = [p for p in directory.iterdir() if p.suffix.lower() == ".zip"]
    pages = description.get("pages") or []
    if pages:
        by_name = {p.name: p for p in images}
        for page in pages:
            name = str(page.get("file", ""))
            if name not in by_name:
                raise ValueError(f"{directory}: image {name!r} of description.json not found")
            document.images.append(by_name[name])
            document.labels.append(str(page.get("label") or len(document.labels) + 1))
            document.rotations.append(int(page.get("rotation") or 0))
    elif images:
        document.images = images
        document.labels = [str(i + 1) for i in range(len(images))]
        document.rotations = [0] * len(images)
    elif len(archives) == 1:
        document.archive = archives[0]
    else:
        raise ValueError(f"{directory}: no images and not exactly one ZIP file")
    return document


def multipart(parts: list[tuple[str, str | None, bytes, str]]) -> tuple[bytes, str]:
    """Encode (name, filename, data, content type) parts as multipart/form-data."""
    boundary = uuid.uuid4().hex
    body = bytearray()
    for name, filename, data, content_type in parts:
        body += f"--{boundary}\r\n".encode()
        disposition = f'form-data; name="{name}"'
        if filename is not None:
            disposition += f'; filename="{filename}"'
        body += f"Content-Disposition: {disposition}\r\nContent-Type: {content_type}\r\n\r\n".encode()
        body += data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


class Client:
    """Minimal client of the editor's HTTP API with a session from a personal access token."""

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        response = self.request("POST", "/api/v1/auth/token-login", headers={"Authorization": f"Bearer {token}"})
        self.session_id = response.get("sessionId") or response.get("session_id")
        if not self.session_id:
            raise RuntimeError("Login failed: no session in the response")

    def request(self, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
        """Send a request and return the JSON response; HTTPError is raised for error statuses."""
        all_headers = {"Accept": "application/json", **(headers or {})}
        if getattr(self, "session_id", None):
            all_headers["X-Session-ID"] = str(self.session_id)
        request = urllib.request.Request(self.base_url + path, data=body, method=method, headers=all_headers)
        with urllib.request.urlopen(request, timeout=600) as response:
            data = response.read()
        return json.loads(data) if data else {}

    def upload(self, document: Document) -> dict[str, Any]:
        """Submit the document; returns the job."""
        metadata = {
            "collection": document.collection,
            "fields": document.fields,
            "options": document.options,
            "pages": [{"label": label, "rotation": rotation} for label, rotation in zip(document.labels, document.rotations)],
        }
        parts: list[tuple[str, str | None, bytes, str]] = [("metadata", None, json.dumps(metadata).encode("utf-8"), "application/json")]
        if document.archive is not None:
            parts.append(("archive", document.archive.name, document.archive.read_bytes(), "application/zip"))
        for image in document.images:
            content_type = mimetypes.guess_type(image.name)[0] or "application/octet-stream"
            parts.append(("images", image.name, image.read_bytes(), content_type))
        body, content_type = multipart(parts)
        return self.request("POST", UPLOAD_PATH, body, {"Content-Type": content_type})

    def wait(self, job_id: str, interval: float = 3.0) -> dict[str, Any]:
        """Poll a job until it is finished."""
        last_phase = ""
        while True:
            job = self.request("GET", f"/api/v1/jobs/{job_id}")
            progress = job.get("progress") or {}
            phase = str(progress.get("phase") or "")
            if phase and phase != last_phase:
                print(f"    {phase}")
                last_phase = phase
            if job.get("status") in FINISHED:
                return job
            time.sleep(interval)


def error_detail(error: urllib.error.HTTPError) -> str:
    """The detail of an error response."""
    try:
        detail = json.loads(error.read() or b"{}").get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict):
        detail = detail.get("message") or json.dumps(detail)
    return str(detail or error.reason)


def find_documents(paths: list[Path]) -> list[Path]:
    """Document directories: the given directories, or their subdirectories if they hold no images."""
    result: list[Path] = []
    for path in paths:
        if not path.is_dir():
            raise ValueError(f"{path} is not a directory")
        has_content = any(p.suffix.lower() in IMAGE_SUFFIXES | {".zip"} for p in path.iterdir())
        if has_content:
            result.append(path)
        else:
            result.extend(sorted((p for p in path.iterdir() if p.is_dir()), key=lambda p: natural_key(p.name)))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload archival documents from directories of photographs.")
    parser.add_argument("paths", nargs="+", type=Path, help="Document directories, or directories that contain them")
    parser.add_argument("--url", default=os.environ.get("API_BASE_URL", "http://localhost:8000"), help="Base URL of the editor (default: API_BASE_URL or http://localhost:8000)")
    parser.add_argument("--token", default="", help="Personal access token (default: API_TOKEN)")
    parser.add_argument("--collection", default="", help="Collection of the new documents, unless the description names one")
    parser.add_argument("--defaults", type=Path, help="JSON file with fields, collection and options shared by all documents")
    parser.add_argument("--transcribe", choices=["yes", "no"], help="Transcribe the pages with the model (default: the editor's default)")
    parser.add_argument("--provider", default="", help="LLM provider id for the transcription")
    parser.add_argument("--model", default="", help="Model id for the transcription")
    parser.add_argument("--no-wait", action="store_true", help="Submit the jobs without waiting for them to finish")
    parser.add_argument("--dry-run", action="store_true", help="Only check the directories and show what would be uploaded")
    args = parser.parse_args(argv)

    defaults = load_json(args.defaults) if args.defaults else {}
    options = {k: v for k, v in (("transcribe", args.transcribe), ("provider_id", args.provider), ("model_id", args.model)) if v}
    documents: list[Document] = []
    problems = 0
    for directory in find_documents(args.paths):
        try:
            documents.append(collect_document(directory, defaults, args.collection, options))
        except ValueError as e:
            print(f"SKIPPED {e}", file=sys.stderr)
            problems += 1

    for document in documents:
        source = document.archive.name if document.archive else f"{len(document.images)} image(s)"
        print(f"{document.doc_id}: {source} -> collection {document.collection or '(default)'}")
    if args.dry_run:
        return 1 if problems else 0

    token = args.token or read_env_token()
    if not token:
        print("Provide a personal access token via --token or API_TOKEN", file=sys.stderr)
        return 2
    client = Client(args.url, token)
    jobs: list[tuple[Document, str]] = []
    for document in documents:
        if not document.collection:
            print(f"FAILED {document.doc_id}: no collection; use --collection or set it in the description", file=sys.stderr)
            problems += 1
            continue
        try:
            job = client.upload(document)
        except urllib.error.HTTPError as e:
            label = "EXISTS" if e.code == 409 else "FAILED"
            print(f"{label} {document.doc_id}: {error_detail(e)}", file=sys.stderr)
            problems += 1
            continue
        print(f"SUBMITTED {document.doc_id}: job {job.get('id')}")
        jobs.append((document, str(job.get("id"))))

    if not args.no_wait:
        for document, job_id in jobs:
            print(f"{document.doc_id}: waiting for job {job_id}")
            job = client.wait(job_id)
            if job.get("status") == "done":
                result = job.get("result") or {}
                if result.get("extraction_error"):
                    print(f"PDF ONLY {document.doc_id}: PDF {result.get('stable_id')}, extraction failed: {result['extraction_error']}", file=sys.stderr)
                    problems += 1
                else:
                    print(f"DONE {document.doc_id}: PDF {result.get('stable_id')}, TEI {result.get('xml')}")
            else:
                message = (job.get("error") or {}).get("message", job.get("status"))
                print(f"FAILED {document.doc_id}: {message}", file=sys.stderr)
                problems += 1
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
