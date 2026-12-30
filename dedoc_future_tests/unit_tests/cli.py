import contextlib
import io
import json
from unittest import TestCase

from dedoc_future.cli import main


class TestCli(TestCase):
    def _run(self, *args: str) -> str:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            exit_code = main(list(args))
        self.assertEqual(0, exit_code)
        return stdout.getvalue()

    def test_deploy_schema_json(self) -> None:
        schema = json.loads(self._run("deploy-schema"))

        for module in ("document_parser", "metadata_extractor", "choose_ocr", "tesseract_ocr", "docx_module"):
            self.assertIn(module, schema["properties"])

    def test_deploy_schema_template(self) -> None:
        template = json.loads(self._run("deploy-schema", "--format", "template"))

        self.assertEqual("document_parser", template["root_module"])
        self.assertIn("pages_creator", template)

    def test_runtime_schema_json(self) -> None:
        schema = json.loads(self._run("runtime-schema"))

        self.assertIn("choose_ocr", schema["properties"])
        self.assertIn("tesseract_ocr", schema["properties"])
        self.assertIn("global", schema["properties"])  # the global parameters section, with its description
        self.assertTrue(schema["properties"]["global"]["description"])

    def test_runtime_schema_template(self) -> None:
        template = json.loads(self._run("runtime-schema", "--format", "template"))

        self.assertIn("choose_ocr", template)
        self.assertIn("tesseract_ocr", template)
        self.assertIn("global", template)

    def test_unknown_root(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            exit_code = main(["deploy-schema", "--root", "no_such_module"])
        self.assertEqual(1, exit_code)
        self.assertIn("no_such_module", stderr.getvalue())
