import mimetypes
import os
from dataclasses import replace
from pathlib import Path

from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.datamodel.nodes.file import FileNode
from dedoc_future.helpers.formats import splitext_


class MetadataExtractor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Fills in basic file info (name, size, modification times, guessed mime) of :class:`FileNode` metadata."""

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
            stat = os.stat(node.content)
            metadata = replace(
                node.metadata,
                mime=mimetypes.guess_type(node.content)[0] or "application/octet-stream",
                name=Path(node.content).name,
                extension=splitext_(node.content)[1],
                size=stat.st_size,
                modified_time=int(stat.st_mtime),
                created_time=int(stat.st_ctime),
                access_time=int(stat.st_atime),
            )
            updated.append(replace(node, metadata=metadata))

        return ProcessorResult(doc=data.with_nodes(updated) if updated else data)
