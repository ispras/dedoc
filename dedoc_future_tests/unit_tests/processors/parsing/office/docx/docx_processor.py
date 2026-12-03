from pathlib import Path
from unittest import TestCase

from dedoc_future_tests.utils import file_doc
from tdm.datamodel.nodes import TextNode

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.processors.parsing.office.docx.docx_processor import DocxProcessor


class TestDocxProcessor(TestCase):
    def setUp(self) -> None:
        self.data_path = Path(__file__).parent.parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data"
        self.processor = DocxProcessor.from_config(ImmutableBaseModel())

    def test_docx(self) -> None:
        file_path = self.data_path / "docx" / "english_doc.docx"
        doc, file_node = file_doc(str(file_path), extension=".docx")
        self.assertTrue(self.processor.can_process(doc, ImmutableBaseModel()))

        result = self.processor.process(doc, ImmutableBaseModel())
        texts = list(result.doc.child_nodes(file_node))
        self.assertEqual(3, len(texts))
        for text in texts:
            self.assertIsInstance(text, TextNode)
        self.assertEqual(
            [
                "THE GREAT ENGLISH DOCUMENT",
                "1) Fisrst item with some english text",
                "2) Second item with some even more inglish text. Let me speek from my heart",
            ],
            [text.content for text in texts],
        )

    def test_not_docx(self) -> None:
        file_path = self.data_path / "txt" / "football.txt"
        doc, file_node = file_doc(str(file_path), extension=".txt")
        self.assertFalse(self.processor.can_process(doc, ImmutableBaseModel()))

        result = self.processor.process(doc, ImmutableBaseModel())
        self.assertIs(result.doc, doc)
