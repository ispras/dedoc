from __future__ import annotations

import logging
from abc import ABCMeta, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules.abstract import AbstractModule, options_config_schema
from dedoc_future.abstract.modules.merge import MergeModule
from dedoc_future.abstract.modules.split import SplitModule
from dedoc_future.errors.config import ConfigError, UnavailableModuleError

if TYPE_CHECKING:
    from dedoc_future.configs.deploy_time import DeployConfig
    from dedoc_future.configs.runtime import RuntimeConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModuleSpec:
    """
    Declaration of a composite module submodule.

    Attributes
    ----------
    module_type:
        the submodule module type.
    optional:
        whether the submodule can be disabled (deploy and runtime configs).
    blockers:
        names of sibling submodules that must finish before this one (the parent composite module always blocks its submodules as well).
    split:
        the name of the sibling split submodule whose subtasks this merge submodule closes (merge submodules only).
    """
    module_type: type[AbstractModule]
    optional: bool = False
    blockers: tuple[str, ...] = ()
    split: str | None = None


class CompositeModule(AbstractModule, metaclass=ABCMeta):
    """
    A module that composes a sequence of submodules with their internal dependencies.

    The composite module itself is not executed as a task: it acts as a gate (a pass-through node) -
    its submodules become ready after it is settled, which happens when its own blockers are done.

    Blockers for each submodule are declared by the names of its siblings (:attr:`ModuleSpec.blockers`);
    at materialization the composite module resolves the names to instance ids and sets them on the submodule instances.
    """

    def __init__(self) -> None:
        super().__init__()
        self._modules: dict[str, AbstractModule] | None = None

        # submodules which can be executed right away
        self._entry_children: tuple[ModuleSpec, ...] = ()

    @classmethod
    @abstractmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        """
        Declared submodules: tuple of :class:`ModuleSpec` (with defined order).
        """
        ...

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        for spec in cls.submodules():
            if not spec.module_type.is_available(strict=strict):
                if strict or not spec.optional:
                    logger.warning(f"Submodule `{spec.module_type.name}` of `{cls.name}` is unavailable")
                    return False
        return True

    @classmethod
    def deploy_schema(cls) -> type[ImmutableBaseModel]:
        """
        Configure optional submodules - use them or not (default: all enabled).
        """
        return options_config_schema(cls, tuple(spec.module_type.name for spec in cls.submodules() if spec.optional))

    @classmethod
    def child_types(cls) -> tuple[type[AbstractModule], ...]:
        return tuple(spec.module_type for spec in cls.submodules())

    def runtime_schema(self) -> type[ImmutableBaseModel]:
        """
        Configure optional submodules for the current run - use them or not (default: all disabled, enable explicitly).
        """
        all_optional_submodules = tuple(spec.module_type.name for spec in self.submodules() if spec.optional)
        available_submodules = tuple(submodule for submodule in all_optional_submodules if submodule in self.children())
        return options_config_schema(type(self), available_submodules, default=False)

    def materialize(self, deploy_config: DeployConfig, *, strict: bool = False) -> Self:
        enabled: ImmutableBaseModel = getattr(deploy_config, self.name)
        submodules: tuple[ModuleSpec, ...] = self.submodules()
        modules: dict[str, AbstractModule] = {}
        spec_dict: dict[str, ModuleSpec] = {}

        for spec in submodules:
            name = spec.module_type.name
            spec_dict[name] = spec

            if spec.optional and not getattr(enabled, name):
                continue
            if not spec.module_type.is_available(strict):
                if strict:
                    raise UnavailableModuleError(f"Submodule `{name}` of `{self.name}` module is not available")
                if not spec.optional:
                    raise ConfigError(f"Required submodule `{name}` of `{self.name}` module is not available")
                logger.warning("Optional submodule `%s` of `%s` module is not available, skipping", name, self.name)
                continue
            modules[name] = spec.module_type().materialize(deploy_config, strict=strict)

        if not modules:
            raise ConfigError(f"No submodules available for `{self.name}` module")

        # set the blockers declared by each submodule: the composite module itself plus the sibling dependencies
        for name, module in modules.items():
            spec = spec_dict[name]
            blocker_sibling_ids = []
            for sibling_name in spec.blockers:
                if sibling_name not in modules:
                    if spec_dict[sibling_name].optional and not strict:
                        continue
                    raise ConfigError(f"Submodule `{name}` of `{self.name}` module is blocked by unavailable submodule `{sibling_name}`")
                blocker_sibling_ids.append(modules[sibling_name].instance_id)

            if isinstance(module, MergeModule):
                split = _merge_split_of(spec, modules, name, self.name)
                module.set_split(split)
                if split.instance_id not in blocker_sibling_ids:
                    blocker_sibling_ids.append(split.instance_id)

            module.set_blockers((self.instance_id, *blocker_sibling_ids))

        self._modules = modules
        self._entry_children = tuple(spec_dict[name] for name, module in modules.items() if module.blockers == (self.instance_id,))
        return self

    def children(self) -> dict[str, AbstractModule]:
        if self._modules is None:
            raise ValueError(f"Submodules are not materialized for `{self.name}` module")
        return self._modules

    def resolve(self, document: TalismanDocument, params: RuntimeConfig) -> tuple[AbstractModule, ...]:
        """
        A composite module is applicable if all its non-optional entry submodules are applicable.
        """
        if self._modules is None:
            raise ValueError(f"Submodules are not materialized for `{self.name}` module")
        if not self._entry_children:
            raise ConfigError(f"Composite module `{self.name}` has no entry submodules")

        for spec in self._entry_children:
            if not self._modules[spec.module_type.name].resolve(document, params) and not spec.optional:
                return ()
        return (self,)


def _merge_split_of(spec: ModuleSpec, modules: dict[str, AbstractModule], module_name: str, parent_name: str) -> AbstractModule:
    """
    The split submodule a merge submodule closes (declared explicitly in ``spec.split``).
    """
    split_name = spec.split
    if split_name is None:
        raise ConfigError(f"Merge submodule `{module_name}` of `{parent_name}` module must declare the split submodule it closes (spec.split)")
    if split_name not in modules or not isinstance(modules[split_name], SplitModule):
        raise ConfigError(f"Merge submodule `{module_name}` of `{parent_name}` module must close a split submodule, found `{split_name}`")
    return modules[split_name]
