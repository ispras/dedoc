from __future__ import annotations

from abc import ABCMeta, abstractmethod
from typing import TYPE_CHECKING

from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.abstract.modules import AbstractModule
from dedoc_future.abstract.modules.task_module import TaskModule

if TYPE_CHECKING:
    from dedoc_future.configs.deploy_time import DeployConfig
    from dedoc_future.configs.runtime import RuntimeConfig


class SimpleModule(TaskModule[TalismanDocument, ProcessorResult], metaclass=ABCMeta):
    """
    A module that wraps a single :class:`~dedoc_future.abstract.AbstractProcessor`.

    The module delegates container spec, resource profile and config schemas to the processor,
    and the run-time applicability check to ``processor.can_process``.
    The processor instance is a singleton per processor type (see :meth:`~dedoc_future.abstract.AbstractProcessor.get`).
    """

    def __init__(self) -> None:
        super().__init__()
        self._processor: AbstractProcessor | None = None

    @classmethod
    @abstractmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        """
        The processor wrapped by the module.
        """
        ...

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return cls.processor_type().container_spec()

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return cls.processor_type().resource_profile()

    @classmethod
    def deploy_schema(cls) -> type[ImmutableBaseModel]:
        return cls.processor_type().config_spec().deploy_schema

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        return cls.processor_type().is_available(strict)

    def runtime_schema(self) -> type[ImmutableBaseModel]:
        return self.processor_type().config_spec().runtime_schema

    def materialize(self, deploy_config: DeployConfig, *, strict: bool = False) -> Self:
        self._processor = self.processor_type().get(getattr(deploy_config, self.name, ImmutableBaseModel()))
        return self

    def resolve(self, document: TalismanDocument, params: RuntimeConfig) -> tuple[AbstractModule, ...]:
        if self._processor is None:
            raise RuntimeError(f"Processor is not set for `{self.name}` module")
        container = self.container_spec().build(document)
        if self._processor.can_process(container, params.for_module(self.name)):
            return (self,)
        return ()

    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> ProcessorResult:
        if self._processor is None:
            raise RuntimeError(f"Processor is not set for `{self.name}` module")
        return self._processor.process(data, params)
