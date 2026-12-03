from __future__ import annotations

from unittest import TestCase

import numpy as np
from dedoc_future_tests.fakes import (
    ChooseRootModule,
    FailingRootModule,
    InapplicableAutoRootModule,
    InapplicableChooseRootModule,
    InapplicableGateRootModule,
    NestedRootModule,
    RootModule,
    SkipRootModule,
)
from dedoc_future_tests.utils import file_doc, file_node, page_doc, page_with_image, release_image_node
from tdm import TalismanDocument

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessingStatus, ProcessorResult, ResourceProfile
from dedoc_future.abstract.modules import AbstractModule, CompositeModule, ModuleSpec, SimpleModule
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.execution import Orchestrator, ProcessingResult, WorkerPools
from dedoc_future.execution.system_config import SystemConfig
from dedoc_future.modules.registry import ModuleRegistry


def run(root_type: type[AbstractModule], doc: TalismanDocument, params: dict | None = None, *, strict_run: bool = True) -> ProcessingResult:
    registry = ModuleRegistry()
    registry.register(root_type)
    config = SystemConfig.build(registry, root_type.name)
    with WorkerPools(use_process_pool=False) as workers:
        return Orchestrator(config, workers).run(doc, params or {}, strict_run=strict_run)


def texts_of(doc: TalismanDocument) -> list[str]:
    return sorted(node.content for node in doc.get_nodes(PdfTextNode))


class RecorderRuntimeConfig(ImmutableBaseModel):
    marker: str = "m"


