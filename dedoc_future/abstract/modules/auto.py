from __future__ import annotations

import logging
from abc import ABCMeta, abstractmethod
from typing import TYPE_CHECKING, TypeVar

from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules.abstract import AbstractModule, options_config_schema
from dedoc_future.errors.config import ConfigError, UnavailableModuleError

if TYPE_CHECKING:
    from dedoc_future.configs.deploy_time import DeployConfig
    from dedoc_future.configs.runtime import RuntimeConfig

_DeployConfig = TypeVar("_DeployConfig", bound=ImmutableBaseModel)

logger = logging.getLogger(__name__)


class AutoModule(AbstractModule[ImmutableBaseModel, _DeployConfig], metaclass=ABCMeta):
    """
    A module that automatically picks one of several options at runtime based on the input data.

    All options configured in the deploy config are materialized;
    at runtime the first option that resolves (see :meth:`AbstractModule.resolve`) for the given data is executed,
    the other options and their subtrees are skipped.

    Unlike :class:`~dedoc_future.abstract.modules.task_module.TaskModule`, an auto module is not dispatched to a worker:
    the orchestrator resolves it on the main thread (see :meth:`resolve`), so it has no :meth:`~dedoc_future.abstract.modules.task_module.TaskModule.run`.

    The option subtrees must be pairwise disjoint (checked by the system config).
    """

    def __init__(self) -> None:
        super().__init__()
        self._options: dict[str, AbstractModule] | None = None

    @classmethod
    @abstractmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        """
        Available options: tuple of module types (order matters: the first resolved option wins).
        """
        ...

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        for option_type in cls.options():
            available = option_type.is_available(strict=strict)

            if available and not strict:
                return True

            if not available and strict:
                logger.warning(f"Submodule `{option_type.name}` of `{cls.name}` is unavailable")
                return False

        return True if strict else False

    @classmethod
    def deploy_schema(cls) -> type[_DeployConfig]:
        """
        Configure options - use them or not (default: all enabled).
        """
        return options_config_schema(cls, tuple(opt.name for opt in cls.options()))

    @classmethod
    def child_types(cls) -> tuple[type[AbstractModule], ...]:
        return cls.options()

    def runtime_schema(self) -> type[ImmutableBaseModel]:
        return ImmutableBaseModel

    def materialize(self, deploy_config: DeployConfig, *, strict: bool = False) -> Self:
        enabled_options: ImmutableBaseModel = getattr(deploy_config, self.name)
        self._options = {}
        for option_type in self.options():
            option_name = option_type.name
            if not getattr(enabled_options, option_name):
                continue
            if not option_type.is_available(strict):
                if strict:
                    raise UnavailableModuleError(f"Option `{option_name}` of `{self.name}` module is not available")
                logger.warning("Option `%s` of `%s` module is not available, skipping", option_name, self.name)
                continue
            option = option_type().materialize(deploy_config, strict=strict)
            option.set_blockers((self.instance_id,))
            self._options[option_name] = option

        if not self._options:
            raise ConfigError(f"No options available for `{self.name}` module")
        return self

    def children(self) -> dict[str, AbstractModule]:
        if not self._options:
            raise ValueError(f"Options are not materialized for `{self.name}` module")
        return self._options

    def resolve(self, document: TalismanDocument, params: RuntimeConfig) -> tuple[AbstractModule, ...]:
        """
        Pick the first option that resolves for the given data.
        """
        if not self._options:
            raise ValueError(f"Options are not materialized for `{self.name}` module")

        # in the declaration order
        for option in self.options():
            materialized_option = self._options.get(option.name)
            if materialized_option is None:
                continue

            if materialized_option.resolve(document, params=params):
                return (materialized_option,)

        return ()
