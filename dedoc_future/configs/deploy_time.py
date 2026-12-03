from __future__ import annotations

from typing import Any, Mapping

from pydantic import ConfigDict, Field, create_model

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules import AbstractModule


class DeployConfig(ImmutableBaseModel):
    """
    Declarative deploy-time configuration of the processing system.

    Two operations are supported:

    1. Generate the schema automatically.
    2. Validate the input against the generated schema.
    """
    root_module: str

    @classmethod
    def for_modules(cls, root_name: str, module_types: tuple[type[AbstractModule], ...]) -> type[DeployConfig]:
        """
        Generate the deploy config class for a system.

        :param root_name: name of the root module.
        :param module_types: module types.
        """
        fields = {}
        for module_type in module_types:
            schema = module_type.deploy_schema()
            fields[module_type.name] = (schema, Field(default_factory=schema))
        return create_model(f"{cls.__name__}_{root_name}", __base__=cls, __config__=ConfigDict(extra="forbid"), root_module=(str, root_name), **fields)

    @classmethod
    def from_declarative(cls, root_name: str, module_types: tuple[type[AbstractModule], ...], data: Mapping[str, Any] | None = None) -> DeployConfig:
        """
        Generate the schema for the modules and validate the declarative config against it (filling in defaults).
        """
        config_type = cls.for_modules(root_name, module_types)
        return config_type.model_validate({**dict(data or {}), "root_module": root_name})
