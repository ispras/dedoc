import unittest
from pathlib import Path
from unittest import TestCase

import cv2
from dedoc_future_tests.utils import file_doc, file_node, page_with_image

from dedoc_future.configs.ocr import OcrConfig
from dedoc_future.datamodel.metadata.page import PageMetadata
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.processors.parsing.ocr.tesseract_ocr import TesseractOcr


@unittest.skipUnless(TesseractOcr.is_available(strict=False), "tesseract is not installed")
class TestTesseractOcr(TestCase):
    def setUp(self) -> None:
        self.data_path = (
            Path(__file__).parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data" / "skew_corrector"
        )
        self._refs = []
        self.processor = TesseractOcr.from_config(OcrConfig(language=["rus"]))

    def tearDown(self) -> None:
        for ref in self._refs:
            ref.release()
        self._refs.clear()

    def _page_doc(self) -> tuple:
        file_path = self.data_path / "rotated_1.jpg"
        doc, page, image_node = page_with_image(file_node(str(file_path)), cv2.imread(str(file_path)))
        self._refs.append(image_node.blob_ref())
        return doc, page, image_node

    def test_can_process(self) -> None:
        doc, page, _ = self._page_doc()
        self.assertTrue(self.processor.can_process(doc, OcrConfig(language=["rus"])))

        empty, _ = file_doc(str(self.data_path / "rotated_1.jpg"))
        bare = PageNode(metadata=PageMetadata(number=0))
        empty = empty.with_nodes([bare])
        self.assertFalse(self.processor.can_process(empty, OcrConfig(language=["rus"])))

    def test_process_marks_text_layer(self) -> None:
        """The page markup update (text_layer) must survive adding the text nodes (tdm re-inserts referenced objects)."""
        doc, page, image_node = self._page_doc()
        result = self.processor.process(doc, OcrConfig(language=["rus"]))

        updated = result.doc.id2node[page.id]
        self.assertTrue(PageNodeWrapper.wrap(updated).text_layer)

        # the page image blob is the last thing it is needed for: the processor consumes it
        self.assertEqual([image_node.content], result.consumed_blobs)

        texts = [node for node in result.doc.child_nodes(updated) if isinstance(node, PdfTextNode)]
        self.assertGreater(len(texts), 0)
        for text in texts:
            self.assertTrue(text.content.strip())

    def test_process_preserves_existing_markup(self) -> None:
        doc, page, _ = self._page_doc()
        doc = doc.with_nodes([PageNodeWrapper.wrap(page).set_angle(90.0)])

        result = self.processor.process(doc, OcrConfig(language=["rus"]))
        updated = PageNodeWrapper.wrap(result.doc.id2node[page.id])
        self.assertEqual(90.0, updated.angle)
        self.assertTrue(updated.text_layer)
