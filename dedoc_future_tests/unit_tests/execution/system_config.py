from unittest import TestCase

from dedoc_future_tests.fakes import (
    AllOptionsUnavailableRootModule,
    ChooseRootModule,
    CycleRootModule,
    InnerMerger,
    InnerSplitter,
    MarkerAModule,
    MarkerBModule,
    MarkerModule,
    Merger,
    NestedRootModule,
    OptionalRootModule,
    OptionalUnavailableRootModule,
    RequiredUnavailableRootModule,
    RootModule,
    Splitter,
    UnavailableModule,
    UnavailableOptionRootModule,
)
from networkx import DiGraph
from pydantic import ValidationError
from tdm import DefaultDocumentFactory

from dedoc_future.abstract.modules import AbstractModule, ModuleId
from dedoc_future.configs.runtime import RuntimeConfig
from dedoc_future.errors.config import ConfigError, RuntimeConfigError, UnavailableModuleError
from dedoc_future.execution import DocumentState
from dedoc_future.execution.system_config import SystemConfig
from dedoc_future.modules.registry import ModuleRegistry


def registry(*roots: type[AbstractModule]) -> ModuleRegistry:
    reg = ModuleRegistry()
    for root in roots:
        reg.register(root)
    return reg


def make_module(cls: type[AbstractModule], *blocker_ids: ModuleId) -> AbstractModule:
    module = cls()
    if blocker_ids:
        module.set_blockers(blocker_ids)
    return module


def make_config(modules: dict, edges: list) -> SystemConfig:
    graph = DiGraph()
    graph.add_nodes_from(modules)
    for edge in edges:
        graph.add_edge(*edge)
    return SystemConfig(modules=modules, graph=graph, deploy_config=None, runtime_config_type=RuntimeConfig)


def make_state() -> DocumentState:
    # bind does not run the plan, the document is a dummy
    return DocumentState(DefaultDocumentFactory.create_document())


