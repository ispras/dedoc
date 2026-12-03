"""Helpers for building small tdm documents in tests."""
from typing import Sequence

import numpy as np
from tdm import DefaultDocumentFactory, TalismanDocument
from tdm.datamodel.mentions import NodeMention

from dedoc_future.abstract.blob_ref import BlobRef
from dedoc_future.datamodel.metadata.file import FileMetadata
from dedoc_future.datamodel.metadata.image import ImageMetadata
from dedoc_future.datamodel.metadata.page import PageMetadata
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink, PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode


def file_node(content: str, **metadata: str | int | bool) -> FileNode:
    return FileNode(content=content, metadata=FileMetadata(**metadata))


def file_doc(content: str, **metadata: str | int | bool) -> tuple[TalismanDocument, FileNode]:
    """A document with a single file node (the main root)."""
    node = file_node(content, **metadata)
    doc = DefaultDocumentFactory.create_document().with_nodes([node]).with_main_root(node)
    return doc, node


def page_doc(file: FileNode, numbers: Sequence[int] = (0,)) -> tuple[TalismanDocument, list[PageNode]]:
    """A document with a file node and page nodes under it."""
    pages = [PageNode(metadata=PageMetadata(number=n)) for n in numbers]
    doc = DefaultDocumentFactory.create_document().with_nodes([file, *pages])
    structure = {file: list(pages)}
    doc = doc.with_structure(structure).with_roots([file.id]).with_main_root(file.id)
    return doc, pages


def new_image_node(image: np.ndarray) -> tuple[ImageBlobRefNode, BlobRef]:
    """An image node with its shared-memory blob (``image``: a HxWx(3,) uint8 numpy array)."""
    ref = BlobRef.create(image)
    metadata = ImageMetadata(height=image.shape[0], width=image.shape[1], channels=image.shape[2], dtype=image.dtype.name)
    node = ImageBlobRefNode(content=ref.blob_id, metadata=metadata)
    return node, ref


def page_with_image(file: FileNode, image: np.ndarray, number: int = 0) -> tuple[TalismanDocument, PageNode, ImageBlobRefNode]:
    """
    A document with a file node, a page node and an image node:
    the image is the page working and original image (linked and a structure child).
    """
    page = PageNode(metadata=PageMetadata(number=number))
    image_node, ref = new_image_node(image)
    doc = DefaultDocumentFactory.create_document().with_nodes([file, page, image_node])
    doc = doc.with_structure({file: [page], page: [image_node]}).with_roots([file.id]).with_main_root(file.id)
    doc = doc.with_node_links([
        PageImageNodeLink(source=NodeMention(node=page), target=NodeMention(node=image_node)),
        PageOriginalImageNodeLink(source=NodeMention(node=page), target=NodeMention(node=image_node)),
    ])
    return doc, page, image_node


def release_image_node(image_node: ImageBlobRefNode) -> None:
    """Release the shared-memory blob of an image node (tests cleanup)."""
    image_node.blob_ref().release()
