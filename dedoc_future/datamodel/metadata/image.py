from dataclasses import dataclass

from tdm.datamodel.nodes.file import ImageNodeMetadata


@dataclass(frozen=True, kw_only=True)
class ImageMetadata(ImageNodeMetadata):
    """
    Metadata of an :class:`~dedoc_future.datamodel.nodes.image_blob_ref.ImageBlobRefNode`.

    Extends the tdm :class:`ImageNodeMetadata` (width, height) with the blob channels and dtype:
    together with width and height they define the blob shape, so the blob data can be
    materialized from the node alone.
    """
    width: int
    height: int
    channels: int
    dtype: str