class TestSystemConfigBuild(TestCase):
    def test_build(self) -> None:
        config = SystemConfig.build(registry(RootModule), "root")

        names = {module.name for module in config._modules.values()}
        self.assertEqual({"root", "splitter", "marker", "merger"}, names)

        # edges of the module graph: composite -> entry submodules, declared sibling dependencies
        root = next(m for m in config._modules.values() if m.name == "root")
        self.assertIsInstance(root, RootModule)
        splitter = next(m for m in config._modules.values() if m.name == "splitter")
        marker = next(m for m in config._modules.values() if m.name == "marker")
        self.assertIn(root.instance_id, marker.blockers)
        self.assertIn(splitter.instance_id, marker.blockers)

    def test_root_not_available(self) -> None:
        with self.assertRaises(UnavailableModuleError):
            SystemConfig.build(registry(RequiredUnavailableRootModule), "required_unavailable_root", strict=True)

    def test_required_submodule_not_available(self) -> None:
        with self.assertRaises(ConfigError):
            SystemConfig.build(registry(RequiredUnavailableRootModule), "required_unavailable_root")

    def test_optional_submodule_not_available(self) -> None:
        config = SystemConfig.build(registry(OptionalUnavailableRootModule), "optional_unavailable_root")
        names = {module.name for module in config._modules.values()}
        self.assertNotIn("unavailable", names)

    def test_optional_submodule_not_available_strict(self) -> None:
        # strict mode requires the optional submodules to be available as well
        with self.assertRaises(UnavailableModuleError):
            SystemConfig.build(registry(OptionalUnavailableRootModule), "optional_unavailable_root", strict=True)

    def test_root_itself_not_available(self) -> None:
        # the root module's own availability is checked too (strict: UnavailableModuleError, non-strict: ConfigError)
        with self.assertRaises(UnavailableModuleError):
            SystemConfig.build(registry(UnavailableModule), "unavailable", strict=True)
        with self.assertRaises(ConfigError):
            SystemConfig.build(registry(UnavailableModule), "unavailable")

    def test_unavailable_option_dropped(self) -> None:
        # non-strict mode: an unavailable option is dropped at build, the available options stay
        config = SystemConfig.build(registry(UnavailableOptionRootModule), "unavailable_option_root")
        names = {module.name for module in config._modules.values()}
        self.assertNotIn("unavailable", names)
        self.assertIn("marker_a", names)

    def test_unavailable_option_strict(self) -> None:
        # strict mode requires the options to be available as well
        with self.assertRaises(UnavailableModuleError):
            SystemConfig.build(registry(UnavailableOptionRootModule), "unavailable_option_root", strict=True)

    def test_all_options_unavailable(self) -> None:
        # non-strict mode: the unavailable options are dropped, but no option is left to materialize
        with self.assertRaises(ConfigError):
            SystemConfig.build(registry(AllOptionsUnavailableRootModule), "all_options_unavailable_root")

    def test_unavailable_submodule_fails_the_root_check(self) -> None:
        # the availability check is the root module's (recursively covering the subtree): the error names the root
        from dedoc_future.abstract.modules import CompositeModule, ModuleSpec

        class InnerCompositeModule(CompositeModule):
            name = "inner_composite"

            @classmethod
            def submodules(cls) -> tuple[ModuleSpec, ...]:
                return (ModuleSpec(UnavailableModule),)

        class DeepRootModule(CompositeModule):
            name = "deep_root"

            @classmethod
            def submodules(cls) -> tuple[ModuleSpec, ...]:
                return (
                    ModuleSpec(Splitter),
                    ModuleSpec(InnerCompositeModule, blockers=(Splitter.name,)),
                    ModuleSpec(Merger, split=Splitter.name),
                )

        with self.assertRaises(UnavailableModuleError) as ctx:
            SystemConfig.build(registry(DeepRootModule), "deep_root", strict=True)
        self.assertIn("`deep_root`", str(ctx.exception))

        with self.assertRaises(UnavailableModuleError) as ctx:
            SystemConfig.build(registry(DeepRootModule), "deep_root")
        self.assertIn("`deep_root`", str(ctx.exception))

    def test_cycle_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            SystemConfig.build(registry(CycleRootModule), "cycle_root")

    def test_same_name_different_types(self) -> None:
        # different composites may contain submodules of different types with the same name
        # (e.g. the OCR of text blocks and the OCR for table recognition): the config of the
        # name is generated from the first type, both instances are materialized
        from dedoc_future.abstract.modules import CompositeModule, ModuleSpec

        class OcrTextModule(MarkerAModule):
            name = "ocr"

        class OcrTableModule(MarkerBModule):
            name = "ocr"

        class TextBlockModule(CompositeModule):
            name = "text_block"

            @classmethod
            def submodules(cls) -> tuple[ModuleSpec, ...]:
                return (ModuleSpec(OcrTextModule),)

        class TableBlockModule(CompositeModule):
            name = "table_block"

            @classmethod
            def submodules(cls) -> tuple[ModuleSpec, ...]:
                return (ModuleSpec(OcrTableModule),)

        class SameNameRoot(CompositeModule):
            name = "same_name_root"

            @classmethod
            def submodules(cls) -> tuple[ModuleSpec, ...]:
                return (ModuleSpec(TextBlockModule), ModuleSpec(TableBlockModule))

        config = SystemConfig.build(registry(SameNameRoot), "same_name_root")

        ocr_types = {type(module) for module in config._modules.values() if module.name == "ocr"}
        self.assertEqual({OcrTextModule, OcrTableModule}, ocr_types)


