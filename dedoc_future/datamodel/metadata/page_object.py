from dataclasses import dataclass

from dedocutils.data_structures import BBox
from tdm.abstract.datamodel import BaseNodeMetadata


@dataclass(frozen=True, kw_only=True)
class PageObjectMetadata(BaseNodeMetadata):
    bbox: BBox
    caption: str | None = None
