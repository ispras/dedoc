import logging

from dedocutils.preprocessing import SkewCorrector
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ResourceProfile
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink, PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.helpers.page_image import image_node_link, page_image_node

logger = logging.getLogger(__name__)


class SkewCorrection(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """
    Skew correction of the page image (for small angles, < 45 degrees).

    The corrected image is a new working image node (a new blob); the old working image
    is removed unless it is the page original image, which survives the run (the engine
    frees the blob of a removed node). The detected rotation angle is stored in the page markup.
    """

    def __init__(self) -> None:
        self._skew_corrector = SkewCorrector()

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # the working image and the original image of the pages (via their links)
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink, PageOriginalImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> Self:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return any(page_image_node(data, node) is not None for node in data.get_nodes(PageNode))

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        doc = data

        for node in data.get_nodes(PageNode):
            working = page_image_node(doc, node)
            if working is None:
                continue
            original = page_image_node(doc, node, PageOriginalImageNodeLink)
            work_links = list(doc.related_node_links(node, PageImageNodeLink))
            if not work_links:
                continue

            page = PageNodeWrapper.wrap(node)
            parameters = {} if page.angle is None else {"orientation_angle": page.angle}
            logger.info(f"SkewCorrection: processing {node.metadata.number} page")
            rotated_image, angle_dict = self._skew_corrector.preprocess(image=working.blob_ref().materialize(), parameters=parameters)
            image_node = ImageBlobRefNode.from_image(rotated_image)

            updated_page = page.set_angle(angle_dict["rotated_angle"])

            # replace the working image: the old link is dropped, the old node is removed
            # unless it is the page original image;
            # the updated page object is used in the structure and the link, since tdm
            # validates that an element's type matches the object stored in the document
            doc = doc.without_node_links(work_links)
            if original is None or original.id != working.id:
                doc = doc.without_nodes([working.id], cascade=True)

            doc = doc.with_nodes([image_node, updated_page])
            doc = doc.with_structure({updated_page: [image_node]})
            doc = doc.with_node_links([image_node_link(updated_page, image_node, PageImageNodeLink)])

        return doc
