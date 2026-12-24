"""
Fake processors and modules for testing the config layer and the execution engine.

The fakes mirror the shapes of the real pipeline modules (a composite root with a
split, a per-page worker and a merge), so the engine is exercised end to end
without any external dependencies.
"""
from __future__ import annotations

from collections import defaultdict

from dedocutils.data_structures import BBox
from tdm import DefaultDocumentFactory, TalismanDocument

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.abstract.modules import AbstractModule, AutoModule, ChooseModule, CompositeModule, MergeModule, ModuleSpec, SimpleModule, SplitModule
from dedoc_future.datamodel.metadata.pdf_text import PdfTextMetadata
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode


class MarkerProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Adds a text node with the marker content under every page node."""

    def __init__(self, marker: str = "m") -> None:
        self.marker = marker

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> MarkerProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        new_texts: list[PdfTextNode] = []
        structure: dict[PageNode, list[PdfTextNode]] = defaultdict(list)
        for node in data.get_nodes(PageNode):
            text = PdfTextNode(content=self.marker, metadata=PdfTextMetadata(bbox=BBox(0, 0, 1, 1)))
            new_texts.append(text)
            structure[node].append(text)

        doc = data
        if new_texts:
            doc = doc.with_nodes(new_texts)
        if structure:
            doc = doc.with_structure(dict(structure))
        return ProcessorResult(doc=doc)


class MarkerModule(SimpleModule):
    name = "marker"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return MarkerProcessor


# the processor types are stable classes: the worker builds the processor singleton from the type
# and set_processor checks the instance against it (a fresh class per call would fail both)
class _MarkerA(MarkerProcessor):
    def __init__(self) -> None:
        super().__init__(marker="a")


class _MarkerB(MarkerProcessor):
    def __init__(self) -> None:
        super().__init__(marker="b")


class MarkerAModule(SimpleModule):
    name = "marker_a"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return _MarkerA


class MarkerBModule(SimpleModule):
    name = "marker_b"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return _MarkerB


class FailProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Always raises."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> FailProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        raise RuntimeError("boom")


class FailModule(SimpleModule):
    name = "fail"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return FailProcessor


class SkipProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    """Never processes (can_process is always False)."""

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> SkipProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return False

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        return ProcessorResult(doc=data)


class SkipModule(SimpleModule):
    name = "skipper"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return SkipProcessor


class UnavailableProcessor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
    @classmethod
    def is_available(cls, strict: bool) -> bool:
        return False

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    @classmethod
    def resource_profile(cls) -> ResourceProfile:
        return ResourceProfile()

    @classmethod
    def config_spec(cls) -> ConfigSpec:
        return ConfigSpec()

    @classmethod
    def from_config(cls, config: ImmutableBaseModel) -> UnavailableProcessor:
        return cls()

    @classmethod
    def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
        return True

    def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
        return ProcessorResult(doc=data)


class UnavailableModule(SimpleModule):
    name = "unavailable"

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return UnavailableProcessor


def page_docs(data: TalismanDocument, times: int = 1) -> tuple[TalismanDocument, ...]:
    """One document per page of the data (in page order), ``times`` documents per page."""
    pages = sorted(data.get_nodes(PageNode), key=lambda page: page.metadata.number)
    return tuple(DefaultDocumentFactory.create_document().with_nodes([page]) for page in pages for _ in range(times))


class Splitter(SplitModule):
    """One subtask per page (in page order)."""

    name = "splitter"

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> tuple[TalismanDocument, ...]:
        return page_docs(data)


class InnerSplitter(SplitModule):
    """Two subtasks per page (the same scope)."""

    name = "inner_splitter"

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        return ContainerSpec(nodes=frozenset({PageNode}))

    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> tuple[TalismanDocument, ...]:
        return page_docs(data, times=2)


def _union_nodes(fragments: tuple[TalismanDocument, ...]) -> list:
    nodes: list = []
    seen: set = set()
    for fragment in fragments:
        for node in fragment.id2node.values():
            if node.id not in seen:
                seen.add(node.id)
                nodes.append(node)
    return nodes


def _union_structure(fragments: tuple[TalismanDocument, ...]) -> dict:
    structure: dict = {}
    for fragment in fragments:
        for node in fragment.id2node.values():
            for child in fragment.child_nodes(node):
                merged = structure.setdefault(node, [])
                if child not in merged:
                    merged.append(child)
    return structure


def _union_links(fragments: tuple[TalismanDocument, ...]) -> list:
    links: list = []
    seen_links: set = set()
    for fragment in fragments:
        for links_of_type in fragment.node_links.values():
            for link in links_of_type:
                if link.id not in seen_links:
                    seen_links.add(link.id)
                    links.append(link)
    return links


def merge_documents(fragments: tuple[TalismanDocument, ...]) -> TalismanDocument:
    """The union of the sublane nodes and links, the sublane structure preserved."""
    nodes = _union_nodes(fragments)
    if not nodes:
        return DefaultDocumentFactory.create_document()

    doc = DefaultDocumentFactory.create_document().with_nodes(nodes)
    structure = _union_structure(fragments)
    if structure:
        doc = doc.with_structure(dict(structure))
    links = _union_links(fragments)
    if links:
        doc = doc.with_node_links(links)
    return doc


class Merger(MergeModule):
    """The union of the sublane nodes and links, the sublane structure preserved."""

    name = "merger"

    def run(self, data: tuple[TalismanDocument, ...], params: ImmutableBaseModel) -> TalismanDocument:
        return merge_documents(data)


class InnerMerger(MergeModule):
    """The union of the inner sublane nodes and links, the sublane structure preserved."""

    name = "inner_merger"

    def run(self, data: tuple[TalismanDocument, ...], params: ImmutableBaseModel) -> TalismanDocument:
        return Merger().run(data, params)


class RootModule(CompositeModule):
    """root: splitter -> marker, splitter -> merger."""

    name = "root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(MarkerModule, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class NestedRootModule(CompositeModule):
    """root2: splitter -> inner_splitter -> marker, inner_merger, merger."""

    name = "nested_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(InnerSplitter, blockers=(Splitter.name,)),
            ModuleSpec(InnerMerger, split=InnerSplitter.name),
            ModuleSpec(MarkerModule, blockers=(InnerSplitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class FailingRootModule(CompositeModule):
    """root3: splitter -> fail, splitter -> merger."""

    name = "failing_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(FailModule, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class InapplicableGateRootModule(CompositeModule):
    """root10: a required entry that never resolves (the run must fail, not skip)."""

    name = "inapplicable_gate_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (ModuleSpec(SkipModule),)


class InapplicableAutoRootModule(AutoModule):
    """root11: an auto module whose only option never resolves (the run must fail)."""

    name = "inapplicable_auto_root"

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return (SkipModule,)


class InapplicableChooseRootModule(ChooseModule):
    """root12: a choose module with an option that never resolves."""

    name = "inapplicable_choose_root"
    default_option = MarkerAModule.name

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return (MarkerAModule, SkipModule)


class ChooseModuleWithMarkers(ChooseModule):
    name = "choose_markers"
    default_option = MarkerAModule.name

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return (MarkerAModule, MarkerBModule)


class ChooseRootModule(CompositeModule):
    """root4: splitter -> choose_markers, splitter -> merger."""

    name = "choose_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(ChooseModuleWithMarkers, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class SkipRootModule(CompositeModule):
    """root5: splitter -> skipper, splitter -> merger (the skipper never runs)."""

    name = "skip_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(SkipModule, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class OptionalRootModule(CompositeModule):
    """root6: an optional submodule."""

    name = "optional_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(MarkerModule, optional=True, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class RequiredUnavailableRootModule(CompositeModule):
    """root7: a required submodule that is not available."""

    name = "required_unavailable_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(UnavailableModule, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class OptionalUnavailableRootModule(CompositeModule):
    """root8: an optional submodule that is not available (skipped at build)."""

    name = "optional_unavailable_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(Splitter),
            ModuleSpec(UnavailableModule, optional=True, blockers=(Splitter.name,)),
            ModuleSpec(Merger, split=Splitter.name),
        )


class UnavailableOptionRootModule(AutoModule):
    """An auto module with an option that is not available (dropped at build in non-strict mode)."""

    name = "unavailable_option_root"

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return (UnavailableModule, MarkerAModule)


class AllOptionsUnavailableRootModule(AutoModule):
    """An auto module whose options are all not available."""

    name = "all_options_unavailable_root"

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return (UnavailableModule,)


class CycleRootModule(CompositeModule):
    """root9: a cycle between two submodules."""

    name = "cycle_root"

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(MarkerAModule, blockers=(MarkerBModule.name,)),
            ModuleSpec(MarkerBModule, blockers=(MarkerAModule.name,)),
        )
