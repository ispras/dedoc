import shutil
import subprocess
from collections import defaultdict

import cv2
from tdm import TalismanDocument
from tdm.datamodel.mentions import NodeMention
from typing_extensions import Self

from dedoc_future.abstract import (
    AbstractProcessor,
    BlobRef,
    ConfigSpec,
    ContainerSpec,
    ExecMode,
    ImmutableBaseModel,
    ProcessorResult,
    Resource,
    ResourceProfile,
)
from dedoc_future.configs.pdf_base import PdfBaseConfig
from dedoc_future.datamodel.metadata.image import ImageMetadata
from dedoc_future.datamodel.metadata.page import PageMetadata
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink, PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.errors.config import ConfigError
from dedoc_future.helpers.formats import PAGE_FORMATS, format_of_node


def _pdf_page_count(path: str) -> int:
    """The number of pages of a pdf file (``pdfinfo``, part of poppler)."""
    info = subprocess.run(["pdfinfo", path], capture_output=True, text=True, check=True).stdout
    for line in info.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", maxsplit=1)[1].strip())
    raise ConfigError(f"Cannot determine the page count of `{path}`: no `Pages` line in the pdfinfo output")


class PagesCreator(AbstractProcessor[PdfBaseConfig, ImmutableBaseModel]):
    """
    Creates a :class:`PageNode` per page of a parseable file
    (each PDF page, or a single page for image files), attached to the file node.
    For image files the page image is loaded into a shared-memory blob
    and linked to the page as its working and original image.
    """

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        return shutil.which("pdfinfo") is not None

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({FileNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile(resource=Resource.CPU, concurrency=ExecMode.PROCESS)  # poppler

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec(runtime_schema=PdfBaseConfig)

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> Self:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: PdfBaseConfig) -> bool:
        return any(
            node.metadata.need_parse and format_of_node(node) in PAGE_FORMATS
            for node in data.get_nodes(FileNode)
        )

    def process(self, data: TalismanDocument, config: PdfBaseConfig) -> ProcessorResult:
        new_nodes: list[PageNode | ImageBlobRefNode] = []
        new_links: list[PageImageNodeLink | PageOriginalImageNodeLink] = []
        structure: dict[PageNode | FileNode, list[PageNode | ImageBlobRefNode]] = defaultdict(list)
        new_blobs: dict[str, BlobRef] = {}

        for node in data.get_nodes(FileNode):
            if not node.metadata.need_parse or format_of_node(node) not in PAGE_FORMATS:
                continue

            if format_of_node(node) == "image":
                image = cv2.imread(node.content)
                ref = BlobRef.create(image)
                new_blobs[ref.blob_id] = ref
                image_node = ImageBlobRefNode(
                    content=ref.blob_id,
                    metadata=ImageMetadata(
                        height=image.shape[0],
                        width=image.shape[1],
                        channels=image.shape[2],
                        dtype=image.dtype.name,
                    ),
                )
                page = PageNode(metadata=PageMetadata(number=0))
                new_nodes += [page, image_node]
                new_links.append(PageImageNodeLink(source=NodeMention(node=page), target=NodeMention(node=image_node)))
                new_links.append(PageOriginalImageNodeLink(source=NodeMention(node=page), target=NodeMention(node=image_node)))
                structure[node].append(page)
                structure[page].append(image_node)
            else:  # pdf
                pages_count = _pdf_page_count(node.content)
                # the config page range is 1-based, page numbers are 0-based
                for page_number in range((config.start_page or 1) - 1, min(config.end_page or pages_count, pages_count)):
                    page = PageNode(metadata=PageMetadata(number=page_number))
                    new_nodes.append(page)
                    structure[node].append(page)

        if not new_nodes:
            return ProcessorResult(doc=data)

        doc = data.with_nodes(new_nodes)
        doc = doc.with_structure(dict(structure))
        if new_links:
            doc = doc.with_node_links(new_links)
        return ProcessorResult(doc=doc, new_blobs=new_blobs)
