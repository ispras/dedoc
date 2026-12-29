"""
The dynamic execution plan of a single document run.
"""
from __future__ import annotations

from typing import Mapping, Sequence, TYPE_CHECKING

from tdm import TalismanDocument
from tdm.abstract.datamodel import AbstractNode

from dedoc_future.abstract import TaskStatus
from dedoc_future.abstract.modules import AbstractModule, AutoModule, CompositeModule, MergeModule, ModuleId, SplitModule, TaskModule
from dedoc_future.errors.config import ConfigError
from dedoc_future.execution.context_tree import ContextId, ContextNode, ContextTree
from dedoc_future.execution.document_state import DocumentState
from dedoc_future.execution.task import Task

if TYPE_CHECKING:
    from dedoc_future.configs.runtime import RuntimeConfig

#: instance statuses that need no further action
SETTLED = (TaskStatus.DONE, TaskStatus.SKIPPED)

ContextItemId = tuple[ContextId, ModuleId]


class RuntimePlan:
    """
    The dynamic execution plan of a single document run: it keeps the current processing state
    (which module instances are done, in flight or skipped, and the sublanes opened by the splits)
    and resolves the run on the fly.
    """

    def __init__(
        self,
        *,
        document: DocumentState,
        modules: Mapping[ModuleId, AbstractModule],
        module2split: Mapping[ModuleId, ModuleId | None],
        split2modules: Mapping[ModuleId | None, Sequence[ModuleId]],
        skip_subtrees: Mapping[ModuleId, frozenset[ModuleId]],
        runtime_config: RuntimeConfig,
        strict_run: bool = True,
        max_concurrent_sublanes: int | None = None,
    ) -> None:
        """
        :param document: the document being processed.
        :param modules: the materialized modules, by instance id.
        :param module2split: the processing context of every module: the split whose subtasks it runs in (``None`` - once for the whole document).
        :param split2modules: the modules of every processing context, in declaration order.
        :param skip_subtrees: the subtree of every skippable module (itself and its descendants): what gets skipped with it when its branch is skipped.
        :param runtime_config: the run's runtime config.
        :param strict_run: the run failure policy: a required module that does not resolve for the data aborts the run (the default) or is skipped.
        :param max_concurrent_sublanes: the maximum number of sublanes processed at the same time (``None`` - no limit):
            the sublanes outside the limit wait for their turn, so their blobs are not created yet and the memory of the run is bounded by it.
        """
        self.runtime_config: RuntimeConfig = runtime_config
        self.strict_run: bool = strict_run
        self._max_concurrent_sublanes: int | None = max_concurrent_sublanes

        self._modules: Mapping[ModuleId, AbstractModule] = modules
        self._skip_subtrees: Mapping[ModuleId, frozenset[ModuleId]] = skip_subtrees
        self._specs = _RuntimeModuleSpecs(document, module2split, split2modules, skip_subtrees)

    # ---- the run driver ----

    @property
    def complete(self) -> bool:
        """
        Whether every module instance of the run is settled (done or skipped).
        """
        return self._specs.complete()

    @property
    def result(self) -> TalismanDocument:
        return self._specs.context_document(ContextTree.root()).doc

    def ready(self) -> tuple[Task, ...]:
        """
        Settle the ready pass-through (composite) and auto/choose modules against the current per-context
        document states and return the tasks that are ready to launch (marked in flight).

        Only the tasks of the admitted contexts are returned (see :meth:`_RuntimeModuleSpecs.admit_sublanes`):
        the sublanes outside the run's sublane limit wait for their turn, so their blobs are not created yet.
        """
        self._specs.admit_sublanes(self._max_concurrent_sublanes)
        tasks: list[Task] = []
        progress = True
        while progress:
            progress = False
            for ctx_id, module_id in self._specs.instances():
                if not self._specs.is_admitted(ctx_id):
                    continue
                if self._specs.status(ctx_id, module_id) is not None:
                    continue
                if self._specs.is_skipped(ctx_id, module_id) or self._specs.is_disabled(ctx_id, module_id):
                    self._specs.mark(ctx_id, module_id, TaskStatus.SKIPPED)
                    progress = True
                elif self._ready(ctx_id, module_id):
                    if (task := self._advance(ctx_id, module_id)) is not None:
                        tasks.append(task)
                    progress = True
        return tuple(tasks)

    def on_result(self, task: Task, result: TalismanDocument | tuple[TalismanDocument, ...]) -> tuple[list[AbstractNode], list[AbstractNode]]:
        """
        Feed the result of a finished task back into the plan: a split result opens the sublane contexts for its subtasks.

        :return: the ``(added, removed)`` nodes the result applied to the document state (an empty delta for a split).
        """
        ctx_id, module_id = task.context_id, task.module.instance_id
        if isinstance(task.module, SplitModule):
            result: tuple[TalismanDocument, ...]
            self._specs.open_sublanes(ctx_id, module_id, result)
            delta: tuple[list[AbstractNode], list[AbstractNode]] = ([], [])
        elif isinstance(task.module, MergeModule):
            result: TalismanDocument
            # the merge owns exactly the nodes of its subtasks (captured at dispatch, when the sublanes are settled):
            # it may update them, must not drop any of them, and never removes the context nodes the subtasks do not own
            subtask_docs: tuple[TalismanDocument, ...] = task.data
            scope = frozenset(node_id for subtask_doc in subtask_docs for node_id in subtask_doc.id2node)
            state = self._specs.context_document(ctx_id)
            delta = state.apply(state.doc, scope, result, merge=True)
        else:
            delta = self._specs.context_document(ctx_id).apply(task.data, frozenset(task.data.id2node), result)

        self._specs.mark(ctx_id, module_id, TaskStatus.DONE)
        return delta

    # ---- settling ----

    def _advance(self, ctx_id: ContextId, module_id: ModuleId) -> Task | None:
        """
        Settle the module instance: dispatch the task (the returned one) or settle it in place.
        """
        module = self._modules[module_id]

        if isinstance(module, MergeModule):
            return self._run_merge(ctx_id, module_id, module)
        elif isinstance(module, AutoModule):  # auto and choose: pick the option to run
            self._settle_auto(ctx_id, module_id, module)
        elif isinstance(module, CompositeModule):
            self._settle_composite(ctx_id, module_id, module)
        elif isinstance(module, TaskModule):
            return self._run_task(ctx_id, module_id, module)
        else:
            raise RuntimeError(f"Unknown module type: {module.__class__.__name__}")
        return None

    def _settle_composite(self, ctx_id: ContextId, module_id: ModuleId, module: CompositeModule) -> None:
        """
        A pass-through module settles when ready; an inapplicable gate is skipped or aborts the run.
        The runtime flags of its optional submodules are read here (the composites settle before their submodules).
        """
        # only the materialized optional submodules have a flag in the runtime schema: the non-materialized ones are skipped anyway
        module_config = self.runtime_config.for_module(module.name)
        disabled_ids = frozenset(
            module.children()[spec.module_type.name].instance_id
            for spec in module.submodules()
            if spec.optional and spec.module_type.name in module.children() and not getattr(module_config, spec.module_type.name, False)
        )
        if disabled_ids:
            self._specs.mark_disabled(ctx_id, disabled_ids)

        if not module.resolve(self._specs.context_document(ctx_id).doc, self.runtime_config):
            self._settle_inapplicable(ctx_id, module_id, module)
            return
        self._specs.mark(ctx_id, module_id, TaskStatus.DONE)

    def _settle_auto(self, ctx_id: ContextId, module_id: ModuleId, module: AutoModule) -> None:
        """
        Resolve the auto/choose module: run the picked option, skip the rest of its options.
        """
        resolved = module.resolve(self._specs.context_document(ctx_id).doc, self.runtime_config)
        if not resolved:
            self._settle_inapplicable(ctx_id, module_id, module)
            return
        self._specs.mark(ctx_id, module_id, TaskStatus.DONE)
        for option in module.children().values():
            if option is not resolved[0]:
                self._specs.skip_subtree(ctx_id, option.instance_id)

    def _settle_inapplicable(self, ctx_id: ContextId, module_id: ModuleId, module: AbstractModule) -> None:
        """
        A module that does not resolve for the data: abort the run (a module that is not skippable,
        in a strict run) or skip it and its subtree (a skippable module, or any module in a non-strict run).
        """
        if self.strict_run and module_id not in self._skip_subtrees:
            raise ConfigError(f"Module `{module.name}` is not applicable to the document")
        self._specs.skip_subtree(ctx_id, module_id)

    def _run_task(self, ctx_id: ContextId, module_id: ModuleId, module: TaskModule) -> Task | None:
        """
        Dispatch the task module: build the task to launch, or skip the module when it does not resolve.
        The context's state document is the fragment the context operates on (the whole document
        for the root context, the sublane document for a sublane).
        """
        fragment = self._specs.context_document(ctx_id).doc
        if not module.resolve(fragment, self.runtime_config):
            self._settle_inapplicable(ctx_id, module_id, module)
            return None

        # the module's own runtime config - what the task receives instead of the whole system config
        params = self.runtime_config.for_module(module.name)
        data = module.container_spec().build(fragment)

        self._specs.mark(ctx_id, module_id, TaskStatus.DISPATCHED)
        return Task(module=module, data=data, params=params, context_id=ctx_id)

    def _run_merge(self, ctx_id: ContextId, module_id: ModuleId, module: MergeModule) -> Task | None:
        """
        Dispatch the merge task: the sublane documents of the split the merge closes, in subtask order,
        or skip the module when it does not resolve.
        """
        if not module.resolve(self._specs.context_document(ctx_id).doc, self.runtime_config):
            self._settle_inapplicable(ctx_id, module_id, module)
            return None

        # the module's own runtime config - what the task receives instead of the whole system config
        params = self.runtime_config.for_module(module.name)
        data = tuple(self._specs.context_document(sublane).doc for sublane in self._specs.sublanes_of(ctx_id, module.split.instance_id))

        self._specs.mark(ctx_id, module_id, TaskStatus.DISPATCHED)
        return Task(module=module, data=data, params=params, context_id=ctx_id)

    # ---- readiness ----

    def _ready(self, ctx_id: ContextId, module_id: ModuleId) -> bool:
        """
        Whether the module instance can be settled or dispatched now.
        """
        module = self._modules[module_id]

        for blocker in module.blockers:
            if self._specs.status(self._specs.blocker_context(ctx_id, blocker), blocker) not in SETTLED:
                return False

        if isinstance(module, MergeModule):
            # the join point: ready when all the sublanes of the split the merge closes are settled
            return all(self._specs.ctx_settled(sublane) for sublane in self._specs.sublanes_of(ctx_id, module.split.instance_id))
        return True


