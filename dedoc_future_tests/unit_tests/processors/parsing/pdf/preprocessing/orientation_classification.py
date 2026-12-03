from pathlib import Path
from unittest import TestCase

import cv2
from dedoc_future_tests.utils import file_node, page_with_image

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.datamodel.nodes.page import PageNodeWrapper
from dedoc_future.processors.parsing.pdf.preprocessing.orientation_classification import OrientationClassification, OrientationClassifierConfig


class TestOrientationClassification(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data_path = Path(__file__).parent.parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data" / "scanned"
        # the model is taken from the local artifacts cache
        cls.processor = OrientationClassification.from_config(OrientationClassifierConfig())

    def setUp(self) -> None:
        self._refs = []

    def tearDown(self) -> None:
        for ref in self._refs:
            ref.release()
        self._refs.clear()

    def test_is_available(self) -> None:
        self.assertTrue(OrientationClassification.is_available(strict=False))

    def test_from_config_with_model_path(self) -> None:
        config = OrientationClassifierConfig()
        self.assertIsNone(config.model_path)
        self.assertIsInstance(OrientationClassification.from_config(config), OrientationClassification)

    def test_orientation(self) -> None:
        # a single real page: the predicted angle must be one of the 4 canonical orientations
        file_path = self.data_path / "01_МФО_Наклон.jpg"
        doc, page, image_node = page_with_image(file_node(str(file_path)), cv2.imread(str(file_path)))
        self._refs.append(image_node.blob_ref())

        result = self.processor.process(doc, ImmutableBaseModel())
        # the page image is not consumed, only the angle is stored in the markup
        self.assertEqual([], result.consumed_blobs)
        node = PageNodeWrapper.wrap(result.doc.id2node[page.id])
        self.assertIsNotNone(node.angle)
        self.assertIn(node.angle, (0.0, 90.0, 180.0, 270.0))
