from dataclasses import dataclass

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

    def blob_ref(self) -> BlobRef:
        """The :class:`~dedoc_future.abstract.blob_ref.BlobRef` of the image blob (the shape comes from the metadata)."""
        return BlobRef(blob_id=self.content, shape=(self.metadata.height, self.metadata.width, self.metadata.channels), dtype=self.metadata.dtype)
