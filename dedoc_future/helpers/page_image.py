"""Helpers to get the working image of a page (an :class:`ImageBlobRefNode` linked from the page)."""
from __future__ import annotations

from tdm import TalismanDocument
from tdm.datamodel.mentions import NodeMention

from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode


def page_image_node(doc: TalismanDocument, page: PageNode, link_type: type[PageImageNodeLink] = PageImageNodeLink) -> ImageBlobRefNode | None:
    """
    The image node linked from the page by the given link type (the working image
    by default, the original image for :class:`PageOriginalImageNodeLink`), or ``None``.
    """
    links = list(doc.related_node_links(page, link_type))
    if not links:
        return None
    node = doc.id2node[links[0].target.node.id]
    return node if isinstance(node, ImageBlobRefNode) else None


def image_node_link(page: PageNode, image: ImageBlobRefNode, link_type: type[PageImageNodeLink] = PageImageNodeLink) -> PageImageNodeLink:
    """A link from the page to the image node of the given link type."""
    return link_type(source=NodeMention(node=page), target=NodeMention(node=image))
