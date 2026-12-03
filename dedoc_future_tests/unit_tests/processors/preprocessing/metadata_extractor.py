from pathlib import Path
from unittest import TestCase

from dedoc_future_tests.utils import file_doc

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.datamodel.nodes.file import FileNode


class TestMetadataExtractor(TestCase):
    def setUp(self) -> None:
        self.data_path = Path(__file__).parent.parent.parent.parent.parent.resolve() / "tests" / "data"
        from dedoc_future.processors.preprocessing.metadata_extractor import MetadataExtractor

        self.processor = MetadataExtractor()

    def _process(self, file_path: Path) -> FileNode:
        doc, file_node = file_doc(str(file_path))
        result = self.processor.process(doc, ImmutableBaseModel())
        return result.doc.id2node[file_node.id]

    def test_pdf(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "example.pdf"
        node = self._process(file_path)

        self.assertEqual("example.pdf", node.metadata.name)
        self.assertEqual(file_path.stat().st_size, node.metadata.size)
        self.assertEqual("application/pdf", node.metadata.mime)
        self.assertEqual(".pdf", node.metadata.extension)
        self.assertIsNotNone(node.metadata.modified_time)
        self.assertIsNotNone(node.metadata.created_time)

    def test_image(self) -> None:
        file_path = self.data_path / "scanned" / "example.jpg"
        node = self._process(file_path)

        self.assertEqual("example.jpg", node.metadata.name)
        self.assertEqual(file_path.stat().st_size, node.metadata.size)
        self.assertEqual("image/jpeg", node.metadata.mime)
        self.assertEqual(".jpg", node.metadata.extension)
        self.assertIsNotNone(node.metadata.modified_time)

    def test_empty_document(self) -> None:
        from tdm import DefaultDocumentFactory

        doc = DefaultDocumentFactory.create_document()
        result = self.processor.process(doc, ImmutableBaseModel())
        self.assertIs(result.doc, doc)
