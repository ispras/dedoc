import logging
import os
import shutil
import tempfile
import uuid

import cv2
import numpy as np
from pdf2image.pdf2image import convert_from_path
from tdm import TalismanDocument
from tdm.datamodel.mentions import NodeMention
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ExecMode, ImmutableBaseModel, Resource, ResourceProfile
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink, PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode

logger = logging.getLogger(__name__)


class PopplerRender(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """
    Renders the original image of a PDF page using poppler.

    The rendered image is stored in a shared-memory blob; the page is linked to the new
    image node both as its working image and as its original image.
    """

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        return shutil.which("pdftoppm") is not None

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # the file node (the source pdf path) and the original images of the pages (via their links)
        return ContainerSpec(nodes=frozenset({PageNode}), include_parents=True, links=frozenset({PageOriginalImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile(resource=Resource.CPU, concurrency=ExecMode.PROCESS)  # poppler

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> Self:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return any(
            not list(data.related_node_links(node, PageOriginalImageNodeLink))
            for node in data.get_nodes(PageNode)
        )

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        new_nodes: list[ImageBlobRefNode] = []
        new_links: list[PageImageNodeLink | PageOriginalImageNodeLink] = []
        structure: dict[PageNode, list[ImageBlobRefNode]] = {}

        for node in data.get_nodes(PageNode):
            if list(data.related_node_links(node, PageOriginalImageNodeLink)):
                continue
            logger.info(f"PdfRender: processing {node.metadata.number} page")
            page_num = node.metadata.number + 1
            # an explicit unique output prefix: the default one is a module-level generator
            # shared between calls, which is not thread-safe (``next()`` races in pdf2image)
            output_file = os.path.join(tempfile.gettempdir(), f"dedoc_page{uuid.uuid4().hex}")
            images = convert_from_path(data.parent(node).content, first_page=page_num, last_page=page_num, output_file=output_file)
            image = cv2.cvtColor(np.array(images[0]), cv2.COLOR_RGB2BGR)
            image_node = ImageBlobRefNode.from_image(image)
            new_nodes.append(image_node)
            new_links.append(PageImageNodeLink(source=NodeMention(node=node), target=NodeMention(node=image_node)))
            new_links.append(PageOriginalImageNodeLink(source=NodeMention(node=node), target=NodeMention(node=image_node)))
            structure[node] = [image_node]

        if not new_nodes:
            return data

        doc = data.with_nodes(new_nodes)
        doc = doc.with_structure(structure)
        doc = doc.with_node_links(new_links)
        return doc
