from dedocutils.preprocessing import AdaptiveBinarizer
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, BlobId, BlobRef, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.datamodel.metadata.image import ImageMetadata
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink, PageOriginalImageNodeLink
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.helpers.page_image import image_node_link, page_image_node


class BinarizerConfig(ImmutableBaseModel):
    block_size: int = 40
    delta: int = 40


class Binarizer(AbstractProcessor[ImmutableBaseModel, BinarizerConfig]):
    """
    Turns colored page images into black-and-white.

    The binarized image is a new working image node (a new blob); the old working image
    is removed (and its blob consumed) unless it is the page original image, which
    survives the run.
    """

    def __init__(self, binarizer: AdaptiveBinarizer) -> None:
        self._binarizer = binarizer

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        try:
            import numpy as np

            image = np.random.default_rng(0).integers(0, 256, (200, 200, 3), dtype=np.uint8)
            AdaptiveBinarizer().preprocess(image=image)
        except Exception:
            return False
        return True

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # the working image and the original image of the pages (via their links)
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink, PageOriginalImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec(deploy_schema=BinarizerConfig)

    @classmethod
    def from_config(cls, config: BinarizerConfig) -> Self:
        return cls(binarizer=AdaptiveBinarizer(block_size=config.block_size, delta=config.delta))

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return any(page_image_node(data, node) is not None for node in data.get_nodes(PageNode))

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        doc = data
        consumed_blobs: list[BlobId] = []
        new_blobs: dict[BlobId, BlobRef] = {}

        for node in data.get_nodes(PageNode):
            working = page_image_node(doc, node)
            if working is None:
                continue
            original = page_image_node(doc, node, PageOriginalImageNodeLink)
            work_links = list(doc.related_node_links(node, PageImageNodeLink))
            if not work_links:
                continue

            binarized_image, _ = self._binarizer.preprocess(image=working.blob_ref().materialize())

            ref = BlobRef.create(binarized_image)
            new_blobs[ref.blob_id] = ref
            image_node = ImageBlobRefNode(
                content=ref.blob_id,
                metadata=ImageMetadata(
                    height=binarized_image.shape[0],
                    width=binarized_image.shape[1],
                    channels=binarized_image.shape[2],
                    dtype=binarized_image.dtype.name,
                ),
            )

            # replace the working image: the old link is dropped, the old node is removed
            # (and its blob consumed) unless it is the page original image
            doc = doc.without_node_links(work_links)
            if original is None or original.id != working.id:
                doc = doc.without_nodes([working.id], cascade=True)
                consumed_blobs.append(working.content)

            doc = doc.with_nodes([image_node])
            doc = doc.with_structure({node: [image_node]})
            doc = doc.with_node_links([image_node_link(node, image_node, PageImageNodeLink)])

        return ProcessorResult(doc=doc, new_blobs=new_blobs, consumed_blobs=consumed_blobs)
