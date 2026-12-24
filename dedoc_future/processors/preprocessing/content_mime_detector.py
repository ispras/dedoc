from dataclasses import replace

import magic
import puremagic
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.helpers.formats import MIME2EXTENSION, format_of, splitext_


class ContentMimeDetector(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """
    Determines the real mime type of a file from its content and marks the file
    as parseable (``need_parse``) when its format is supported.
    """

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({FileNode}))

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
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        updated = []
        for node in data.get_nodes(FileNode):
            mime = magic.from_file(node.content, mime=True)

            if mime == "application/octet-stream":
                try:
                    mime = puremagic.from_file(node.content, mime=True)
                except puremagic.main.PureError:
                    pass

            extension = MIME2EXTENSION.get(mime, splitext_(node.content)[1])
            metadata = replace(node.metadata, mime=mime, extension=extension, need_parse=format_of(extension, mime) is not None)
            updated.append(replace(node, metadata=metadata))

        return ProcessorResult(doc=data.with_nodes(updated) if updated else data)
