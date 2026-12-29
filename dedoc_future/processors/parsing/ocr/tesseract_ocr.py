import logging
import shutil
from collections import defaultdict

from dedocutils.data_structures import BBox
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ExecMode, ImmutableBaseModel, Resource, ResourceProfile
from dedoc_future.configs.ocr import OcrConfig
from dedoc_future.datamodel.metadata.pdf_text import PdfTextMetadata
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.helpers.page_image import page_image_node

logger = logging.getLogger(__name__)


class TesseractOcr(AbstractProcessor[OcrConfig, ImmutableBaseModel]):
    """
    Recognizes text on a page image with Tesseract.

    Words are grouped into lines (by block/paragraph/line), one :class:`PdfTextNode` per line;
    the page is marked as having a text layer. The page image is only read from its blob:
    the node keeps the reference, and the engine frees the blob when the node is removed
    from the document or at the end of the run.
    """

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        if shutil.which("tesseract") is None:
            return False
        try:
            import pytesseract

            return len(pytesseract.get_languages()) > 0
        except Exception:
            return False

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # the working image of the pages (via their links)
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile(resource=Resource.CPU, concurrency=ExecMode.PROCESS)  # tesseract

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec(runtime_schema=OcrConfig)

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> Self:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: OcrConfig) -> bool:
        return any(page_image_node(data, node) is not None for node in data.get_nodes(PageNode))

    def process(self, data: TalismanDocument, config: OcrConfig) -> TalismanDocument:
        import pytesseract
        from pytesseract import Output

        updated_pages: list[PageNode] = []
        new_texts: list[PdfTextNode] = []
        structure: dict[PageNode, list[PdfTextNode]] = defaultdict(list)

        for node in data.get_nodes(PageNode):
            image_node = page_image_node(data, node)
            if image_node is None:
                continue
            logger.info(f"TesseractOcr: processing {node.metadata.number} page")
            image = image_node.blob_ref().materialize()

            # update the page first: new nodes must reference the updated object,
            # since tdm ``with_nodes`` re-inserts every referenced object into the document
            updated_page = PageNodeWrapper.wrap(node).set_text_layer(True)

            raw = pytesseract.image_to_data(image, lang=",".join(config.language), output_type=Output.DICT)

            lines: dict[tuple[int, int, int], list[int]] = defaultdict(list)
            for i, text in enumerate(raw["text"]):
                if not text.strip():
                    continue
                lines[(raw["block_num"][i], raw["par_num"][i], raw["line_num"][i])].append(i)

            for indices in lines.values():
                left = min(raw["left"][i] for i in indices)
                top = min(raw["top"][i] for i in indices)
                right = max(raw["left"][i] + raw["width"][i] for i in indices)
                bottom = max(raw["top"][i] + raw["height"][i] for i in indices)
                text = " ".join(raw["text"][i] for i in indices)
                text_node = PdfTextNode(
                    content=text,
                    metadata=PdfTextMetadata(
                        bbox=BBox(left, top, right - left, bottom - top),
                        hidden=False,
                        language=config.language[0] if len(config.language) == 1 else None,
                    ),
                )
                new_texts.append(text_node)
                structure[updated_page].append(text_node)

            updated_pages.append(updated_page)

        doc = data
        if updated_pages or new_texts:
            doc = doc.with_nodes(updated_pages + new_texts)
        if structure:
            doc = doc.with_structure(dict(structure))
        return doc
