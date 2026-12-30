from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from multiprocessing import shared_memory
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
from tdm.datamodel.mentions import NodeMention

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ExecMode, ImmutableBaseModel, ProcessingStatus, ResourceProfile
from dedoc_future.abstract.blob_ref import BlobRef
from dedoc_future.abstract.modules import AbstractModule, CompositeModule, ModuleSpec, SimpleModule
from dedoc_future.datamodel.metadata.page import PageMetadata
from dedoc_future.datamodel.node_links.page_image import PageImageNodeLink
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.execution import Orchestrator, ProcessingResult, WorkerPools
from dedoc_future.execution.system_config import SystemConfig
from dedoc_future.modules.registry import ModuleRegistry


def run(root_type: type[AbstractModule], doc: TalismanDocument, params: dict | None = None, *, strict_run: bool = True) -> ProcessingResult:
    registry = ModuleRegistry()
    registry.register(root_type)
    config = SystemConfig.build(registry, root_type.name)
    with WorkerPools(config.deploy_config, cpu_workers=2) as workers:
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
        # the PROCESS concurrency sends the task to the thread pool (the main process),
        # so the test can observe the params the worker recorded
        return ResourceProfile(concurrency=ExecMode.PROCESS)

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec(runtime_schema=RecorderRuntimeConfig)

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> RecorderProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: RecorderRuntimeConfig) -> bool:
        return True

    def process(self, data: TalismanDocument, config: RecorderRuntimeConfig) -> TalismanDocument:
        return data


class RecorderModule(SimpleModule):
    """Records the runtime config it receives in the task."""

    name = "recorder"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return RecorderProcessor

    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> TalismanDocument:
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
        result = run(InapplicableChooseRootModule, doc, params={"global": {"type": "skipper"}})

        self.assertEqual(ProcessingStatus.FAILED, result.status)
        self.assertIn("not applicable", result.error)

    def test_choose_of_inapplicable_option_skipped_in_non_strict(self) -> None:
        doc, _ = file_doc("/tmp/f.pdf")
        result = run(InapplicableChooseRootModule, doc, params={"global": {"type": "skipper"}}, strict_run=False)

        self.assertEqual(ProcessingStatus.OK, result.status)


