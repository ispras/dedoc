from pathlib import Path
from unittest import TestCase

import cv2
import numpy as np
import pytesseract
from dedoc_future_tests.utils import file_node, page_with_image

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.datamodel.node_links.page_image import PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode
from dedoc_future.helpers.page_image import page_image_node
from dedoc_future.processors.parsing.pdf.preprocessing.binarization import Binarizer, BinarizerConfig


class TestBinarizer(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data_path = Path(__file__).parent.parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data"
        cls.processor = Binarizer.from_config(BinarizerConfig())

    def setUp(self) -> None:
        self._refs = []

    def tearDown(self) -> None:
        for ref in self._refs:
            ref.release()
        self._refs.clear()

    def test_is_available(self) -> None:
        self.assertTrue(Binarizer.is_available(strict=False))

    def test_image(self) -> None:
        file_path = self.data_path / "scanned" / "01_МФО_Наклон.jpg"
        image = cv2.imread(str(file_path))
        doc, page, original_image_node = page_with_image(file_node(str(file_path)), image)

        result = self.processor.process(doc, ImmutableBaseModel())
        # the result carries both the surviving original image and the new binarized one
        self._refs.extend(node.blob_ref for node in result.get_nodes(ImageBlobRefNode))
        self.assertEqual(2, len(list(result.get_nodes(ImageBlobRefNode))))

        # the working image is replaced, the original image survives the run
        working_image_node = page_image_node(result, page)
        original_image_node = page_image_node(result, page, PageOriginalImageNodeLink)
        self.assertIsNotNone(working_image_node)
        self.assertIsNotNone(original_image_node)
        self.assertNotEqual(working_image_node.id, original_image_node.id)

        working_image = working_image_node.blob_ref.materialize()
        original_image = original_image_node.blob_ref.materialize()
        self.assertEqual(working_image.shape, original_image.shape)
        self.assertFalse(np.array_equal(working_image, original_image))

        text = pytesseract.image_to_string(working_image, lang="rus", config="--psm 3")
        self.assertIn("ЦЕНТРАЛЬНЫЙ БАНК РОССИЙСКОЙ ФЕДЕРАЦИИ", text)
