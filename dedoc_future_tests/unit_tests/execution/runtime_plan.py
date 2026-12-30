from __future__ import annotations

from unittest import TestCase

from dedoc_future_tests.fakes import NestedRootModule, OptionalRootModule, RootModule
from dedoc_future_tests.utils import file_node, page_doc
from tdm import TalismanDocument

from dedoc_future.abstract.modules import AbstractModule
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.execution import DocumentState, Task
from dedoc_future.execution.context_tree import ContextTree
from dedoc_future.execution.runtime_plan import RuntimePlan
from dedoc_future.execution.system_config import SystemConfig
from dedoc_future.execution.worker_pools import ProcessorInitializer
from dedoc_future.modules.registry import ModuleRegistry


class TestSublaneAdmission(TestCase):
    """
    The sublane limit of a run: ``ready()`` dispatches the tasks of at most that many sublanes
    at a time - the sublanes outside the limit wait for their turn, so their blobs are not created yet.
    """

    def plan_for(self, root_type: type[AbstractModule], doc: TalismanDocument, max_concurrent_sublanes: int | None) -> tuple[RuntimePlan, ProcessorInitializer]:
        registry = ModuleRegistry()
        registry.register(root_type)
        config = SystemConfig.build(registry, root_type.name)
        plan = config.bind(DocumentState(doc), {}, max_concurrent_sublanes=max_concurrent_sublanes)
        # the tasks are run synchronously in the main process, the way a worker runs them
        return plan, ProcessorInitializer(config.deploy_config.model_dump())

    def settle(self, plan: RuntimePlan, initializer: ProcessorInitializer, task: Task) -> None:
        result = initializer.run_module(task.module, task.data, task.params)
        plan.on_result(task, result)

    def marker_count(self, plan: RuntimePlan) -> int:
        return sum(1 for node in plan.result.id2node.values() if isinstance(node, PdfTextNode))

    def test_limit_bounds_open_sublanes(self) -> None:
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1, 2, 3))  # 4 pages -> 4 sublanes
        plan, initializer = self.plan_for(RootModule, doc, max_concurrent_sublanes=2)

        tasks = plan.ready()  # the root splitter is the only ready task
        self.assertEqual(1, len(tasks))
        self.settle(plan, initializer, tasks[0])

        # at most 2 of the 4 sublanes are dispatched at a time; as one settles, the next is admitted
        while not plan.complete:
            tasks = plan.ready()
            self.assertTrue(tasks, "the plan is not complete but nothing is ready")
            sublanes = {task.context_id for task in tasks if task.context_id != ContextTree.root()}
            self.assertLessEqual(len(sublanes), 2)
            for task in tasks:
                self.settle(plan, initializer, task)

        self.assertEqual(4, self.marker_count(plan))  # every sublane ran, the merge joined them

    def test_without_limit_dispatches_all_sublanes(self) -> None:
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1, 2, 3))
        plan, initializer = self.plan_for(RootModule, doc, max_concurrent_sublanes=None)

        tasks = plan.ready()
        self.settle(plan, initializer, tasks[0])

        tasks = plan.ready()  # no limit: all 4 sublanes at once
        self.assertEqual(4, len(tasks))
        self.assertEqual(4, len({task.context_id for task in tasks}))

    def test_nested_split_with_limit(self) -> None:
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0,))  # 1 page -> 1 sublane -> 2 inner sublanes
        plan, initializer = self.plan_for(NestedRootModule, doc, max_concurrent_sublanes=1)

        steps = 0
        while not plan.complete:
            tasks = plan.ready()
            self.assertTrue(tasks, "the plan deadlocked with the sublane limit")
            steps += 1
            self.assertLess(steps, 50)  # a runaway admission would hang the test otherwise
            for task in tasks:
                self.settle(plan, initializer, task)

        self.assertEqual(2, self.marker_count(plan))  # the two inner subtasks of the page


class TestOptionalSubmoduleRuntimeFlags(TestCase):
    """
    The runtime flags of optional submodules: ``ready()`` settles a submodule disabled by a flag
    skipped (in the context of its composite and in the sublanes opened below it).
    """

    def run_root(self, root_type: type[AbstractModule], runtime_params: dict | None = None) -> tuple[RuntimePlan, int]:
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))  # 2 pages -> 2 sublanes
        registry = ModuleRegistry()
        registry.register(root_type)
        config = SystemConfig.build(registry, root_type.name)
        runtime_config = config._runtime_config_type.from_global(runtime_params or {})
        plan = config.bind(DocumentState(doc), runtime_config)
        initializer = ProcessorInitializer(config.deploy_config.model_dump())

        steps = 0
        while not plan.complete:
            tasks = plan.ready()
            self.assertTrue(tasks, "the plan deadlocked")
            steps += 1
            self.assertLess(steps, 50)
            for task in tasks:
                result = initializer.run_module(task.module, task.data, task.params)
                plan.on_result(task, result)

        markers = sum(1 for node in plan.result.id2node.values() if isinstance(node, PdfTextNode))
        return plan, markers

    def test_disabled_optional_submodule_is_skipped(self) -> None:
        plan, markers = self.run_root(OptionalRootModule, {"optional_root": {"marker": False}})
        self.assertEqual(0, markers)  # the optional marker submodule never ran

    def test_enabled_optional_submodule_runs(self) -> None:
        _plan, markers = self.run_root(OptionalRootModule, {"optional_root": {"marker": True}})
        self.assertEqual(2, markers)  # the marker ran in both sublanes

    def test_default_is_disabled(self) -> None:
        # an empty runtime config: the optional submodule is disabled by default, it must be enabled explicitly
        _plan, markers = self.run_root(OptionalRootModule, {})
        self.assertEqual(0, markers)
