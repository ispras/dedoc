from pathlib import Path
from unittest import TestCase

import cv2
from dedoc_future_tests.utils import file_doc
from tdm import TalismanDocument

from dedoc_future.configs.pdf_base import PdfBaseConfig
from dedoc_future.datamodel.node_links.page_image import PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.helpers.page_image import page_image_node


class TestPagesCreator(TestCase):
    def setUp(self) -> None:
        self.data_path = Path(__file__).parent.parent.parent.parent.parent.parent.parent.resolve() / "tests" / "data"
        self._refs = []
        from dedoc_future.processors.parsing.pdf.render.pages_creator import PagesCreator

        self.processor = PagesCreator()

    def tearDown(self) -> None:
        for ref in self._refs:
            ref.release()
        self._refs.clear()

    def _process(self, file_path: Path, config: PdfBaseConfig, **metadata: str | bool) -> tuple[TalismanDocument, FileNode]:
        doc, file_node = file_doc(str(file_path), **metadata)
        result = self.processor.process(doc, config)
        self._refs.extend(node.blob_ref for node in result.get_nodes(ImageBlobRefNode))
        return result, file_node

    def test_pdf(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "example.pdf"
        doc, file_node = self._process(file_path, PdfBaseConfig(), extension=".pdf", need_parse=True)

        page_nodes = list(doc.child_nodes(file_node))
        self.assertEqual(1, len(page_nodes))
        self.assertTrue(isinstance(page_nodes[0], PageNode))
        self.assertEqual(0, page_nodes[0].metadata.number)

    def test_page_range(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "multipage.pdf"

        for start_page, end_page in [(1, 1), (1, 2), (2, 2), (2, 3), (5, 8), (9, 9)]:
            with self.subTest(start_page=start_page, end_page=end_page):
                doc, file_node = self._process(file_path, PdfBaseConfig(start_page=start_page, end_page=end_page), extension=".pdf", need_parse=True)
                page_nodes = list(doc.child_nodes(file_node))
                self.assertEqual(end_page - start_page + 1, len(page_nodes))
                self.assertListEqual(list(range(start_page - 1, end_page)), [page.metadata.number for page in page_nodes])

        for start_page in (1, 2, 9):
            with self.subTest(start_page=start_page, end_page=None):
                doc, file_node = self._process(file_path, PdfBaseConfig(start_page=start_page), extension=".pdf", need_parse=True)
                page_nodes = list(doc.child_nodes(file_node))
                self.assertEqual(9 - start_page + 1, len(page_nodes))
                self.assertListEqual(list(range(start_page - 1, 9)), [page.metadata.number for page in page_nodes])

    def test_page_out_of_limit(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "multipage.pdf"

        for start_page, end_page in [(10, 11), (11, None)]:
            with self.subTest(start_page=start_page, end_page=end_page):
                doc, file_node = self._process(file_path, PdfBaseConfig(start_page=start_page, end_page=end_page), extension=".pdf", need_parse=True)
                self.assertEqual(0, len(doc.child_nodes(file_node)))

        doc, file_node = self._process(file_path, PdfBaseConfig(end_page=11), extension=".pdf", need_parse=True)
        page_nodes = list(doc.child_nodes(file_node))
        self.assertEqual(9, len(page_nodes))
        self.assertListEqual(list(range(9)), [page.metadata.number for page in page_nodes])

    def test_image(self) -> None:
        file_path = self.data_path / "scanned" / "example.jpg"
        doc, file_node = self._process(file_path, PdfBaseConfig(), extension=".jpg", need_parse=True)

        page_nodes = list(doc.child_nodes(file_node))
        self.assertEqual(1, len(page_nodes))
        page = page_nodes[0]
        self.assertEqual(0, page.metadata.number)

        # the page image: a structure child with the working and original links, the pixels in a blob
        image_node = page_image_node(doc, page)
        self.assertIsInstance(image_node, ImageBlobRefNode)
        self.assertIsNotNone(page_image_node(doc, page, PageOriginalImageNodeLink))
        self.assertEqual(image_node.id, doc.child_nodes(page)[0].id)

        image = image_node.blob_ref.materialize()
        self.assertEqual(cv2.imread(str(file_path)).shape, image.shape)

    def test_not_parseable(self) -> None:
        file_path = self.data_path / "pdf_with_text_layer" / "example.pdf"

        doc, file_node = self._process(file_path, PdfBaseConfig(), extension=".pdf", need_parse=False)
        self.assertEqual(0, len(doc.child_nodes(file_node)))

        doc, file_node = self._process(file_path, PdfBaseConfig(), extension=".txt")
        self.assertEqual(0, len(doc.child_nodes(file_node)))
        self.assertFalse(self.processor.can_process(doc, PdfBaseConfig()))
