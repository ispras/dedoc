"""
Full pipeline integration tests.

Runs the ``document_parser`` system (metadata -> mime -> auto parser -> per-page
split/render/ocr/merge) on real files from ``tests/data``.
"""
from pathlib import Path
from unittest import TestCase

from tdm import DefaultDocumentFactory
from tdm.datamodel.nodes import TextNode

from dedoc_future.abstract import ProcessingStatus
from dedoc_future.datamodel.node_links.page_image import PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.execution import Orchestrator, ProcessingResult, WorkerPools
from dedoc_future.execution.system_config import SystemConfig
from dedoc_future.helpers.page_image import page_image_node
from dedoc_future.modules import default_registry

DATA = Path(__file__).parent.parent.parent.resolve() / "tests" / "data"


def run_pipeline(file_path: str, params: dict | None = None) -> tuple[ProcessingResult, FileNode]:
    registry = default_registry()
    config = SystemConfig.build(registry, "document_parser")
    file_node = FileNode(content=str(file_path))
    doc = DefaultDocumentFactory.create_document().with_nodes([file_node]).with_main_root(file_node)

    with WorkerPools(config.deploy_config, cpu_workers=2) as workers:
        return Orchestrator(config, workers).run(doc, params or {}), file_node


class TestPdfPipeline(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # the multipage test document is Russian: the OCR language is a runtime parameter
        cls.result, cls.file_node = run_pipeline(DATA / "pdf_with_text_layer" / "multipage.pdf", params={"global": {"language": ["rus"]}})

    def test_status(self) -> None:
        self.assertEqual(ProcessingStatus.OK, self.result.status)

    def test_file_metadata(self) -> None:
        metadata = self.result.doc.id2node[self.file_node.id].metadata
        self.assertEqual("multipage.pdf", metadata.name)
        self.assertEqual("application/pdf", metadata.mime)
        self.assertEqual(".pdf", metadata.extension)
        self.assertTrue(metadata.need_parse)
        self.assertIsNotNone(metadata.size)

    def test_pages(self) -> None:
        pages = sorted(self.result.doc.get_nodes(PageNode), key=lambda page: page.metadata.number)
        self.assertEqual(9, len(pages))
        for page in pages:
            doc = self.result.doc
            page = doc.id2node[page.id]
            wrapper = PageNodeWrapper.wrap(page)
            self.assertTrue(wrapper.text_layer, f"page {page.metadata.number} has no text layer")
            # each page has its rendered image: a structure child linked as the working and original image
            self.assertIsNotNone(page_image_node(doc, page), f"page {page.metadata.number} has no working image")
            self.assertIsNotNone(page_image_node(doc, page, PageOriginalImageNodeLink), f"page {page.metadata.number} has no original image")
            self.assertIsInstance(doc.id2node[page_image_node(doc, page).id], ImageBlobRefNode)

    def test_structure(self) -> None:
        doc = self.result.doc
        pages = [child for child in doc.child_nodes(self.file_node.id) if isinstance(child, PageNode)]
        self.assertEqual(9, len(pages))
        for page in pages:
            children = [child for child in doc.child_nodes(page.id) if isinstance(child, PdfTextNode)]
            self.assertTrue(children, f"page {page.metadata.number} has no text nodes")
            # the text nodes are attached to the page by the structure only (no node refs in metadata)
            for text in children:
                self.assertNotIn("page_ref", text.metadata.__dict__)

    def test_texts(self) -> None:
        doc = self.result.doc
        pages = sorted(doc.get_nodes(PageNode), key=lambda page: page.metadata.number)
        texts = {
            page.metadata.number: [child.content for child in doc.child_nodes(page.id) if isinstance(child, PdfTextNode)] for page in pages
        }
        self.assertEqual(
            {
                0: ["Первая страница"],
                1: ["Вторая страница"],
                2: ["Третья страница"],
                3: ["Четвёртая страница"],
                4: ["Пятая страница"],
                5: ["Шестая страница"],
                6: ["Седьмая страница"],
                7: ["Восьмая страница"],
                8: ["Девятая страница"],
            },
            texts,
        )

    def test_page_range_param(self) -> None:
        result, file_node = run_pipeline(DATA / "pdf_with_text_layer" / "multipage.pdf", params={"global": {"end_page": 3, "language": ["rus"]}})
        self.assertEqual(ProcessingStatus.OK, result.status)
        pages = list(result.doc.get_nodes(PageNode))
        self.assertEqual(3, len(pages))
        self.assertListEqual([0, 1, 2], sorted(page.metadata.number for page in pages))


class TestDocxPipeline(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result, cls.file_node = run_pipeline(DATA / "docx" / "english_doc.docx")

    def test_status(self) -> None:
        self.assertEqual(ProcessingStatus.OK, self.result.status)

    def test_file_metadata(self) -> None:
        metadata = self.result.doc.id2node[self.file_node.id].metadata
        self.assertEqual("english_doc.docx", metadata.name)
        self.assertEqual(".docx", metadata.extension)
        self.assertTrue(metadata.need_parse)

    def test_texts(self) -> None:
        doc = self.result.doc
        texts = [child for child in doc.child_nodes(self.file_node.id) if isinstance(child, TextNode)]
        self.assertEqual(
            [
                "THE GREAT ENGLISH DOCUMENT",
                "1) Fisrst item with some english text",
                "2) Second item with some even more inglish text. Let me speek from my heart",
            ],
            [text.content for text in texts],
        )

    def test_no_pages(self) -> None:
        self.assertEqual(0, len(list(self.result.doc.get_nodes(PageNode))))
