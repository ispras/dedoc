from pathlib import Path
from unittest import TestCase

import numpy as np
from dedoc_future_tests.utils import file_node, page_doc, page_with_image

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.datamodel.node_links.page_image import PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode
from dedoc_future.helpers.page_image import page_image_node


class TestPopplerRender(TestCase):
    def setUp(self) -> None:
        self.data_path = Path(__file__).parent.parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data"
        self._refs = []
        from dedoc_future.processors.parsing.pdf.render.poppler_render import PopplerRender

        self.processor = PopplerRender()

    def tearDown(self) -> None:
        for ref in self._refs:
            ref.release()
        self._refs.clear()

    def test_multipage(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "multipage.pdf"
        file = file_node(str(file_path))
        doc, pages = page_doc(file, numbers=range(5))
        result = self.processor.process(doc, ImmutableBaseModel())

        image_nodes = list(result.get_nodes(ImageBlobRefNode))
        self.assertEqual(len(pages), len(image_nodes))
        self._refs.extend(node.blob_ref for node in image_nodes)

        for page in pages:
            image_node = page_image_node(result, page)
            self.assertIsNotNone(image_node, f"page {page.metadata.number} is not rendered")
            self.assertIsNotNone(page_image_node(result, page, PageOriginalImageNodeLink), f"page {page.metadata.number} has no original image")
            # the image is a structure child of the page
            self.assertEqual(image_node.id, result.child_nodes(page.id)[0].id)

            image = image_node.blob_ref.materialize()
            self.assertEqual((2339, 1654, 3), image.shape)
            self.assertEqual("uint8", image.dtype.name)

    def test_rendered_pages_are_skipped(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "multipage.pdf"
        file = file_node(str(file_path))
        doc, page, image_node = page_with_image(file, np.zeros((10, 10, 3), dtype="uint8"))
        self._refs.append(image_node.blob_ref)

        self.assertFalse(self.processor.can_process(doc, ImmutableBaseModel()))
        result = self.processor.process(doc, ImmutableBaseModel())
        self.assertIs(result, doc)
