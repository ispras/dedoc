"""
The deploy-time configuration of the document processing system.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

from networkx import DiGraph, find_cycle, is_directed_acyclic_graph

from dedoc_future.abstract.modules import AbstractModule, AutoModule, CompositeModule, MergeModule, ModuleId, SplitModule
from dedoc_future.configs.deploy_time import DeployConfig
from dedoc_future.configs.runtime import RuntimeConfig
from dedoc_future.errors.config import ConfigError, UnavailableModuleError
from dedoc_future.execution import DocumentState
from dedoc_future.execution.runtime_plan import RuntimePlan
from dedoc_future.modules.registry import ModuleRegistry

logger = logging.getLogger(__name__)


class SystemConfig:
    """
    Deploy-time configuration of the document processing system.

    Built by :meth:`build` from a module registry and a root module name:
    it generates and validates the deploy config for the whole system (schemas of all reachable modules),
    materializes the module tree from it and stores the materialized modules with the module dependency graph.
    The static processing map of the graph is precomputed at the same time.

    A concrete execution plan for a document run is obtained by :meth:`bind`, which builds a
    :class:`~dedoc_future.execution.runtime_plan.RuntimePlan` - the dynamic plan that keeps the processing
    state and resolves the run on the fly (which modules run for the given data is decided during the run).
    """

    def __init__(
        self,
        *,
        modules: Mapping[ModuleId, AbstractModule],
        graph: DiGraph,
        deploy_config: DeployConfig,
        runtime_config_type: type[RuntimeConfig],
    ) -> None:
        """
        :param modules: the materialized modules, by instance id.
        :param graph: the module dependency graph (an edge ``a -> b`` means ``a`` must finish before ``b``).
        :param deploy_config: the validated declarative deploy config.
        :param runtime_config_type: the runtime config class generated for the system.
        """
        self._modules: dict[ModuleId, AbstractModule] = dict(modules)
        self._deploy_config = deploy_config
        self._runtime_config_type = runtime_config_type

        self._module2split, self._split2modules = _processing_contexts(self._modules, graph)
        self._skip_subtrees = _skip_subtrees(self._modules)  # the subtree of every skippable module: what is skipped with it

    @property
    def deploy_config(self) -> DeployConfig:
        return self._deploy_config

    # ---- construction ----

    @classmethod
    def build(cls, registry: ModuleRegistry, root_name: str, deploy_params: Mapping[str, Any] | None = None, *, strict: bool = False) -> SystemConfig:
        """
        Build the system config: generate the deploy config from the module types and materialize the module tree.

        :param registry: available module types.
        :param root_name: name of the root module.
        :param deploy_params: declarative deploy config (a flat dict with a key per module name); missing parts are filled with the module defaults.
        :param strict: availability check mode, see :meth:`AbstractModule.is_available` - in strict mode every module of the system
            must be available, in non-strict mode the required ones (an unavailable optional module is dropped at materialization).
        """
        root_type = registry.get(root_name)
        if not root_type.is_available(strict):
            raise UnavailableModuleError(f"Root module `{root_name}` is not available")

        deploy_config = DeployConfig.from_declarative(root_name, registry.reachable_types(root_name), deploy_params)

        root = root_type().materialize(deploy_config, strict=strict)
        root.set_blockers(())

        modules: dict[ModuleId, AbstractModule] = {}
        name2module: dict[str, AbstractModule] = {}
        stack = [root]
        while stack:
            module = stack.pop()
            if module.name not in name2module:
                name2module[module.name] = module

            if module.instance_id not in modules:
                modules[module.instance_id] = module
                stack.extend(module.children().values())

        graph = DiGraph()
        graph.add_nodes_from(modules)
        for module in modules.values():
            for blocker in module.blockers:
                graph.add_edge(blocker, module.instance_id)

        if not is_directed_acyclic_graph(graph):
            raise ConfigError(f"Modules graph has a cycle: {find_cycle(graph)}")

        runtime_config_type = RuntimeConfig.for_modules(tuple(name2module.values()))
        return cls(modules=modules, graph=graph, deploy_config=deploy_config, runtime_config_type=runtime_config_type)

    # ---- binding ----

    def bind(
        self,
        document: DocumentState,
        runtime_params: Mapping[str, Any] | RuntimeConfig,
        *,
        strict_run: bool = True,
        max_concurrent_sublanes: int | None = None,
    ) -> RuntimePlan:
        """
        Build the dynamic execution plan for a document run.

        The plan covers the whole system graph; which modules actually run for the given data is
        resolved during the run (by the plan, driven by the orchestrator).

        :param document: the document being processed.
        :param runtime_params: a two-level dict of runtime parameters (see :meth:`RuntimeConfig.from_global`) or an instance of the runtime config.
        :param strict_run: the run failure policy - a required module that does not resolve for the
            given data aborts the run (``strict_run=True``, the default) or is skipped (``strict_run=False``).
        :param max_concurrent_sublanes: the maximum number of sublanes processed at the same time
            (``None`` - no limit); it bounds the memory of the run: the sublanes outside the limit
            wait for their turn, so their blobs are not created yet.
        """
        if isinstance(runtime_params, Mapping):
            runtime_config = self._runtime_config_type.from_global(runtime_params)
        elif isinstance(runtime_params, self._runtime_config_type):
            runtime_config = runtime_params
        else:
            raise TypeError(f"Runtime_params should be a dict or an instance of {self._runtime_config_type.__name__}, got {type(runtime_params).__name__}")

        return RuntimePlan(
            document=document,
            modules=self._modules,
            module2split=self._module2split,
            split2modules=self._split2modules,
            skip_subtrees=self._skip_subtrees,
            runtime_config=runtime_config,
            strict_run=strict_run,
            max_concurrent_sublanes=max_concurrent_sublanes,
        )


def _closed_by(modules: Mapping[ModuleId, AbstractModule]) -> dict[ModuleId, ModuleId]:
    """
    The split -> merge pairing (declared in the parent composite specs):
    every merge closes a split that is part of the system, a split is closed by at most one merge.
    """
    closed_by: dict[ModuleId, ModuleId] = {}
    for iid, module in modules.items():
        if not isinstance(module, MergeModule):
            continue
        split = module.split
        if split.instance_id not in modules:
            raise ConfigError(f"Merge module `{module.name}` split module is not part of the system")
        if split.instance_id in closed_by:
            raise ConfigError(f"Split module `{modules[split.instance_id].name}` is closed by several merge modules")
        closed_by[split.instance_id] = iid
    return closed_by


def _lanes(graph: DiGraph, modules: Mapping[ModuleId, AbstractModule]) -> dict[ModuleId, set[ModuleId]]:
    """
    For each split: the modules of its lanes - reachable from the split without passing through
    the merge the split is paired with (a split without a merge has no boundary).
    """
    closed_by = _closed_by(modules)
    lanes: dict[ModuleId, set[ModuleId]] = {}
    for split_iid, module in modules.items():
        if not isinstance(module, SplitModule):
            continue
        boundary = closed_by.get(split_iid)
        seen: set[ModuleId] = set()
        stack = list(graph.successors(split_iid))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            if current != boundary:
                stack.extend(graph.successors(current))
        lanes[split_iid] = seen
    return lanes


def _innermost_split(iid: ModuleId, modules: Mapping[ModuleId, AbstractModule], lanes: Mapping[ModuleId, set[ModuleId]]) -> ModuleId | None:
    """
    The innermost split whose lanes contain the module (``None`` - the root context).
    The deepest lane wins: a candidate is dominated when another candidate lies in its lanes.
    """
    candidates = [s for s in lanes if iid in lanes[s]]
    innermost = [s for s in candidates if not any(other in lanes[s] for other in candidates if other != s)]
    if len(innermost) > 1:
        names = [modules[s].name for s in innermost]
        raise ConfigError(f"Module `{modules[iid].name}` is in the lanes of several splits: {names}")
    return innermost[0] if innermost else None


def _check_blocker_contexts(modules: Mapping[ModuleId, AbstractModule], graph: DiGraph, module2split: Mapping[ModuleId, ModuleId | None]) -> None:
    """
    Validate that every blocker runs in the context of its dependent or in a context above it
    (the root context is above all). A blocker from another context would never be settled
    in the context of its dependent, so the pairing is rejected.
    """
    for blocker_iid, dependent_iid in graph.edges:
        context = module2split[dependent_iid]
        blocker_context = module2split[blocker_iid]
        while context is not None and context != blocker_context:
            context = module2split[context]
        if context != blocker_context:
            raise ConfigError(f"Module `{modules[dependent_iid].name}` is blocked by `{modules[blocker_iid].name}` from a different processing context")


def _processing_contexts(
    modules: Mapping[ModuleId, AbstractModule], graph: DiGraph
) -> tuple[dict[ModuleId, ModuleId | None], dict[ModuleId | None, tuple[ModuleId, ...]]]:
    """
    The static processing map: the processing context of every module (the split whose subtasks it runs in,
    ``None`` - once for the whole document) and the modules of every context, in declaration order.

    Validates the split/merge pairing (every merge closes a split that is part of the system, a split is closed by at most one merge),
    the lanes (a module is in the lanes of at most one split, the innermost wins) and
    the blocker contexts (a blocker runs in the context of its dependent or in a context above it).
    """
    lanes = _lanes(graph, modules)

    module2split: dict[ModuleId, ModuleId | None] = {}
    for iid, module in modules.items():
        if not isinstance(module, MergeModule):
            module2split[iid] = _innermost_split(iid, modules, lanes)
    for iid, module in modules.items():
        if isinstance(module, MergeModule):
            module2split[iid] = module2split[module.split.instance_id]

    _check_blocker_contexts(modules, graph, module2split)

    split2modules: dict[ModuleId | None, list[ModuleId]] = {}
    for iid, split in module2split.items():
        split2modules.setdefault(split, []).append(iid)
    return module2split, {split: tuple(module_ids) for split, module_ids in split2modules.items()}


def _skip_subtrees(modules: Mapping[ModuleId, AbstractModule]) -> dict[ModuleId, frozenset[ModuleId]]:
    """
    The subtree of every skippable module (the module itself and all its descendants):
    what gets skipped together with the module when its branch is skipped during a run.
    A module that is not a key of the mapping is never skipped as a branch: in a strict run its inapplicability aborts the run instead.

    The skippable modules are the optional submodules of composite modules, the options (branches) of
    auto/choose modules - an auto module runs one of its options and skips the rest - and everything below them.
    """
    optional: set[ModuleId] = set()
    for module in modules.values():
        if isinstance(module, CompositeModule):
            specs = {spec.module_type.name: spec for spec in module.submodules()}
            for name, child in module.children().items():
                if specs[name].optional:
                    optional.add(child.instance_id)
        elif isinstance(module, AutoModule) and len(module.children()) > 1:
            optional.update(child.instance_id for child in module.children().values())

    def closure(iid: ModuleId) -> frozenset[ModuleId]:
        subtree: set[ModuleId] = {iid}
        stack = [iid]
        while stack:
            for child in modules[stack.pop()].children().values():
                if child.instance_id not in subtree:
                    subtree.add(child.instance_id)
                    stack.append(child.instance_id)
        return frozenset(subtree)

    skippable: set[ModuleId] = set()
    stack = list(optional)
    while stack:
        current = stack.pop()
        if current not in skippable:
            skippable.add(current)
            stack.extend(child.instance_id for child in modules[current].children().values())

    return {iid: closure(iid) for iid in skippable}
