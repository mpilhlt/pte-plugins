"""
End-to-end tests of the extractor with a fake multimodal model, and of loading
the plugin from FASTAPI_PLUGIN_PATHS.
"""

import asyncio
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

from fastapi_app.lib.llm import resolve as resolve_module

from lxml import etree

from fastapi_app.lib.llm import LLMImage, LLMModel, LLMProvider

from pte_plugin_archival_edition.config import LEGACY_SCHEMA_URLS, SCHEMA_URL
from pte_plugin_archival_edition import extractor as extractor_module
from pte_plugin_archival_edition.extractor import ArchivalEditionExtractor
from pte_plugin_archival_edition.tests.pdfs import make_example_pdf, make_letter_pdf
from pte_plugin_archival_edition.tests.test_tei_mapping import LETTER
from pte_plugin_archival_edition.transcriber import parse_fragment, plain_text

PLUGIN_DIR = Path(__file__).parent.parent
SCHEMA = PLUGIN_DIR / "static" / "schema" / "tei-archival.rng"
NS = {"tei": "http://www.tei-c.org/ns/1.0"}

PAGE_1 = """<opener><dateline>Budapest, 1962. márc. 12.</dateline><lb/><salute>Kedves Jane!</salute></opener>
<p><lb/>Köszönöm a <unclear cert="low">különlenyomatot</unclear>,<lb/>nagy örömmel olvastam. Remélem</p>"""
PAGE_2_BROKEN = "<p part=\"F\"><lb/>Bécsben találkozunk<lb/>a konferencián.</p><closer><salute>Szívélyes üdvözlettel</salute><signed>Teszt Elek</closer>"
PAGE_2_REPAIRED = "<p part=\"F\"><lb/>Bécsben találkozunk<lb/>a konferencián.</p><closer><salute>Szívélyes üdvözlettel</salute><signed>Teszt Elek</signed></closer>"


