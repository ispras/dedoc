"""
The command line interface: print the config schemas generated for the processing system.
The schemas are generated for the default module registry (all pipeline module types) and the chosen root module.
"""
from __future__ import annotations

import argparse
import json
import sys
from enum import Enum
from typing import Any

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules import AbstractModule
from dedoc_future.configs.deploy_time import DeployConfig
from dedoc_future.configs.runtime import RuntimeConfig
from dedoc_future.errors.config import ConfigError
from dedoc_future.modules import default_registry
from dedoc_future.modules.registry import ModuleRegistry

#: the root module of the default pipeline
DEFAULT_ROOT = "document_parser"


class OutputFormat(str, Enum):
    """
    The format of the printed config schema.
    """
    JSON = "json"  # the pydantic JSON schema of the generated config type
    TEMPLATE = "template"  # a declarative config pre-filled with the module defaults


def deploy_config_type(registry: ModuleRegistry, root_name: str) -> type[DeployConfig]:
    """
    The deploy config type generated for the system (all module types reachable from the root).
    """
    return DeployConfig.for_modules(root_name, registry.reachable_types(root_name))


def runtime_config_type(registry: ModuleRegistry, root_name: str) -> type[RuntimeConfig]:
    """
    The runtime config type generated for the system (the modules materialized from the default deploy config).
    """
    return RuntimeConfig.for_modules(_runtime_modules(registry, root_name))


def _runtime_modules(registry: ModuleRegistry, root_name: str) -> tuple[AbstractModule, ...]:
    """
    The modules of the system, one per name: the root materialized from the default deploy config and all the modules below it.
    """
    deploy_config = DeployConfig.from_declarative(root_name, registry.reachable_types(root_name))
    root = registry.get(root_name)().materialize(deploy_config)

    by_name: dict[str, AbstractModule] = {}
    seen: set[str] = set()
    stack = [root]
    while stack:
        module = stack.pop()
        by_name.setdefault(module.name, module)
        if module.instance_id not in seen:
            seen.add(module.instance_id)
            stack.extend(module.children().values())
    return tuple(by_name.values())


def _schema_or_template(config_type: type[ImmutableBaseModel], kind: str, root_name: str, fmt: OutputFormat) -> dict[str, Any]:
    if fmt is OutputFormat.JSON:
        return config_type.model_json_schema()
    if kind == deploy_config_type:
        # the declarative config filled with the module defaults
        return config_type.model_validate({"root_module": root_name}).model_dump()
    return config_type().model_dump(by_alias=True)  # by alias: the global parameters section is named `global`, as in the from_global input


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dedoc_future",
        description="Print the deploy/runtime config schemas generated for the processing system (the default module registry).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for command, action, description in (
        ("deploy-schema", deploy_config_type, "The deploy config schema: one section per module type reachable from the root"),
        ("runtime-schema", runtime_config_type, "The runtime config schema: one section per materialized module (the default deploy config)"),
    ):
        sub = subparsers.add_parser(command, help=description, description=description)
        sub.set_defaults(action=action)
        sub.add_argument("--root", default=DEFAULT_ROOT, help=f"name of the root module (default: `{DEFAULT_ROOT}`)")
        sub.add_argument(
            "--format",
            dest="fmt",
            choices=[fmt.value for fmt in OutputFormat],
            default=OutputFormat.JSON.value,
            help=f"`{OutputFormat.JSON}`: the pydantic JSON schema; `{OutputFormat.TEMPLATE}`: a declarative config pre-filled with the module defaults",
        )

    args = parser.parse_args(argv)
    try:
        config_type = args.action(default_registry(), args.root)
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)  # noqa: T201
        return 1

    print(json.dumps(_schema_or_template(config_type, args.action, args.root, OutputFormat(args.fmt)), indent=2, ensure_ascii=False))  # noqa: T201
    return 0
