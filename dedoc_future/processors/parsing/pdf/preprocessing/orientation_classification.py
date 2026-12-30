import logging

from pydantic import Field
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, Resource, ResourceProfile
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink
from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode, PageNodeWrapper
from dedoc_future.helpers.artifacts.configuration import ARTIFACTS
from dedoc_future.helpers.page_image import page_image_node

logger = logging.getLogger(__name__)


class OrientationClassifierConfig(ImmutableBaseModel):
    model_path: str | None = Field(default=None, title="Path to model (downloaded automatically when not given)")


class OrientationClassification(AbstractProcessor[ImmutableBaseModel, OrientationClassifierConfig]):
    """
    Classifies the orientation of a page image in degrees [0, 90, 180, 270].

    The detected angle is stored in the page markup; the page image is only read
    from its blob (not consumed, the subsequent tasks may still need it).
    """

    def __init__(self, model_path: str) -> None:
        from dedocutils.preprocessing.orientation_classification import OrientationClassifier

        self._classifier = OrientationClassifier(checkpoint_path=model_path)

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        try:
            import numpy as np
            import torch  # noqa F401
            from dedocutils.preprocessing.orientation_classification import OrientationClassifier  # noqa F401
            torch.from_numpy(np.zeros(1))  # torch's numpy interop may be broken (ABI mismatch)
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
        return ConfigSpec(deploy_schema=OrientationClassifierConfig)

    @classmethod
    def from_config(cls, config: OrientationClassifierConfig) -> Self:
        model_path = config.model_path or ARTIFACTS["orientation_classifier"].download()
        return cls(model_path=model_path)

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return any(page_image_node(data, node) is not None for node in data.get_nodes(PageNode))

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        import cv2
        from PIL import Image

        pages_with_image: list[tuple[PageNodeWrapper, ImageBlobRefNode]] = []
        for node in data.get_nodes(PageNode):
            image_node = page_image_node(data, node)
            if image_node is not None:
                pages_with_image.append((PageNodeWrapper.wrap(node), image_node))
                logger.info(f"OrientationClassification: processing {node.metadata.number} page")

        images = [
            Image.fromarray(cv2.cvtColor(image_node.blob_ref().materialize(), cv2.COLOR_BGR2RGB))
            for _, image_node in pages_with_image
        ]
        angles = self._classifier.predict(images)
        updated = [page.set_angle(angle) for (page, _), angle in zip(pages_with_image, angles)]

        return data.with_nodes(updated) if updated else data