class FakeProvider(LLMProvider):
    """Returns canned transcriptions; page 2 is malformed and gets repaired."""

    def __init__(self) -> None:
        self.id = "fake"
        self.label = "Fake"
        self.image_calls: list[tuple[str, int]] = []
        self.text_calls = 0

    def list_models(self) -> list[LLMModel]:
        return [{"id": "m", "label": "M", "capabilities": frozenset({"chat"}), "status": None, "free": True}]

    async def chat_completion(self, model_id: str, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
        self.text_calls += 1
        return PAGE_2_REPAIRED

    def supports_image_input(self, model_id: str) -> bool:
        return True

    async def chat_completion_with_images(self, model_id: str, system_prompt: str, user_prompt: str, images: list[LLMImage], temperature: float = 0.2) -> str:
        self.image_calls.append((user_prompt, len(images)))
        assert images[0]["media_type"] == "image/jpeg" and images[0]["data"][:2] == b"\xff\xd8"
        return PAGE_1 if len(self.image_calls) == 1 else PAGE_2_BROKEN


class TestTranscriberHelpers(unittest.TestCase):

    def test_parse_fragment_strips_fences_and_namespaces(self):
        elements = parse_fragment('```xml\n<p xmlns="http://www.tei-c.org/ns/1.0">a<lb/>b</p>\n```')
        self.assertEqual([e.tag for e in elements], ["p"])
        self.assertEqual(plain_text(elements), "a\nb")

    def test_parse_fragment_rejects_loose_text(self):
        with self.assertRaises(etree.XMLSyntaxError):
            parse_fragment("Here is the transcription: <p>a</p>")


@patch.object(extractor_module, "get_authority", lambda: "Test project")
@patch.object(extractor_module, "log_extraction_response", lambda *args, **kwargs: None)
class TestExtractor(unittest.TestCase):

    def setUp(self):
        self.provider = FakeProvider()
        self.requests: list[tuple[str, object]] = []
        self.default_model: tuple[str, str] | None = ("fake", "claude-opus-5-5")

        test = self

        class FakeRegistry:
            def get_provider_for_user(self, provider_id, username):
                test.requests.append((provider_id, username))
                if provider_id != "fake":
                    raise KeyError(provider_id)
                return test.provider

        self.patches = [
            patch.object(extractor_module, "get_config", return_value=unittest.mock.MagicMock(get=lambda *a, **k: ["Extraction"])),
            patch.object(resolve_module.LLMProviderRegistry, "get_instance", return_value=FakeRegistry()),
            patch.object(resolve_module, "get_default_model", lambda: self.default_model),
            patch.object(resolve_module, "get_auth_manager", return_value=unittest.mock.MagicMock(get_user_by_username=lambda u: {"username": u})),
            patch.object(resolve_module, "check_model_access", lambda provider, model_id, user: None),
        ]
        for p in self.patches:
            p.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.letter_pdf = Path(self.tmp.name) / "letter.pdf"
        make_letter_pdf(self.letter_pdf, LETTER)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def extract(self, pdf: Path | None = None, **options: str) -> etree._Element:
        xml = asyncio.run(ArchivalEditionExtractor().extract(
            pdf_path=str(pdf or self.letter_pdf),
            options={"username": "alice", "stable_id": "abc123", **options},
        ))
        self.assertTrue(xml.startswith(f"<?xml-model href=\"{SCHEMA_URL}\""))
        return etree.fromstring(xml.encode("utf-8"))

    def assert_valid(self, tei: etree._Element) -> None:
        schema = etree.RelaxNG(etree.parse(str(SCHEMA)))
        self.assertTrue(schema.validate(tei), schema.error_log)

    def test_full_extraction(self):
        tei = self.extract()
        self.assert_valid(tei)
        self.assertEqual(len(self.provider.image_calls), 2)
        self.assertEqual(self.provider.text_calls, 1)
        # the second page gets the end of the first one as context
        self.assertIn("nagy örömmel olvastam", self.provider.image_calls[1][0])
        self.assertIn("Teszt, Elek", self.provider.image_calls[0][0])
        self.assertEqual(tei.xpath("//tei:text/@xml:lang", namespaces=NS), ["hu"])
        self.assertEqual(tei.xpath("//tei:body/tei:div/@type", namespaces=NS), ["letter"])
        self.assertEqual(tei.xpath("//tei:pb/@facs", namespaces=NS), ["#surface-1", "#surface-2"])
        self.assertEqual(tei.xpath("//tei:pb/@n", namespaces=NS), ["1r", "1v"])
        self.assertEqual(tei.xpath("//tei:closer/tei:signed/text()", namespaces=NS), ["Teszt Elek"])
        self.assertEqual(tei.xpath("//tei:application[@type='extractor']/@ident", namespaces=NS), ["archival-edition-embedded"])
        self.assertEqual(tei.xpath("//tei:label[@type='variant-id']/text()", namespaces=NS), ["archival-edition"])
        self.assertEqual(tei.xpath("//tei:respStmt[tei:resp='automatic transcription']/tei:orgName/text()", namespaces=NS), ["Fake / claude-opus-5-5"])
        self.assertTrue(tei.xpath("//tei:interpretation//tei:ref[contains(@target, 'guidelines.md')]", namespaces=NS))

    def test_uses_the_chosen_provider_and_model(self):
        tei = self.extract(provider_id="fake", model_id="vision-model")
        self.assertEqual(self.requests, [("fake", "alice")])
        self.assertEqual(tei.xpath("//tei:respStmt[tei:resp='automatic transcription']/tei:orgName/text()", namespaces=NS), ["Fake / vision-model"])

    def test_without_a_model_the_transcription_fails(self):
        self.default_model = None
        with self.assertRaises(ValueError):
            self.extract()
        self.assertEqual(self.provider.image_calls, [])

    def test_model_without_image_input_is_refused(self):
        with patch.object(FakeProvider, "supports_image_input", lambda self, model_id: False):
            with self.assertRaisesRegex(ValueError, "cannot read images"):
                self.extract()

    def test_header_only_needs_no_model(self):
        self.default_model = None
        self.extract(transcribe="no")
        self.assertEqual(self.requests, [])

    def test_header_only(self):
        tei = self.extract(transcribe="no")
        self.assert_valid(tei)
        self.assertEqual(self.provider.image_calls, [])
        self.assertEqual(len(tei.xpath("//tei:pb", namespaces=NS)), 2)

    def test_handwritten_example(self):
        pdf = Path(self.tmp.name) / "schlote.pdf"
        make_example_pdf(pdf)
        tei = self.extract(pdf, transcribe="no")
        self.assert_valid(tei)
        self.assertEqual(tei.xpath("//tei:pb/@n", namespaces=NS), ["1r", "1v-2r", "2v"])
        self.assertEqual(tei.xpath("//tei:text/@xml:lang", namespaces=NS), ["de"])


class TestManifest(unittest.TestCase):
    """pte-plugin.json declares the plugin version and the compatible editor versions."""

    def test_manifest_is_valid_and_the_plugin_version_comes_from_it(self):
        from fastapi_app.lib.plugins.plugin_manifest import read_manifest
        from fastapi_app.lib.utils.semver import satisfies
        manifest = read_manifest(PLUGIN_DIR)
        assert manifest is not None and manifest.version and manifest.pte
        self.assertEqual(extractor_module.PLUGIN_VERSION, manifest.version)
        self.assertTrue(satisfies("0.76.0", manifest.pte))


class TestPluginLoading(unittest.TestCase):
    """The installed package is discovered through its ``pte.plugins`` entry point."""

    def test_discovered_as_installed_plugin(self):
        from fastapi_app.config import get_settings
        from fastapi_app.lib.plugins.plugin_paths import get_installed_plugin_dirs
        from fastapi_app.lib.plugins.plugin_registry import PluginRegistry

        installed = [d.resolve() for d in get_installed_plugin_dirs()]
        if PLUGIN_DIR.resolve() not in installed:
            self.skipTest("package not installed into the editor's environment")
        registry = PluginRegistry()
        registry.discover_plugins([PLUGIN_DIR], builtin_dir=get_settings().plugins_code_dir)
        record = registry.get_record("archival-edition")
        assert record is not None
        self.assertEqual(record.load_status, "ok", record.error)
        self.assertTrue(record.external)
        self.assertEqual(type(record.plugin).__module__, "pte_plugin_archival_edition.plugin")


class TestBundledSchema(unittest.TestCase):
    """Validation uses the schema shipped with the plugin instead of downloading SCHEMA_URL."""

    def test_validates_without_network(self):
        import tempfile
        from fastapi_app.lib.core import schema_validator
        if not hasattr(schema_validator, "register_bundled_schema"):
            self.skipTest("editor version without register_bundled_schema")
        from pte_plugin_archival_edition.plugin import ArchivalEditionPlugin

        plugin = ArchivalEditionPlugin()
        asyncio.run(plugin.initialize(unittest.mock.MagicMock()))
        self.addCleanup(lambda: asyncio.run(plugin.cleanup()))
        xml = (PLUGIN_DIR.parent.parent / "examples" / "sample-letter.tei.xml").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as cache_root, \
                patch.object(schema_validator.requests, "get", side_effect=AssertionError("no download expected")):
            self.assertEqual(schema_validator.validate(xml, cache_root=Path(cache_root)), [])
            # documents created before the move to the pte-plugins repository
            for legacy_url in LEGACY_SCHEMA_URLS:
                legacy_xml = xml.replace(SCHEMA_URL, legacy_url)
                self.assertIn(legacy_url, legacy_xml)
                self.assertEqual(schema_validator.validate(legacy_xml, cache_root=Path(cache_root)), [])


if __name__ == "__main__":
    unittest.main()
