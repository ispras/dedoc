from unittest import TestCase

from tdm import DefaultDocumentFactory, TalismanDocument
from typing_extensions import Self

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.execution.worker_pools import ProcessorInitializer


def _processor_class() -> tuple[type[AbstractProcessor], list]:
    """A fresh processor type (the singleton is per processor type, tests must not share types)."""
    instances: list = []

    class _Processor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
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
        def from_config(cls, config: ImmutableBaseModel) -> Self:
            instance = cls()
            instances.append(instance)
            return instance

        @classmethod
        def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
            return True

        def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
            return ProcessorResult(doc=data)

    return _Processor, instances


class TestProcessorSingleton(TestCase):
    def test_single_instance_per_type(self) -> None:
        processor_type, instances = _processor_class()

        first = processor_type.get(ImmutableBaseModel())
        second = processor_type.get(ImmutableBaseModel())

        self.assertIs(first, second)
        self.assertEqual(1, len(instances))

    def test_config_used_only_on_first_call(self) -> None:
        processor_type, instances = _processor_class()

        first = processor_type.get(ImmutableBaseModel())
        second = processor_type.get(ImmutableBaseModel())

        # the second call does not recreate the instance: the config is ignored
        self.assertIs(first, second)
        self.assertEqual(1, len(instances))

    def test_different_types_get_different_instances(self) -> None:
        type_a, instances_a = _processor_class()
        type_b, instances_b = _processor_class()

        processor_a = type_a.get(ImmutableBaseModel())
        processor_b = type_b.get(ImmutableBaseModel())

        self.assertIsNot(processor_a, processor_b)
        self.assertEqual(1, len(instances_a))
        self.assertEqual(1, len(instances_b))

    def test_processor_initializer_caches_the_processor(self) -> None:
        processor_type, instances = _processor_class()

        class _Module(SimpleModule):
            name = "singleton_module"

            @classmethod
            def processor_type(cls) -> type[AbstractProcessor]:
                return processor_type

        # the initializer receives the whole deploy config dump (the non-module fields like root_module are ignored)
        initializer = ProcessorInitializer({"root_module": "test_root", "singleton_module": {}})
        doc = DefaultDocumentFactory.create_document()
        first, second = _Module(), _Module()

        initializer.run_module(first, doc, ImmutableBaseModel())
        initializer.run_module(second, doc, ImmutableBaseModel())

        # two modules of the same type share one processor instance (built once per initializer)
        self.assertIs(first._processor, second._processor)
        self.assertEqual(1, len(instances))
