from __future__ import annotations

from abc import ABCMeta, abstractmethod
from typing import Generic, TYPE_CHECKING, TypeVar

from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import ContainerSpec, ImmutableBaseModel, ResourceProfile
from dedoc_future.abstract.modules.abstract import AbstractModule

if TYPE_CHECKING:
    from dedoc_future.configs.deploy_time import DeployConfig
    from dedoc_future.configs.runtime import RuntimeConfig


_Input = TypeVar("_Input")
_Output = TypeVar("_Output")


class TaskModule(AbstractModule, Generic[_Input, _Output], metaclass=ABCMeta):
    """
    A module that the orchestrator executes as a task on a worker pool.
    """

    @classmethod
    @abstractmethod
    def container_spec(cls) -> ContainerSpec:
        """
        Spec of the document fragment the module operates on.
        """
        ...

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        """
        Resources the task needs (CPU/GPU, thread/process parallelism).
        """
        return ResourceProfile()

    @classmethod
    def deploy_schema(cls) -> type[ImmutableBaseModel]:
        return ImmutableBaseModel

    @classmethod
    def child_types(cls) -> tuple[type[AbstractModule], ...]:
        return ()

    def runtime_schema(self) -> type[ImmutableBaseModel]:
        return ImmutableBaseModel

    def children(self) -> dict[str, AbstractModule]:
        return {}

    @abstractmethod
    def run(self, data: _Input, params: ImmutableBaseModel) -> _Output:
        """
        The task body, executed on a worker.

        :param data: the task data.
        :param params: the module's own runtime config (the part of the system runtime config).
        :return: the task result.
        """
        ...

    def resolve(self, document: TalismanDocument, params: RuntimeConfig) -> tuple[AbstractModule, ...]:
        return (self,)

    def materialize(self, deploy_config: DeployConfig, *, strict: bool = False) -> Self:
        return self