class RecorderProcessor(AbstractProcessor[RecorderRuntimeConfig, ImmutableBaseModel]):
    """Passes the data through as is."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec(runtime_schema=RecorderRuntimeConfig)

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> RecorderProcessor:
        return cls()

    def can_process(self, data: TalismanDocument, config: RecorderRuntimeConfig) -> bool:
        return True

    def process(self, data: TalismanDocument, config: RecorderRuntimeConfig) -> ProcessorResult:
        return ProcessorResult(doc=data)


class RecorderModule(SimpleModule):
    """Records the runtime config it receives in the task."""

    name = "recorder"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return RecorderProcessor

    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> ProcessorResult:
        received.append(params)
        return super().run(data, params)


class RecorderRootModule(CompositeModule):
    name = "recorder_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (ModuleSpec(RecorderModule),)


received: list[ImmutableBaseModel] = []


class TestOrchestratorSplitMerge(TestCase):
    def test_split_merge(self) -> None:
        file = file_node("/tmp/f.pdf")
        doc, pages = page_doc(file, numbers=(0, 1))
        result = run(RootModule, doc)

        self.assertEqual(ProcessingStatus.OK, result.status)
        # the worker ran once per subtask (page), each adding one text node
        self.assertEqual(["m", "m"], texts_of(result.doc))
        # the merge is the union of the subtask documents: the file root the subtasks do not own must survive
        self.assertIn(file.id, result.doc.id2node)
        for page in pages:
            children = [child for child in result.doc.child_nodes(page.id) if isinstance(child, PdfTextNode)]
            self.assertEqual(1, len(children))

    def test_nested_splits(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(NestedRootModule, doc)

        self.assertEqual(ProcessingStatus.OK, result.status)
        # the inner split creates two subtasks per page, the worker runs in each of them
        self.assertEqual(4, len(texts_of(result.doc)))

    def test_failure(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(FailingRootModule, doc)

        self.assertEqual(ProcessingStatus.FAILED, result.status)
        self.assertIn("boom", result.error)

    def test_module_skipped_in_non_strict(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(SkipRootModule, doc, strict_run=False)

        self.assertEqual(ProcessingStatus.OK, result.status)
        # the skipper never processed, the merge still ran
        self.assertEqual([], texts_of(result.doc))


class TestOrchestratorInapplicable(TestCase):
    """A required branch that cannot run aborts the run (it is never skipped silently)."""

    def test_inapplicable_gate_fails(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableGateRootModule, doc)

        self.assertEqual(ProcessingStatus.FAILED, result.status)
        self.assertIn("not applicable", result.error)

    def test_inapplicable_required_task_fails(self) -> None:
        # a required task module that cannot process the data aborts the run as well
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(SkipRootModule, doc)

        self.assertEqual(ProcessingStatus.FAILED, result.status)
        self.assertIn("not applicable", result.error)

    def test_inapplicable_gate_skipped_in_non_strict(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableGateRootModule, doc, strict_run=False)

        self.assertEqual(ProcessingStatus.OK, result.status)

    def test_auto_without_applicable_option_fails(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableAutoRootModule, doc)

        self.assertEqual(ProcessingStatus.FAILED, result.status)
        self.assertIn("not applicable", result.error)

    def test_auto_without_applicable_option_skipped_in_non_strict(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableAutoRootModule, doc, strict_run=False)

        self.assertEqual(ProcessingStatus.OK, result.status)

    def test_choose_of_inapplicable_option_fails(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableChooseRootModule, doc, params={"type": "skipper"})

        self.assertEqual(ProcessingStatus.FAILED, result.status)
        self.assertIn("not applicable", result.error)

    def test_choose_of_inapplicable_option_skipped_in_non_strict(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableChooseRootModule, doc, params={"type": "skipper"}, strict_run=False)

        self.assertEqual(ProcessingStatus.OK, result.status)


class TestOrchestratorChoose(TestCase):
    def test_default_option(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(ChooseRootModule, doc)

        self.assertEqual(ProcessingStatus.OK, result.status)
        self.assertEqual(["a", "a"], texts_of(result.doc))

    def test_explicit_option(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(ChooseRootModule, doc, params={"type": "marker_b"})

        self.assertEqual(ProcessingStatus.OK, result.status)
        self.assertEqual(["b", "b"], texts_of(result.doc))


class LinkPassProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Passes the data through as is (its container carries a node link)."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> LinkPassProcessor:
        return cls()

    def can_process(self, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        return ProcessorResult(doc=data)


class LinkPassModule(SimpleModule):
    name = "link_pass"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return LinkPassProcessor


class LinkPassRootModule(CompositeModule):
    name = "link_pass_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (ModuleSpec(LinkPassModule),)


class TestOrchestratorProcessPool(TestCase):
    """CPU tasks run in the process pool (the production path past the GIL)."""

    def test_split_merge_with_process_pool(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1, 2))
        registry = ModuleRegistry()
        registry.register(RootModule)
        config = SystemConfig.build(registry, RootModule.name)

        with WorkerPools(cpu_workers=2, use_process_pool=True) as workers:
            result = Orchestrator(config, workers).run(doc, {})

        self.assertEqual(ProcessingStatus.OK, result.status)
        # the worker ran once per subtask (page), each adding one text node
        self.assertEqual(["m", "m", "m"], texts_of(result.doc))
        for page in pages:
            children = [child for child in result.doc.child_nodes(page.id) if isinstance(child, PdfTextNode)]
            self.assertEqual(1, len(children))

    def test_linked_fragment_with_process_pool(self) -> None:
        # the fragment carries a node link: its pickled state references the tdm mention view
        # types that tdm_compat generates eagerly (a spawned worker has not generated them yet)
        doc, _, image = page_with_image(file_node("/tmp/f.pdf"), np.zeros((8, 8, 3), dtype=np.uint8))
        self.addCleanup(release_image_node, image)
        registry = ModuleRegistry()
        registry.register(LinkPassRootModule)
        config = SystemConfig.build(registry, LinkPassRootModule.name)

        with WorkerPools(cpu_workers=2, use_process_pool=True) as workers:
            result = Orchestrator(config, workers).run(doc, {})

        self.assertEqual(ProcessingStatus.OK, result.status)


class TestOrchestratorModuleParams(TestCase):
    def test_task_receives_only_module_params(self) -> None:
        received.clear()
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        registry = ModuleRegistry()
        registry.register(RecorderRootModule)
        config = SystemConfig.build(registry, RecorderRootModule.name)

        with WorkerPools(use_process_pool=False) as workers:
            result = Orchestrator(config, workers).run(doc, {"marker": "custom"})

        self.assertEqual(ProcessingStatus.OK, result.status)
        self.assertEqual(1, len(received))
        # the task receives the module's own config (not the whole system config),
        # filled from the global runtime parameters
        params = received[0]
        self.assertIsInstance(params, RecorderRuntimeConfig)
        self.assertNotIsInstance(params, config._runtime_config_type)
        self.assertEqual("custom", params.marker)