class _RuntimeModuleSpecs:
    """
    The state of the module instances of a run: the processing contexts of the run (:class:`ContextTree`),
    the status of every instance (:class:`_RuntimeModuleSpec`), the modules of every context,
    the skip marks and the runtime-disabled optional submodules that propagate down the context lineage.
    """

    def __init__(
        self,
        document: DocumentState,
        module2split: Mapping[ModuleId, ModuleId | None],
        split2modules: Mapping[ModuleId | None, Sequence[ModuleId]],
        skip_subtrees: Mapping[ModuleId, frozenset[ModuleId]],
    ) -> None:
        self._contexts = ContextTree(document=document)  # the tree of the run's processing contexts
        self._module2split: Mapping[ModuleId, ModuleId | None] = module2split  # the processing context of every module
        self._split2modules = {split: tuple(module_ids) for split, module_ids in split2modules.items()}  # the modules of every context
        self._skip_subtrees: Mapping[ModuleId, frozenset[ModuleId]] = skip_subtrees  # the subtree of every skippable module: what is skipped with it
        self._statuses: dict[ContextItemId, TaskStatus] = {}  # the runtime state of every module instance
        self._modules_by_context: dict[ContextId, tuple[ModuleId, ...]] = {self._contexts.root(): self._split2modules.get(None, ())}
        self._skip_marks: list[tuple[ContextId, frozenset[ModuleId]]] = []  # (context, modules) - the modules skipped in the context and below it
        self._disabled: dict[ContextId, frozenset[ModuleId]] = {}  # optional submodules disabled by the runtime flags of a composite, by context
        self._admitted: set[ContextId] = set()  # the admitted sublane contexts (the root is admitted always), for the sublane limit

    def context_node(self, ctx_id: ContextId) -> ContextNode:
        return self._contexts.node(ctx_id)

    def context_document(self, ctx_id: ContextId) -> DocumentState:
        return self._contexts.node(ctx_id).document

    def instances(self) -> tuple[ContextItemId, ...]:
        """
        All the module instances of the run (context, module), the contexts in creation order (the root first) and the modules in declaration order.
        """
        return tuple((ctx_id, module_id) for ctx_id in self._contexts.contexts() for module_id in self._modules_by_context[ctx_id])

    def status(self, ctx_id: ContextId, module_id: ModuleId) -> TaskStatus | None:
        return self._statuses.get((ctx_id, module_id))

    def mark(self, ctx_id: ContextId, module_id: ModuleId, status: TaskStatus) -> None:
        self._statuses[(ctx_id, module_id)] = status

    def complete(self) -> bool:
        """
        Whether every module instance of the run is settled (done or skipped).
        """
        return all(self.status(ctx_id, module_id) in SETTLED for ctx_id, module_id in self.instances())

    # ---- contexts ----

    def blocker_context(self, ctx_id: ContextId, blocker: ModuleId) -> ContextId:
        """
        The context the blocker instance is settled in (the context of the blocker's split, ``ctx_id`` or above it).
        """
        return self._contexts.ancestor_with_split(ctx_id, self._module2split[blocker])

    def sublanes_of(self, ctx_id: ContextId, split_module_id: ModuleId) -> tuple[ContextId, ...]:
        """
        The sublane contexts of the split run in ``ctx_id``, in subtask order.
        """
        return tuple(child for child in self._contexts.children(ctx_id) if self._contexts.node(child).split == split_module_id)

    def ctx_settled(self, ctx_id: ContextId) -> bool:
        """
        Whether all instances in the context and its sublanes are done or skipped.
        """
        for module_id in self._modules_by_context[ctx_id]:
            if self.status(ctx_id, module_id) not in SETTLED:
                return False
        for child_id in self._contexts.children(ctx_id):
            if not self.ctx_settled(child_id):
                return False
        return True

    def open_sublanes(self, ctx_id: ContextId, split_module_id: ModuleId, subtask_docs: tuple[TalismanDocument, ...]) -> None:
        """
        Open the sublane contexts for the split result: a child context per subtask document
        (the modules of the split's context, the ones not skipped in the lineage).
        """
        for subtask_doc in subtask_docs:
            sublane_ctx_id = self._contexts.open_sublane(ctx_id, split_module_id, document=DocumentState(subtask_doc))
            module_ids = self._split2modules.get(split_module_id, ())
            self._modules_by_context[sublane_ctx_id] = tuple(module_id for module_id in module_ids if not self.is_skipped(ctx_id, module_id))

    # ---- admission ----

    def is_admitted(self, ctx_id: ContextId) -> bool:
        """
        Whether the context is admitted for dispatch (the root context is admitted always).
        """
        return ctx_id == self._contexts.root() or ctx_id in self._admitted

    def admit_sublanes(self, limit: int | None) -> None:
        """
        Admit sublanes for dispatch: while fewer than ``limit`` sublanes are open and admitted
        (``None`` - no limit), admit the next eligible sublane in creation order.

        A sublane is eligible when its parent context is admitted (the root is admitted always);
        settled admitted sublanes free their slots. A sublane that has opened sublanes of its own
        does not take a slot - it is a pass-through for them: a nested split cannot starve behind
        the limit, its sublanes take the slots while the parent waits for them, not the other way round.
        """
        self._admitted = {ctx_id for ctx_id in self._admitted if not self.ctx_settled(ctx_id)}
        target = len(self._contexts.contexts()) if limit is None else limit
        open_count = sum(1 for ctx_id in self._admitted if not self._contexts.children(ctx_id))
        for ctx_id in self._contexts.contexts():
            if open_count >= target:
                break
            if self.is_admitted(ctx_id) or self.ctx_settled(ctx_id):
                continue
            parent = self._contexts.node(ctx_id).parent
            if parent is not None and not self.is_admitted(parent):
                continue  # the sublane waits for its parent context to be admitted
            self._admitted.add(ctx_id)
            if not self._contexts.children(ctx_id):
                open_count += 1

    # ---- skipping ----

    def skip_subtree(self, ctx_id: ContextId, module_id: ModuleId) -> None:
        """
        Skip the module and its subtree in the context and in the context lineage below it:
        the instances of the context are marked skipped at once,
        the instances of the sublanes opened later are filtered out on context creation or marked skipped when they are settled.

        The subtree is taken from the precomputed skip subtrees; a module without a precomputed
        subtree (not skippable) is skipped on its own.
        """
        skipped = self._skip_subtrees.get(module_id, frozenset({module_id}))
        self._skip_marks.append((ctx_id, skipped))
        for instance_module_id in self._modules_by_context[ctx_id]:
            if instance_module_id in skipped and (ctx_id, instance_module_id) not in self._statuses:
                self.mark(ctx_id, instance_module_id, TaskStatus.SKIPPED)

    def is_skipped(self, ctx_id: ContextId, module_id: ModuleId) -> bool:
        """
        Whether the module instance is skipped (marked in the context or in one of its ancestors).
        """
        for mark_ctx, mark_set in self._skip_marks:
            if module_id in mark_set and self._contexts.is_ancestor(mark_ctx, ctx_id):
                return True
        return False

    # ---- runtime-disabled optional submodules ----

    def mark_disabled(self, ctx_id: ContextId, module_ids: frozenset[ModuleId]) -> None:
        """
        Mark the optional submodule instances disabled by the runtime flags of the composite settled in ``ctx_id``:
        the flag also disables them in the sublanes opened below the context.
        """
        previous = self._disabled.get(ctx_id, frozenset())
        self._disabled[ctx_id] = previous | module_ids

    def is_disabled(self, ctx_id: ContextId, module_id: ModuleId) -> bool:
        """
        Whether the module instance is an optional submodule disabled by a runtime flag
        (marked in the context or in one of its ancestors).
        """
        for mark_ctx, disabled in self._disabled.items():
            if module_id in disabled and self._contexts.is_ancestor(mark_ctx, ctx_id):
                return True
        return False
