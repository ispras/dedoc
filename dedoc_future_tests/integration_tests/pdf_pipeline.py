"""
Full pdf pipeline run under the orchestrator: the image chain (binarization, orientation
classification, skew correction) and the OCR over a multipage pdf, at most 3 sublanes (pages)
processed at a time.
"""
import logging
from pathlib import Path
from unittest import TestCase

from tdm import DefaultDocumentFactory

from dedoc_future.abstract import ProcessingStatus
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.execution import Orchestrator, WorkerPools
from dedoc_future.execution.system_config import SystemConfig
from dedoc_future.modules import default_registry

DATA = Path(__file__).parent.parent.parent.resolve() / "tests" / "data"


class TestPdfPipeline(TestCase):
    def test_multipage_image_chain_and_ocr(self) -> None:
        # the per-page "processing ... page" logs of the processors are shown for the tasks running in the main process
        logging.basicConfig(level=logging.INFO, format="[%(process)d] %(levelname)s %(name)s: %(message)s")

        registry = default_registry()
        config = SystemConfig.build(registry, "document_parser")
        file_node = FileNode(content=str(DATA / "pdf_with_text_layer" / "multipage.pdf"))
        doc = DefaultDocumentFactory.create_document().with_nodes([file_node]).with_main_root(file_node)

        # the optional image chain stages are disabled by default: enable them for this run
        runtime_params = {
            "global": {"language": ["rus"]},
            "pdf_module": {"binarization": True, "orientation_classification": True, "skew_correction": True},
        }
        with WorkerPools(config.deploy_config, cpu_workers=2) as workers:
            result = Orchestrator(config, workers, max_concurrent_sublanes=3).run(doc, runtime_params)

        self.assertEqual(ProcessingStatus.OK, result.status, result.error)
        pages = sorted(result.doc.get_nodes(PageNode), key=lambda page: page.metadata.number)
        all_text = []
        self.assertEqual(9, len(pages))
        for page in pages:
            texts = [child.content for child in result.doc.child_nodes(page.id) if isinstance(child, PdfTextNode)]
            self.assertTrue(texts, f"page {page.metadata.number} has no text nodes")
            # the orientation classification and the skew correction store the page angle in its markup
            self.assertIsNotNone(PageNodeWrapper.wrap(page).angle, f"page {page.metadata.number} has no angle")
            all_text.extend(texts)
        print("\n".join(all_text))  # noqa
