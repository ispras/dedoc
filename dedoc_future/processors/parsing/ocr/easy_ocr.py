import logging
from typing import TYPE_CHECKING

from dedocutils.data_structures import BBox
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, Resource, ResourceProfile
from dedoc_future.configs.ocr import OcrConfig
from dedoc_future.datamodel.metadata.pdf_text import PdfTextMetadata
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.helpers.page_image import page_image_node

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    import easyocr


class EasyOcr(AbstractProcessor[OcrConfig, ImmutableBaseModel]):
    """
    Recognizes text on a page image with EasyOCR.

    EasyOCR returns line-level detections: one :class:`PdfTextNode` per detected line;
    the page is marked as having a text layer. The page image is only read from its blob:
    the node keeps the reference, and the engine frees the blob when the node is removed
    from the document or at the end of the run.

    The reader (and its model) is built once per language, on the first page that needs it:
    ``language`` is a runtime parameter, so it is not available when the processor is created.
    """

    def __init__(self) -> None:
        self._readers: dict[tuple[str, ...], "easyocr.Reader"] = {}

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        try:
            import easyocr  # noqa F401
        except Exception:
            return False
        return True

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # the working image of the pages (via their links)
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile(resource=Resource.GPU)

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec(runtime_schema=OcrConfig)

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> Self:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: OcrConfig) -> bool:
        return any(page_image_node(data, node) is not None for node in data.get_nodes(PageNode))

    def _reader(self, language: tuple[str, ...]) -> "easyocr.Reader":
        # built once per language; the GPU pool is single-threaded, so no locking is needed
        reader = self._readers.get(language)
        if reader is None:
            import easyocr

            reader = self._readers[language] = easyocr.Reader(list(language), verbose=False)
        return reader

    def process(self, data: TalismanDocument, config: OcrConfig) -> TalismanDocument:
        reader = self._reader(tuple(config.language))

        updated_pages: list[PageNode] = []
        new_texts: list[PdfTextNode] = []
        structure: dict[PageNode, list[PdfTextNode]] = {}

        for node in data.get_nodes(PageNode):
            image_node = page_image_node(data, node)
            if image_node is None:
                continue
            logger.info(f"EasyOcr: processing {node.metadata.number} page")
            image = image_node.blob_ref().materialize()

            # update the page first: new nodes must reference the updated object,
            # since tdm ``with_nodes`` re-inserts every referenced object into the document
            updated_page = PageNodeWrapper.wrap(node).set_text_layer(True)

            page_texts: list[PdfTextNode] = []
            for bbox, text, _ in reader.readtext(image):
                if not text.strip():
                    continue
                xs = [point[0] for point in bbox]
                ys = [point[1] for point in bbox]
                text_node = PdfTextNode(
                    content=text,
                    metadata=PdfTextMetadata(
                        bbox=BBox(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)),
                        hidden=False,
                        language=None,
                    ),
                )
                new_texts.append(text_node)
                page_texts.append(text_node)

            structure[updated_page] = page_texts
            updated_pages.append(updated_page)

        doc = data
        if updated_pages or new_texts:
            doc = doc.with_nodes(updated_pages + new_texts)
        if structure:
            doc = doc.with_structure({node: texts for node, texts in structure.items() if texts})
        return doc
