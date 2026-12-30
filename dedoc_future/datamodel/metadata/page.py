from dataclasses import dataclass

from tdm.abstract.datamodel import BaseNodeMetadata


@dataclass(frozen=True, kw_only=True)
class PageMetadata(BaseNodeMetadata):
    number: int
