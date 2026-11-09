from __future__ import annotations

import logging

from networkx import DiGraph, is_directed_acyclic_graph

from dedoc_future.abstract.modules import AbstractModule
from dedoc_future.configs.deploy_time import CommonDeployConfig
from dedoc_future.configs.runtime import RuntimeConfig
from dedoc_future.configs.runtime_plan import RuntimePlan
from dedoc_future.errors.config import ConfigError, UnavailableModuleError
from dedoc_future.modules.registry import ModuleRegistry

logger = logging.getLogger(__name__)


class SystemConfig:

    def __init__(self, root_module: AbstractModule, modules: dict[str, AbstractModule], strict: bool = False) -> None:
        self._root_module = root_module
        self._modules = modules  # instance_id -> module
        self._strict = strict
        self._graph = self._build_graph()

    def _build_graph(self) -> DiGraph:
        graph = DiGraph()
        graph.add_nodes_from(self._modules.keys())

        for module_id, module in self._modules.items():
            for blocker in module.blockers:
                if blocker not in self._modules:
                    raise ConfigError(f"Module {module.name()}: blocker {blocker} not included in config")
                graph.add_edge(blocker, module_id)

        if not is_directed_acyclic_graph(graph):
            raise ConfigError("Modules graph has cycles")

        return graph

    def get_module(self, instance_id: str) -> AbstractModule:
        return self._modules[instance_id]

    @classmethod
    def from_declarative_config(
            cls,
            deploy_config: CommonDeployConfig,
            registry: ModuleRegistry,
            *,
            strict: bool = False
    ) -> SystemConfig:
        root_name = deploy_config.root_module
        root_type = registry.get(root_name)
        if root_type is None or not root_type.is_available(strict=strict):
            raise UnavailableModuleError(f"Root module {root_name} is not available")

        modules: dict[str, AbstractModule] = {}
        root_module = root_type().materialize(deploy_config)
        modules_to_process = [root_module]

        while len(modules_to_process) > 0:
            module = modules_to_process.pop()
            modules[module.instance_id] = module
            modules_to_process.extend(module.children().values())

        return cls(root_module=root_module, modules=modules, strict=strict)

    def bind(self, runtime_config: RuntimeConfig) -> RuntimePlan:
        # resolve enums and optional modules
        active_module_ids = set()
        for module_id, module in self._modules.values():
            module_config = runtime_config.get_for(module)
            active_module_ids.update(module.resolve_static(module_config))  # TODO remove optional and composite modules from blockers

        # check active blockers
        for module_id in active_module_ids:
            module = self._modules[module_id]
            for blocker in (module.blockers or ()):
                if blocker not in active_module_ids:
                    raise ConfigError(f"Module {module.name()}: blocker `{blocker}` disabled")

        subgraph = self._graph.subgraph(active_module_ids).copy()
        if not is_directed_acyclic_graph(subgraph):
            raise ConfigError("Module graph contains a cycle")

        return RuntimePlan(
            graph=subgraph,
            modules={module_id: module for module_id, module in self._modules.items() if module_id in active_module_ids},
            runtime_config=runtime_config,
        )
