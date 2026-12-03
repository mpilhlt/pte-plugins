"""
Unit tests for the unwritable-lines route: the lines of a segmentation document whose change the
text corrections cannot write into its PDF.

@testCovers plugins/grobid/src/pte_plugin_grobid/routes.py
"""

import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from fastapi_app.lib.core.dependencies import get_auth_manager, get_db, get_file_storage, get_session_manager
from fastapi_app.lib.models.models import FileMetadata
from pte_plugin_grobid.routes import router
from pte_plugin_grobid.tests.test_text_corrections import DOC, has_document_corrections_api


@unittest.skipUnless(has_document_corrections_api(), "needs the editor's plugin API 1.12")
class UnwritableLinesRouteTestCase(unittest.TestCase):
    def setUp(self):
        from fastapi_app.plugin_api import CorrectionPlan, UnwritableChange

        self.app = FastAPI()
        self.app.include_router(router)
        session_manager = mock.Mock()
        session_manager.is_session_valid.return_value = True
        auth_manager = mock.Mock()
        auth_manager.get_user_by_session_id.return_value = {"username": "annotator", "roles": ["annotator"]}
        self.storage = mock.Mock()
        self.storage.read_file.return_value = DOC.encode("utf-8")
        self.storage.get_file_path.return_value = Path("/tmp/doc1.pdf")
        self.app.dependency_overrides[get_session_manager] = lambda: session_manager
        self.app.dependency_overrides[get_auth_manager] = lambda: auth_manager
        self.app.dependency_overrides[get_db] = lambda: mock.Mock()
        self.app.dependency_overrides[get_file_storage] = lambda: self.storage
        self.client = TestClient(self.app)

        self.file_repo = mock.Mock()
        self.file_repo.get_file_by_stable_id.return_value = FileMetadata(
            id="hash", stable_id="tei-1", filename="doc1.tei.xml", doc_id="doc1", file_type="tei", file_size=1
        )
        self.file_repo.get_pdf_for_file.return_value = FileMetadata(
            id="pdfhash", stable_id="pdf-1", filename="doc1.pdf", doc_id="doc1", file_type="pdf", file_size=1
        )
        self.plan = CorrectionPlan(unwritable=[UnwritableChange(0, 4, "Delta", "Delta", "no OCR text layer")])
        self.derive = mock.Mock(return_value=self.plan)
        for target, value in (
            ("fastapi_app.config.get_settings", mock.Mock(session_timeout=3600)),
            ("fastapi_app.lib.repository.file_repository.FileRepository", self.file_repo),
            ("fastapi_app.lib.permissions.access_control.check_file_access", True),
        ):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("fastapi_app.plugin_api.derive_document_corrections", self.derive)
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self):
        return self.client.get("/api/plugins/grobid/unwritable-lines", params={"stable_id": "tei-1"}, headers={"X-Session-ID": "abc"})

    def test_requires_authentication(self):
        self.assertEqual(self.client.get("/api/plugins/grobid/unwritable-lines", params={"stable_id": "tei-1"}).status_code, 401)

    def test_lines_with_unwritable_changes(self):
        body = self.get().json()
        self.assertEqual(body, {"status": "ok", "lines": [{"index": 4, "token": "Delta", "reason": "no OCR text layer"}]})
        self.assertEqual(self.derive.call_args.args[1:], ("doc1", "grobid.training.segmentation", Path("/tmp/doc1.pdf")))

    def test_other_variant(self):
        self.storage.read_file.return_value = DOC.replace("grobid.training.segmentation", "grobid.training.header").encode("utf-8")
        self.assertEqual(self.get().json()["status"], "unsupported")

    def test_without_pdf(self):
        self.file_repo.get_pdf_for_file.return_value = None
        self.assertEqual(self.get().json()["status"], "unsupported")

    def test_unreadable_pdf(self):
        self.derive.side_effect = ValueError("broken")
        with self.assertLogs("pte_plugin_grobid.routes", level="WARNING"):
            self.assertEqual(self.get().json()["status"], "unsupported")

    def test_unknown_file(self):
        self.file_repo.get_file_by_stable_id.return_value = None
        self.assertEqual(self.get().status_code, 404)