class TestSystemConfigContexts(TestCase):
    def test_simple_split(self) -> None:
        root, splitter, marker, merger = (
            make_module(MarkerModule),
            make_module(Splitter),
            make_module(MarkerModule),
            make_module(Merger),
        )
        root.set_blockers(())
        splitter.set_blockers((root.instance_id,))
        marker.set_blockers((splitter.instance_id,))
        merger.set_split(splitter)
        merger.set_blockers((splitter.instance_id,))
        modules = {m.instance_id: m for m in (root, splitter, marker, merger)}
        edges = [(b, m.instance_id) for m in modules.values() for b in m.blockers]

        config = make_config(modules, edges)

        # the split runs once for the whole document, the worker in its subtasks,
        # the merge in the context of the split it closes (the whole document here)
        self.assertIsNone(config._module2split[root.instance_id])
        self.assertIsNone(config._module2split[splitter.instance_id])
        self.assertEqual(splitter.instance_id, config._module2split[marker.instance_id])
        self.assertIsNone(config._module2split[merger.instance_id])

        self.assertIs(config._modules[merger.instance_id].split, splitter)
        self.assertEqual((marker.instance_id,), config._split2modules[splitter.instance_id])
        self.assertEqual({root.instance_id, splitter.instance_id, merger.instance_id}, set(config._split2modules[None]))

    def test_nested_splits(self) -> None:
        root, s1, s2, marker, m2, m1 = (
            make_module(MarkerModule),
            make_module(Splitter),
            make_module(InnerSplitter),
            make_module(MarkerModule),
            make_module(InnerMerger),
            make_module(Merger),
        )
        root.set_blockers(())
        s1.set_blockers((root.instance_id,))
        s2.set_blockers((s1.instance_id,))
        marker.set_blockers((s2.instance_id,))
        m2.set_split(s2)
        m2.set_blockers((s2.instance_id,))
        m1.set_split(s1)
        m1.set_blockers((s1.instance_id,))
        modules = {m.instance_id: m for m in (root, s1, s2, marker, m2, m1)}
        edges = [(b, m.instance_id) for m in modules.values() for b in m.blockers]

        config = make_config(modules, edges)

        self.assertIsNone(config._module2split[s1.instance_id])
        self.assertEqual(s1.instance_id, config._module2split[s2.instance_id])
        self.assertEqual(s2.instance_id, config._module2split[marker.instance_id])
        # a merge runs in the context of the split it closes
        self.assertEqual(s1.instance_id, config._module2split[m2.instance_id])
        self.assertIsNone(config._module2split[m1.instance_id])

        self.assertIs(config._modules[m2.instance_id].split, s2)
        self.assertIs(config._modules[m1.instance_id].split, s1)

    def test_module_below_a_nested_merge(self) -> None:
        # the lane of the outer split is bounded by its own merge only,
        # so a consumer of the inner merge's output runs per the outer split's subtasks
        root, s1, s2, m2, combiner, m1 = (
            make_module(MarkerModule),
            make_module(Splitter),
            make_module(InnerSplitter),
            make_module(InnerMerger),
            make_module(MarkerModule),
            make_module(Merger),
        )
        root.set_blockers(())
        s1.set_blockers((root.instance_id,))
        s2.set_blockers((s1.instance_id,))
        m2.set_split(s2)
        m2.set_blockers((s2.instance_id,))
        combiner.set_blockers((m2.instance_id,))
        m1.set_split(s1)
        m1.set_blockers((s1.instance_id,))
        modules = {m.instance_id: m for m in (root, s1, s2, m2, combiner, m1)}
        edges = [(b, m.instance_id) for m in modules.values() for b in m.blockers]

        config = make_config(modules, edges)

        self.assertEqual(s1.instance_id, config._module2split[m2.instance_id])
        self.assertEqual(s1.instance_id, config._module2split[combiner.instance_id])

    def test_two_merges_close_one_split(self) -> None:
        root, s1, m_a, m_b = (
            make_module(MarkerModule),
            make_module(Splitter),
            make_module(Merger),
            make_module(Merger),
        )
        root.set_blockers(())
        s1.set_blockers((root.instance_id,))
        m_a.set_split(s1)
        m_a.set_blockers((s1.instance_id,))
        m_b.set_split(s1)
        m_b.set_blockers((s1.instance_id,))
        modules = {m.instance_id: m for m in (root, s1, m_a, m_b)}
        edges = [(b, m.instance_id) for m in modules.values() for b in m.blockers]

        with self.assertRaises(ConfigError):
            make_config(modules, edges)


class TestSystemConfigValidation(TestCase):
    def test_merge_without_split(self) -> None:
        # the split pairing is validated when the parent composite materializes the merge
        # (CompositeModule.materialize raises ConfigError); a merge without a split here breaks
        # the internal invariant and is surfaced by the split property
        root, marker, merger = (
            make_module(MarkerModule),
            make_module(MarkerModule),
            make_module(Merger),
        )
        root.set_blockers(())
        marker.set_blockers((root.instance_id,))
        merger.set_blockers((marker.instance_id,))
        modules = {m.instance_id: m for m in (root, marker, merger)}
        edges = [(b, m.instance_id) for m in modules.values() for b in m.blockers]

        with self.assertRaises(RuntimeError):
            make_config(modules, edges)

    def test_module_in_lanes_of_several_splits(self) -> None:
        root, s1, s2, shared = (
            make_module(MarkerModule),
            make_module(Splitter),
            make_module(Splitter),
            make_module(MarkerModule),
        )
        root.set_blockers(())
        s1.set_blockers((root.instance_id,))
        s2.set_blockers((root.instance_id,))
        shared.set_blockers((s1.instance_id, s2.instance_id))
        modules = {m.instance_id: m for m in (root, s1, s2, shared)}
        edges = [(b, m.instance_id) for m in modules.values() for b in m.blockers]

        with self.assertRaises(ConfigError):
            make_config(modules, edges)

    def test_blocker_from_a_different_context(self) -> None:
        # m (a merge) runs in the lanes of s1, yet blocks x in the lanes of s3:
        # the blocker would have to be waited for inside a different sublane
        root, s1, s2, m, s3, x = (
            make_module(MarkerModule),
            make_module(Splitter),
            make_module(InnerSplitter),
            make_module(Merger),
            make_module(Splitter),
            make_module(MarkerModule),
        )
        root.set_blockers(())
        s1.set_blockers((root.instance_id,))
        s2.set_blockers((s1.instance_id,))
        m.set_split(s2)
        m.set_blockers((s2.instance_id,))
        s3.set_blockers((root.instance_id,))
        x.set_blockers((s3.instance_id, m.instance_id))
        modules = {mod.instance_id: mod for mod in (root, s1, s2, m, s3, x)}
        edges = [(b, mod.instance_id) for mod in modules.values() for b in mod.blockers]

        with self.assertRaises(ConfigError):
            make_config(modules, edges)


