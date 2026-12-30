from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from tdm.datamodel.nodes.file import ImageNode

from dedoc_future.abstract.blob_ref import BlobRef
from dedoc_future.datamodel.metadata.image import ImageMetadata


@dataclass(frozen=True)
class ImageBlobRefNode(ImageNode):
    """
    A tdm image node for data in shared memory.
    ``content`` contains the id of the blob that holds the image pixels;
    the metadata carries the blob shape (width, height, channels) and dtype.
    """
    metadata: ImageMetadata = None

    @classmethod
    def from_image(cls, image: np.ndarray) -> ImageBlobRefNode:
        """
        A node for a new shared-memory blob with a copy of ``image`` (an HxWxC numpy array):
        the blob creation and the image metadata initialization in one place.
        """
        ref = BlobRef.create(image)
        return cls(
            content=ref.blob_id,
            metadata=ImageMetadata(
                height=image.shape[0],
                width=image.shape[1],
                channels=image.shape[2],
                dtype=image.dtype.name,
            ),
        )

    @property
    def image(self) -> np.ndarray:
        return self.blob_ref.materialize()

    @property
    def blob_ref(self) -> BlobRef:
        """The :class:`~dedoc_future.abstract.blob_ref.BlobRef` of the image blob (the shape comes from the metadata)."""
        return BlobRef(blob_id=self.content, shape=(self.metadata.height, self.metadata.width, self.metadata.channels), dtype=self.metadata.dtype)
