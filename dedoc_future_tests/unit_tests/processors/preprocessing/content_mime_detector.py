import shutil
import tempfile
from pathlib import Path
from unittest import TestCase

from dedoc_future_tests.utils import file_doc

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.datamodel.nodes.file import FileNode


class TestContentMimeDetector(TestCase):
    def setUp(self) -> None:
        self.data_path = Path(__file__).parent.parent.parent.parent.parent.resolve() / "tests" / "data"
        from dedoc_future.processors.preprocessing.content_mime_detector import ContentMimeDetector

        self.processor = ContentMimeDetector()

    def _process(self, file_path: Path) -> FileNode:
        doc, file_node = file_doc(str(file_path))
        result = self.processor.process(doc, ImmutableBaseModel())
        return result.doc.id2node[file_node.id]

    def test_pdf(self) -> None:
        node = self._process(self.data_path / "pdf_with_text_layer" / "example.pdf")
        self.assertEqual("application/pdf", node.metadata.mime)
        self.assertEqual(".pdf", node.metadata.extension)
        self.assertTrue(node.metadata.need_parse)

    def test_docx(self) -> None:
        node = self._process(self.data_path / "docx" / "english_doc.docx")
        self.assertEqual("application/vnd.openxmlformats-officedocument.wordprocessingml.document", node.metadata.mime)
        self.assertEqual(".docx", node.metadata.extension)
        self.assertTrue(node.metadata.need_parse)

    def test_image(self) -> None:
        node = self._process(self.data_path / "scanned" / "example.jpg")
        self.assertEqual("image/jpeg", node.metadata.mime)
        self.assertEqual(".jpg", node.metadata.extension)
        self.assertTrue(node.metadata.need_parse)

    def test_incorrect_extension(self) -> None:
        # content-based detection must override the wrong extension
        cases = [
            ("pdf_with_text_layer/example.pdf", "application/pdf", ".pdf"),
            ("docx/english_doc.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
            ("scanned/example.jpg", "image/jpeg", ".jpg"),
            ("scanned/example.png", "image/png", ".png"),
            ("scanned/example.tiff", "image/tiff", ".tiff"),
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            for file_name, mime, extension in cases:
                with self.subTest(file_name=file_name):
                    file_path = self.data_path / file_name
                    wrong = ".png" if file_name.endswith("png") else ".docx"
                    tmp_file_path = Path(tmp_dir) / f"file{wrong}"
                    shutil.copyfile(file_path, tmp_file_path)
                    node = self._process(tmp_file_path)
                    self.assertEqual(mime, node.metadata.mime)
                    self.assertEqual(extension, node.metadata.extension)

    def test_without_extension(self) -> None:
        cases = [
            ("pdf_with_text_layer/example.pdf", ".pdf"),
            ("docx/english_doc.docx", ".docx"),
            ("scanned/example.jpg", ".jpg"),
            ("scanned/example.tiff", ".tiff"),
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            for file_name, extension in cases:
                with self.subTest(file_name=file_name):
                    file_path = self.data_path / file_name
                    tmp_file_path = Path(tmp_dir) / "file"
                    shutil.copyfile(file_path, tmp_file_path)
                    node = self._process(tmp_file_path)
                    self.assertEqual(extension, node.metadata.extension)
                    self.assertTrue(node.metadata.need_parse)

    def test_unknown(self) -> None:
        node = self._process(self.data_path / "file.bin")
        self.assertEqual("application/octet-stream", node.metadata.mime)
        self.assertEqual(".bin", node.metadata.extension)
        self.assertFalse(node.metadata.need_parse)
