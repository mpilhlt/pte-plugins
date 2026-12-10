"""
The upload routes: the page with its embedded context, POST /documents (parameters of the core's
files.from-images job), the job status route, and the batch script's directory handling.
"""

import datetime
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_jobqueue import Job, JobNotFound

from fastapi_app.lib.jobs import get_job_manager
from fastapi_app.plugin_api import FromImagesError, get_file_repository, read_xmp, require_authenticated_user

from pte_plugin_archival_edition import routes
from pte_plugin_archival_edition.metadata import METADATA_FIELDS, entries_from_values, field_id

SCRIPTS = Path(__file__).parent.parent.parent.parent / "scripts"
USER = {"username": "alice", "roles": ["user"]}


class TestUploadRoutes(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.staging = Path(self.tmp.name)
        self.submitted: list = []
        self.manager = MagicMock()
        app = FastAPI()
        app.include_router(routes.router)
        app.dependency_overrides[require_authenticated_user] = lambda: USER
        app.dependency_overrides[get_file_repository] = lambda: MagicMock()
        app.dependency_overrides[get_job_manager] = lambda: self.manager
        self.client = TestClient(app)

        async def submit(manager, params, user):
            self.submitted.append(params)
            now = datetime.datetime.now(datetime.timezone.utc)
            return Job(id="job-1", type="files.from-images", owner=user["username"], visibility="owner", driver="server", status="queued", created_at=now, updated_at=now)

        counter = iter(range(100))

        def new_staging_dir() -> Path:
            path = self.staging / f"s{next(counter)}"
            path.mkdir()
            return path
        self.patches = [
            patch.object(routes, "check_new_doc_id", lambda repo, doc_id: doc_id.strip() if doc_id.strip() != "EXISTS" else (_ for _ in ()).throw(FromImagesError("exists", 409))),
            patch.object(routes, "validate_collection", lambda c, d: c == "letters"),
            patch.object(routes, "user_has_collection_access", lambda u, c, d: True),
            patch.object(routes, "new_staging_dir", new_staging_dir),
            patch.object(routes, "submit_from_images_job", submit),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def post(self, fields: dict, files: list, pages: list | None = None, collection: str = "letters", archive: bytes | None = None):
        metadata = {"collection": collection, "fields": fields, "options": {"transcribe": "no", "model_id": "m", "other": "x"}, "pages": pages or []}
        multipart = [("images", (name, data, "image/jpeg")) for name, data in files]
        if archive is not None:
            multipart.append(("archive", ("photos.zip", archive, "application/zip")))
        return self.client.post("/api/plugins/archival-edition/documents", data={"metadata": json.dumps(metadata)}, files=multipart)

    def test_submits_the_core_job_with_xmp_values_and_extraction(self):
        response = self.post(
            {"doc_id": "NL-1", "archival.doc_type": "letter", "archival.authors": ["Teszt, Elek"], "supplied_title": "Letter", "core.title": "ignored"},
            [("IMG_2.jpg", b"a"), ("IMG_10.jpg", b"b")],
            pages=[{"label": "1r", "rotation": 0}, {"label": "1v", "rotation": 90}],
        )
        self.assertEqual(response.status_code, 202, response.text)
        params = self.submitted[0]
        self.assertEqual((params.doc_id, params.collection, params.order, params.variant), ("NL-1", "letters", "given", "archival-edition"))
        self.assertEqual(params.labels, ["1r", "1v"])
        self.assertEqual(params.rotations, [0, 90])
        self.assertEqual([f.name for f in params.files], ["IMG_2.jpg", "IMG_10.jpg"])
        self.assertEqual(params.title, "Letter")
        self.assertEqual(params.metadata["core.title"], "Letter")
        self.assertEqual(params.metadata[field_id("image_files")], ["IMG_2.jpg = 1r", "IMG_10.jpg = 1v"])
        self.assertEqual(params.metadata[field_id("authors")], ["Teszt, Elek"])
        self.assertEqual(params.extract.extractor, "archival-edition-embedded")
        self.assertEqual(params.extract.options, {"transcribe": "no", "model_id": "m", "version_label": "Upload from images"})

    def test_zip_archive_names_and_numbered_labels(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in ("box/p10.jpg", "box/p2.jpg", "__MACOSX/box/._p2.jpg", "box/notes.txt"):
                archive.writestr(name, b"x")
        response = self.post({"doc_id": "NL-2"}, [], archive=buffer.getvalue())
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(self.submitted[0].metadata[field_id("image_files")], ["p2.jpg = 1", "p10.jpg = 2"])

    def test_refusals(self):
        self.assertEqual(self.post({"doc_id": "EXISTS"}, [("a.jpg", b"a")]).status_code, 409)
        self.assertEqual(self.post({"doc_id": "NL-3"}, [("a.jpg", b"a")], collection="nope").status_code, 400)
        self.assertEqual(self.post({"doc_id": "NL-3"}, [("a.txt", b"a")]).status_code, 400)
        self.assertEqual(self.post({"doc_id": "NL-3"}, []).status_code, 400)
        self.assertEqual(self.post({"doc_id": "NL-3"}, [("a.jpg", b"a")], pages=[{"label": "1"}, {"label": "2"}]).status_code, 400)
        self.assertEqual(self.submitted, [])

    def test_xmp_values_read_back_as_entries(self):
        self.post({"doc_id": "NL-4", "date": "[1962-03?]", "languages": "hu; en"}, [("a.jpg", b"a")])
        from fastapi_app.plugin_api import build_xmp
        packet = build_xmp(self.submitted[0].metadata, list(METADATA_FIELDS))
        entries = entries_from_values(read_xmp(packet, list(METADATA_FIELDS)))
        self.assertEqual(entries["date"], "[1962-03?]")
        self.assertEqual(entries["languages"], "hu; en")
        self.assertEqual(entries["image_files"], "a.jpg = 1")

    def test_job_status_only_for_the_owner(self):
        job = SimpleNamespace(id="j", owner="alice", status="done", progress=SimpleNamespace(phase="Extracting", done=1, total=2), error=None, result={"xml": "x1"})
        self.manager.get = AsyncMock(return_value=job)
        body = self.client.get("/api/plugins/archival-edition/documents/jobs/j").json()
        self.assertEqual((body["status"], body["phase"], body["result"]), ("done", "Extracting", {"xml": "x1"}))
        job.owner = "bob"
        self.assertEqual(self.client.get("/api/plugins/archival-edition/documents/jobs/j").status_code, 404)
        self.manager.get = AsyncMock(side_effect=JobNotFound("j"))
        self.assertEqual(self.client.get("/api/plugins/archival-edition/documents/jobs/j").status_code, 404)

    def test_page_embeds_fields_collections_and_models(self):
        provider = MagicMock(id="p", label="P")
        provider.list_models.return_value = [{"id": "v", "label": "V", "capabilities": frozenset({"chat", "vision"})}, {"id": "t", "label": "T", "capabilities": frozenset({"chat"})}]
        registry = MagicMock()
        registry.list_providers.return_value = [provider]
        with patch.object(routes, "get_collections_with_details", lambda d: [{"id": "letters", "name": "Letters"}, {"id": "secret"}]), \
                patch.object(routes, "get_user_collections", lambda u, d: ["letters"]), \
                patch.object(routes.LLMProviderRegistry, "get_instance", return_value=registry):
            page = self.client.get("/api/plugins/archival-edition/upload").text
        data = json.loads(page.split('id="context">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(data["collections"], [{"id": "letters", "name": "Letters"}])
        self.assertEqual(data["models"], [{"provider_id": "p", "model_id": "v", "label": "P: V"}])
        ids = [f["id"] for f in data["fields"]]
        self.assertIn(field_id("doc_id"), ids)
        self.assertNotIn("core.title", ids)
        self.assertNotIn(field_id("image_files"), ids)
        self.assertEqual(data["parts"][field_id("senders")], "B")


class TestBatchScript(unittest.TestCase):

    def setUp(self):
        sys.path.insert(0, str(SCRIPTS))
        import upload_documents
        self.script = upload_documents
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        sys.path.remove(str(SCRIPTS))
        self.tmp.cleanup()

    def test_collects_documents_with_defaults_and_pages(self):
        letter = self.root / "NL-0001"
        letter.mkdir()
        for name in ("IMG_10.jpg", "IMG_2.jpg"):
            (letter / name).write_bytes(b"x")
        (letter / "description.json").write_text(json.dumps({"fields": {"doc_type": "letter"}, "pages": [{"file": "IMG_10.jpg", "label": "1r"}, {"file": "IMG_2.jpg", "label": "1v", "rotation": 90}]}))
        plain = self.root / "NL-0002"
        plain.mkdir()
        for name in ("b10.png", "b2.png"):
            (plain / name).write_bytes(b"x")
        defaults = {"fields": {"repository": "Archive", "doc_type": "postcard"}, "collection": "letters"}

        directories = self.script.find_documents([self.root])
        self.assertEqual([d.name for d in directories], ["NL-0001", "NL-0002"])
        first = self.script.collect_document(directories[0], defaults, "", {"transcribe": "no"})
        self.assertEqual(first.fields, {"repository": "Archive", "doc_type": "letter", "doc_id": "NL-0001"})
        self.assertEqual([p.name for p in first.images], ["IMG_10.jpg", "IMG_2.jpg"])
        self.assertEqual((first.labels, first.rotations, first.collection), (["1r", "1v"], [0, 90], "letters"))
        second = self.script.collect_document(directories[1], defaults, "", {})
        self.assertEqual([p.name for p in second.images], ["b2.png", "b10.png"])
        self.assertEqual(second.labels, ["1", "2"])

    def test_dry_run(self):
        (self.root / "doc").mkdir()
        (self.root / "doc" / "a.jpg").write_bytes(b"x")
        self.assertEqual(self.script.main([str(self.root), "--dry-run", "--collection", "c"]), 0)


if __name__ == "__main__":
    unittest.main()
