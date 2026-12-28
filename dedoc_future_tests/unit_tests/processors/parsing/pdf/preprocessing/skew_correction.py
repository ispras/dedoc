from pathlib import Path
from unittest import TestCase

import cv2
import numpy as np
import pytesseract
from dedoc_future_tests.utils import file_node, page_with_image
from tdm import TalismanDocument

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.datamodel.node_links.page_image import PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.helpers.page_image import page_image_node


class TestSkewCorrection(TestCase):
    def setUp(self) -> None:
        self.data_path = (
            Path(__file__).parent.parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data" / "skew_corrector"
        )
        self._refs = []
        from dedoc_future.processors.parsing.pdf.preprocessing.skew_correction import SkewCorrection

        self.processor = SkewCorrection()

    def tearDown(self) -> None:
        for ref in self._refs:
            ref.release()
        self._refs.clear()

    def _process(self, file_path: Path, page_number: int) -> tuple[TalismanDocument, PageNode]:
        doc, page, original_image_node = page_with_image(file_node(str(file_path)), cv2.imread(str(file_path)), number=page_number)

        result = self.processor.process(doc, ImmutableBaseModel())
        # the result carries both the surviving original image and the new corrected one
        self._refs.extend(node.blob_ref() for node in result.get_nodes(ImageBlobRefNode))
        return result, page

    def test_skew_correction(self) -> None:
        page2angle = {1: 3.0, 2: -1.0, 3: 7.0, 4: 0.0}
        for i in range(1, 5):
            with self.subTest(page=i):
                doc, page = self._process(self.data_path / f"rotated_{i}.jpg", i)
                page = doc.id2node[page.id]
                self.assertEqual(page2angle[i], PageNodeWrapper.wrap(page).angle)
                self.assertIsNotNone(page_image_node(doc, page))

    def test_zero_angle(self) -> None:
        for i in range(1, 6):
            with self.subTest(page=i):
                doc, page = self._process(self.data_path / f"short_lines-{i}.png", i)
                page = doc.id2node[page.id]
                self.assertEqual(0, PageNodeWrapper.wrap(page).angle)
                working_image = page_image_node(doc, page).blob_ref().materialize()
                original_image = page_image_node(doc, page, PageOriginalImageNodeLink).blob_ref().materialize()
                self.assertEqual(working_image.shape, original_image.shape)
                self.assertTrue(np.array_equal(working_image, original_image))

    def test_correct_angle(self) -> None:
        doc, page = self._process(self.data_path / "rotated_3.jpg", 0)
        working_image = page_image_node(doc, page).blob_ref().materialize()
        original_image = page_image_node(doc, page, PageOriginalImageNodeLink).blob_ref().materialize()
        text = pytesseract.image_to_string(working_image, lang="rus", config="--psm 3")
        self.assertIn("«Упражнения с решениями»", text)
        text = pytesseract.image_to_string(original_image, lang="rus", config="--psm 3")
        self.assertNotIn("«Упражнения с решениями»", text)
