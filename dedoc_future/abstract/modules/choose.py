from __future__ import annotations

from abc import ABCMeta
from typing import ClassVar, Literal, TYPE_CHECKING

from pydantic import ConfigDict, create_model
from tdm import TalismanDocument

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules.abstract import AbstractModule
from dedoc_future.abstract.modules.auto import AutoModule
from dedoc_future.errors import ConfigError

if TYPE_CHECKING:
    from dedoc_future.configs.runtime import RuntimeConfig


class ChooseModule(AutoModule, metaclass=ABCMeta):
    """
    An abstract module that picks one of several options based on runtime parameters.

    Unlike :class:`AutoModule`, the option is selected explicitly by the user (a ``type`` field of the module runtime config, see :meth:`runtime_schema`),
    so the choice is validated when the runtime config is built.

    A concrete choose module declares its options (and optionally the :attr:`default_option`);
    :meth:`resolve` reads the chosen option from the runtime parameters and resolves it
    (the selection itself must not depend on the data - that is the :class:`AutoModule` role).
    """

    #: option used when the runtime parameter is not set; defaults to the first declared option
    default_option: ClassVar[str | None] = None

    def runtime_schema(self) -> type[ImmutableBaseModel]:
        # the materialized options: options disabled at deploy time are not a valid choice
        options = tuple(option_type.name for option_type in self.options() if option_type.name in self.children())
        default_name = self.default_option if self.default_option in options else options[0]
        return create_model(
            f"{type(self).__name__}RuntimeConfig",
            __base__=ImmutableBaseModel,
            __config__=ConfigDict(extra="forbid"),
            type=(Literal[options], default_name),
        )

    def resolve(self, document: TalismanDocument, params: RuntimeConfig) -> tuple[AbstractModule, ...]:
        module_config = params.for_module(self.name)
        chosen_option_name = getattr(module_config, "type", None)
        if chosen_option_name is None:
            raise ConfigError(f"No option is set for the `{self.name}` module")

        chosen_option: AbstractModule | None = self.children().get(chosen_option_name)
        if chosen_option is None:
            raise ConfigError(f"Chosen option `{chosen_option_name}` is not materialized for the `{self.name}` module")

        if chosen_option.resolve(document, params):
            return (chosen_option,)

        return ()