class TestOrchestratorChoose(TestCase):
    def test_default_option(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(ChooseRootModule, doc)

        self.assertEqual(ProcessingStatus.OK, result.status)
        self.assertEqual(["a", "a"], texts_of(result.doc))

    def test_explicit_option(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        result = run(ChooseRootModule, doc, params={"global": {"type": "marker_b"}})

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

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        return data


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

    def test_linked_fragment_with_process_pool(self) -> None:
        # the fragment carries a node link: its pickled state references the tdm mention view
        # types that tdm_compat generates eagerly (a spawned worker has not generated them yet)
        doc, _, image = page_with_image(file_node("/tmp/f.pdf"), np.zeros((8, 8, 3), dtype=np.uint8))
        self.addCleanup(release_image_node, image)
        registry = ModuleRegistry()
        registry.register(LinkPassRootModule)
        config = SystemConfig.build(registry, LinkPassRootModule.name)

        with WorkerPools(config.deploy_config, cpu_workers=2) as workers:
            result = Orchestrator(config, workers).run(doc, {})

        self.assertEqual(ProcessingStatus.OK, result.status)


class TestOrchestratorModuleParams(TestCase):
    def test_task_receives_only_module_params(self) -> None:
        received.clear()
        doc, _ = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        registry = ModuleRegistry()
        registry.register(RecorderRootModule)
        config = SystemConfig.build(registry, RecorderRootModule.name)

        with WorkerPools(config.deploy_config, cpu_workers=2) as workers:
            result = Orchestrator(config, workers).run(doc, {"global": {"marker": "custom"}})

        self.assertEqual(ProcessingStatus.OK, result.status)
        self.assertEqual(1, len(received))
        # the task receives the module's own config (not the whole system config),
        # filled from the global runtime parameters
        params = received[0]
        self.assertIsInstance(params, RecorderRuntimeConfig)
        self.assertNotIsInstance(params, config._runtime_config_type)
        self.assertEqual("custom", params.marker)


#: the blob id the creator task made; the tasks run in the main process, so the checker sees it
created_blob_id: str | None = None


class BlobCreatorProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Adds a page with a new blob image (the id is passed to the checker through the module variable above)."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        # the PROCESS concurrency sends the task to the thread pool (the main process):
        # the blob is created there (the Windows keeper lives there) and the checker sees the id
        return ResourceProfile(concurrency=ExecMode.PROCESS)

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> BlobCreatorProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        global created_blob_id
        image = ImageBlobRefNode.from_image(np.zeros((8, 8, 3), dtype=np.uint8))
        created_blob_id = image.content

        page = PageNode(metadata=PageMetadata(number=0))
        doc = data.with_nodes([page, image])
        doc = doc.with_structure({page: [image]})
        doc = doc.with_node_links([PageImageNodeLink(source=NodeMention(node=page), target=NodeMention(node=image))])
        return doc


class BlobRemoverProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Removes the page image node (the engine unpins the blob when the node is removed)."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}), links=frozenset({PageImageNodeLink}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile(concurrency=ExecMode.PROCESS)

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> BlobRemoverProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        doc = data
        for page in data.get_nodes(PageNode):
            links = list(doc.related_node_links(page, PageImageNodeLink))
            if links:
                doc = doc.without_node_links(links)
        for image in data.get_nodes(ImageBlobRefNode):
            doc = doc.without_nodes([image.id], cascade=True)
        return doc


class BlobCheckerProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Fails the run while the created blob is still in shared memory."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile(concurrency=ExecMode.PROCESS)

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> BlobCheckerProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> TalismanDocument:
        try:
            shm = shared_memory.SharedMemory(name=BlobRef.shm_name(created_blob_id))
        except FileNotFoundError:
            return data  # the engine released the blob mid-run
        shm.close()
        raise RuntimeError("the blob is still in shared memory: it was not released mid-run")


class BlobCreatorModule(SimpleModule):
    name = "blob_creator"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return BlobCreatorProcessor


class BlobRemoverModule(SimpleModule):
    name = "blob_remover"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return BlobRemoverProcessor


class BlobCheckerModule(SimpleModule):
    name = "blob_checker"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return BlobCheckerProcessor


class BlobReleaseRootModule(CompositeModule):
    """root: creator -> remover -> checker (the blob of one task is removed by the next one)."""

    name = "blob_release_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(BlobCreatorModule),
            ModuleSpec(BlobRemoverModule, blockers=(BlobCreatorModule.name,)),
            ModuleSpec(BlobCheckerModule, blockers=(BlobRemoverModule.name,)),
        )


class TestOrchestratorBlobLifecycle(TestCase):
    def test_blob_released_mid_run(self) -> None:
        global created_blob_id
        created_blob_id = None

        doc, _ = file_doc("/tmp/f.pdf")
        result = run(BlobReleaseRootModule, doc)

        # the checker only passes when the engine released the blob right after the remover removed its node
        self.assertEqual(ProcessingStatus.OK, result.status, result.error)
        self.assertIsNotNone(created_blob_id)


class TestOrchestratorSharedBetweenThreads(TestCase):
    def test_concurrent_runs_on_one_orchestrator(self) -> None:
        # a single orchestrator shared between threads: each run keeps its own in-flight tasks,
        # otherwise the second run resets the in-flight map of the first one
        registry = ModuleRegistry()
        registry.register(RootModule)
        config = SystemConfig.build(registry, RootModule.name)
        docs = [page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))[0] for _ in range(2)]

        with WorkerPools(config.deploy_config, cpu_workers=2) as workers:
            orchestrator = Orchestrator(config, workers)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(orchestrator.run, doc, {}) for doc in docs]
                results = [future.result() for future in futures]

        for result in results:
            self.assertEqual(ProcessingStatus.OK, result.status, result.error)
            self.assertEqual(["m", "m"], texts_of(result.doc))
