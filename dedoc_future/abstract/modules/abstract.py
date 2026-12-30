from __future__ import annotations

import uuid
from abc import ABCMeta, abstractmethod
from typing import ClassVar, Generic, Sequence, TYPE_CHECKING, TypeVar

from pydantic import ConfigDict, Field, create_model
from tdm import TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.errors.config import ConfigError

if TYPE_CHECKING:
    from dedoc_future.configs.deploy_time import DeployConfig
    from dedoc_future.configs.runtime import RuntimeConfig


def options_config_schema(cls: type[AbstractModule], names: Sequence[str], default: bool = True) -> type[ImmutableBaseModel]:
    """
    A config schema with a single boolean field per given name (unknown fields are rejected).

    Used for the deploy/runtime schemas of modules with boolean options:
        - composite modules (optional submodules)
        - auto/choose modules (options).
    """
    for name in names:
        if not name.isidentifier():
            raise ConfigError(f"Option name `{name}` of `{cls.name}` module must be a valid python identifier")
    model = create_model(
        f"{cls.__name__}OptionsConfig",
        __base__=ImmutableBaseModel,
        __config__=ConfigDict(extra="forbid"),
        **{name: (bool, Field(default=default, description=f"Use the `{name}` option")) for name in names},
    )
    return model


_Config = TypeVar("_Config", bound=ImmutableBaseModel)
_DeployConfig = TypeVar("_DeployConfig", bound=ImmutableBaseModel)

ModuleId = str


class AbstractModule(Generic[_Config, _DeployConfig], metaclass=ABCMeta):
    """
    Base class for all pipeline modules.

    A module is a declarative logical building block of the document processing pipeline:

        - it is named (the name is used in declarative configs and the module registry);
        - it knows its deploy/runtime config schemas;
        - it can be materialized from a deploy config;
        - it stores its blockers (the modules that must finish before it can run);

    The blockers are set by the module's parent:

        - a top-level root module has no blockers;
        - a composite module sets blockers for its submodules (from its :meth:`submodules` declaration);
        - an auto/choose module sets blockers for its options.

    Module kinds (see ``dedoc_future.abstract.modules``):

        - :class:`SimpleModule` - a wrapper over a single processor.
        - :class:`CompositeModule` - a named sequence of submodules with their internal dependencies.
        - :class:`AutoModule` - picks one of several options at runtime based on the input data.
        - :class:`ChooseModule` - picks one of several options at runtime based on runtime parameters.
        - :class:`SplitModule` - splits the task into subtasks for parts of the data (e.g. pages).
        - :class:`MergeModule` - merges the per-subtask documents of a split module into the parent document (when all the subtasks are finished).
    """

    #: unique module name, used in declarative configs (must be a valid python identifier)
    name: ClassVar[str] = ""
    #: short human-readable description, useful when composing declarative configs
    description: ClassVar[str] = ""

    def __init__(self) -> None:
        self._blockers: tuple[str, ...] | None = None
        self._uuid = uuid.uuid4()

    @property
    def instance_id(self) -> ModuleId:
        """
        Unique identifier of this module instance.
        """
        return f"{self.name}_{self._uuid}"

    def set_blockers(self, blockers: tuple[str, ...]) -> None:
        """
        Set instance ids of the modules that must be finished before this one can run.
        """
        if self._blockers is not None:
            raise RuntimeError(f"Blockers are already set for `{self.name}` module")
        self._blockers = blockers

    @property
    def blockers(self) -> tuple[str, ...]:
        if self._blockers is None:
            raise RuntimeError(f"Blockers are not set for `{self.name}` module")
        return self._blockers

    # ---- deploy time ----

    @classmethod
    def is_available(cls, strict: bool) -> bool:
        """
        Whether the module can be used in the current environment.

        :param strict: in strict mode all optional dependencies are required, in non-strict mode only the mandatory ones.
        """
        return True

    @classmethod
    @abstractmethod
    def deploy_schema(cls) -> type[_DeployConfig]:
        """
        Pydantic schema of the module deploy config (a declarative deploy-time settings).
        """
        ...

    @classmethod
    @abstractmethod
    def child_types(cls) -> tuple[type[AbstractModule], ...]:
        ...

    @abstractmethod
    def materialize(self, deploy_config: DeployConfig, *, strict: bool = False) -> Self:
        """
        Build the internal module structure recursively from the deploy config and set blockers for child modules.

        :param deploy_config: the whole system deploy config, the module takes its part by name.
        :param strict: availability check mode, see :meth:`is_available`.
        """
        ...

    # ---- runtime ----

    @abstractmethod
    def runtime_schema(self) -> type[_Config]:
        """
        Pydantic schema of the module runtime config (per-document processing parameters).
        """
        ...

    @abstractmethod
    def children(self) -> dict[str, AbstractModule]:
        """
        Materialized child modules (submodules/options) keyed by name.
        """
        ...

    @abstractmethod
    def resolve(self, document: TalismanDocument, params: RuntimeConfig) -> tuple[AbstractModule, ...]:
        """
        Decide, based on the current document fragment and runtime parameters, which modules (this one or its children) should run for the given data.

        Resolved on the main thread (never sent to a worker), so the module gets the whole system runtime config; a module takes its own part with
        :meth:`~dedoc_future.configs.runtime.RuntimeConfig.for_module`.

        :param document: the fragment of the shared document the module's processing context operates on;
            a module that needs a container builds one from the fragment itself.
        :param params: the whole system runtime config.
        :return: modules to run; an empty tuple means the module (and its branch) is skipped.
        """
        ...