class TestSystemConfigBind(TestCase):
    def test_bind(self) -> None:
        config = SystemConfig.build(registry(RootModule), "root")
        plan = config.bind(make_state(), {})

        self.assertIsInstance(plan.runtime_config, config._runtime_config_type)
        self.assertFalse(plan.complete)

    def test_nested_split_contexts(self) -> None:
        config = SystemConfig.build(registry(NestedRootModule), "nested_root")

        by_name = {module.name: iid for iid, module in config._modules.items()}

        self.assertIsNone(config._module2split[by_name["splitter"]])
        self.assertEqual(by_name["splitter"], config._module2split[by_name["inner_splitter"]])
        self.assertEqual(by_name["inner_splitter"], config._module2split[by_name["marker"]])
        self.assertEqual(by_name["splitter"], config._module2split[by_name["inner_merger"]])
        self.assertIsNone(config._module2split[by_name["merger"]])

        self.assertEqual({by_name["marker"]}, set(config._split2modules[by_name["inner_splitter"]]))

        # the split a merge closes is declared in the composite spec, not inferred from the graph
        self.assertIs(config._modules[by_name["inner_merger"]].split, config._modules[by_name["inner_splitter"]])
        self.assertIs(config._modules[by_name["merger"]].split, config._modules[by_name["splitter"]])

    def test_choose_options_in_config(self) -> None:
        # the choose option is resolved at run time (by the plan), not at bind time:
        # both options stay in the config, the unchosen one is skipped during the run
        config = SystemConfig.build(registry(ChooseRootModule), "choose_root")

        by_name = {module.name: iid for iid, module in config._modules.items()}
        self.assertIn("marker_a", by_name)
        self.assertIn("marker_b", by_name)

    def test_choose_explicit_option(self) -> None:
        config = SystemConfig.build(registry(ChooseRootModule), "choose_root")
        plan = config.bind(make_state(), {"global": {"type": "marker_b"}})

        by_name = {module.name: iid for iid, module in config._modules.items()}
        self.assertIn("marker_a", by_name)
        self.assertIn("marker_b", by_name)
        self.assertEqual("marker_b", plan.runtime_config.choose_markers.type)

    def test_choose_invalid_option(self) -> None:
        config = SystemConfig.build(registry(ChooseRootModule), "choose_root")
        with self.assertRaises((RuntimeConfigError, ConfigError)):
            config.bind(make_state(), {"global": {"type": "marker_c"}})

    def test_config_covers_the_whole_graph(self) -> None:
        # no subgraph pruning: the config is static, optional submodules stay in the graph
        # even when disabled by the runtime config - the plan resolves and skips them at run time
        config = SystemConfig.build(registry(OptionalRootModule), "optional_root")

        config.bind(make_state(), config._runtime_config_type(optional_root={"marker": False}))
        self.assertIn("marker", {module.name for module in config._modules.values()})

        config.bind(make_state(), {})
        self.assertIn("marker", {module.name for module in config._modules.values()})

    def test_required_submodule_cannot_be_disabled_at_runtime(self) -> None:
        # the runtime schema has a flag for optional submodules only: a required one is not a valid field
        config = SystemConfig.build(registry(RootModule), "root")
        with self.assertRaises(ValidationError):
            config._runtime_config_type(root={"splitter": False})

    def test_unknown_submodule_in_runtime_config(self) -> None:
        # an unknown submodule is rejected by the generated schema (extra="forbid")
        config = SystemConfig.build(registry(RootModule), "root")
        with self.assertRaises(ValidationError):
            config._runtime_config_type(root={"no_such_submodule": False})

    def test_runtime_params_type(self) -> None:
        config = SystemConfig.build(registry(RootModule), "root")
        with self.assertRaises(TypeError):
            config.bind(make_state(), "not a mapping")
