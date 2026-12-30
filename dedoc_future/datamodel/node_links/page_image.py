from dataclasses import dataclass

from tdm.abstract.datamodel import AbstractNodeLink, Identifiable
from tdm.datamodel.mentions import NodeMention


@dataclass(frozen=True)
class PageImageNodeLink(Identifiable, AbstractNodeLink[NodeMention, NodeMention]):
    """
    Link from a page node (source) to its current working image node (target).
    The image may have been changed by preprocessing (binarization, rotation, ...),
    so it can differ from the original image.
    """
    pass


@dataclass(frozen=True)
class PageOriginalImageNodeLink(Identifiable, AbstractNodeLink[NodeMention, NodeMention]):
    """Link from a page node (source) to its original rendered image node (target)."""
    pass
