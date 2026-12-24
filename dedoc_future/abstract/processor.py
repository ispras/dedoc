from __future__ import annotations

from abc import ABCMeta, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar, Generic, TypeVar

from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract.blob_ref import BlobId, BlobRef
from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.abstract.container_spec import ContainerSpec
from dedoc_future.abstract.enums import ExecMode, Resource

_Config = TypeVar("_Config", bound=ImmutableBaseModel)
_DeployConfig = TypeVar("_DeployConfig", bound=ImmutableBaseModel)


@dataclass(frozen=True)
class ResourceProfile:
    resource: Resource = Resource.CPU
    concurrency: ExecMode = ExecMode.THREAD


@dataclass(frozen=True)
class ConfigSpec:
    runtime_schema: type[_Config] = ImmutableBaseModel
    deploy_schema: type[_DeployConfig] = ImmutableBaseModel


@dataclass
class ProcessorResult:
    """
    The result of a processor run.

    Attributes
    ----------
    doc:
        the document after processing.
    new_blobs:
        blobs created by the processor (e.g. a rendered page image stored in shared memory), keyed by blob id; reported to the engine for bookkeeping.
    consumed_blobs:
        ids of the blobs the processor read and that are no longer needed by the subsequent tasks.
    """
    doc: TalismanDocument
    new_blobs: dict[BlobId, BlobRef] = field(default_factory=dict)
    consumed_blobs: list[BlobId] = field(default_factory=list)


class AbstractProcessor(Generic[_Config, _DeployConfig], metaclass=ABCMeta):
    #: the singleton instance of the concrete processor type, created by :meth:`get` on the first use
    _instance: ClassVar[AbstractProcessor | None] = None

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        """
        Whether the processor can be used in the current environment (e.g. external tools are installed).

        :param strict: in strict mode all optional dependencies are required.
        """
        return True

    @classmethod
    @abstractmethod
    def container_spec(cls) -> ContainerSpec:
        ...

    @classmethod
    @abstractmethod
    def resource_profile(cls) -> ResourceProfile:
        ...

    @classmethod
    @abstractmethod
    def config_spec(cls) -> ConfigSpec:
        ...

    @classmethod
    @abstractmethod
    def from_config(cls, config: _DeployConfig) -> Self:
        ...

    @classmethod
    def get(cls, config: _DeployConfig) -> Self:
        """
        The singleton instance of the processor type (created from ``config`` on the first use).

        :param config: the processor deploy config (used only when the instance is created).
        """
        # the instance is stored on the concrete class (not inherited from a parent)
        if cls.__dict__.get("_instance") is None:
            cls._instance = cls.from_config(config)
        return cls._instance

    @classmethod
    @abstractmethod
    def can_process(cls, data: TalismanDocument, config: _Config) -> bool:
        """
        Predicate function that returns whether the processor needs to be executed.

        :param data: Data to check.
        :param config: Processing configuration.
        :return: Whether the processor can process the data.
        """
        ...

    @abstractmethod
    def process(self, data: TalismanDocument, config: _Config) -> ProcessorResult:
        """
        Process the input data and return some result.

        Note on tdm semantics: ``document.with_nodes(nodes)`` re-inserts every node referenced by the given nodes, adopting the referenced objects as passed.
        So when updating a node and adding new nodes that reference it, the new nodes must reference the *updated* object and
        all nodes should be passed in a single``with_nodes`` call, otherwise the update is silently reverted.

        Big data (page images) should not be kept in the document: store it in a shared-memory blob (see :mod:`dedoc_future.abstract.blob_ref`) and
        report the references in :attr:`ProcessorResult.new_blobs` / :attr:`ProcessorResult.consumed_blobs`,
        so the bytes are not pickled between worker processes.

        :param data: Data to process.
        :param config: Processing configuration.
        :return: Processing result.
        """
        ...
