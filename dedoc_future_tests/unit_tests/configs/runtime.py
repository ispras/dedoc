from __future__ import annotations

from unittest import TestCase

from pydantic import Field, ValidationError
from tdm import TalismanDocument

from dedoc_future.abstract import AbstractProcessor, ConfigSpec, ContainerSpec, ImmutableBaseModel, ProcessorResult, ResourceProfile
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.configs.runtime import RuntimeConfig
from dedoc_future.datamodel.nodes.page import PageNode
from dedoc_future.errors.config import ConfigError, RuntimeConfigError


class LangConfig(ImmutableBaseModel):
    language: list[str] = Field(default_factory=lambda: ["eng"])


class RangeConfig(ImmutableBaseModel):
    end_page: int | None = None


def _fake_processor(schema: type[ImmutableBaseModel]) -> type[AbstractProcessor]:
    class _Processor(AbstractProcessor[ImmutableBaseModel, ImmutableBaseModel]):
        @classmethod
        def container_spec(cls) -> ContainerSpec:
            return ContainerSpec(nodes=frozenset({PageNode}))

        @classmethod
        def resource_profile(cls) -> ResourceProfile:
            return ResourceProfile()

        @classmethod
        def config_spec(cls) -> ConfigSpec:
            return ConfigSpec(runtime_schema=schema)

        @classmethod
        def from_config(cls, config: ImmutableBaseModel) -> _Processor:
            return cls()

        @classmethod
        def can_process(cls, data: TalismanDocument, config: ImmutableBaseModel) -> bool:
            return True

        def process(self, data: TalismanDocument, config: ImmutableBaseModel) -> ProcessorResult:
            return ProcessorResult(doc=data)

    return _Processor


def _fake_module(name: str, schema: type[ImmutableBaseModel]) -> type[SimpleModule]:
    processor = _fake_processor(schema)

    class _Module(SimpleModule):
        @classmethod
        def processor_type(cls) -> type[AbstractProcessor]:
            return processor

    _Module.name = name
    return _Module


TesseractModule = _fake_module("tesseract_ocr", LangConfig)
EasyModule = _fake_module("easy_ocr", LangConfig)
PagesCreatorModule = _fake_module("pages_creator", RangeConfig)


def _modules() -> tuple[SimpleModule, ...]:
    return (TesseractModule(), EasyModule(), PagesCreatorModule())


def _config_type() -> type[RuntimeConfig]:
    """A runtime config class as generated for a three-module system."""
    return RuntimeConfig.for_modules(_modules())


class TestRuntimeConfigForModules(TestCase):
    def test_direct_construction(self) -> None:
        config = _config_type()(tesseract_ocr={"language": ["rus"]})
        self.assertEqual(["rus"], config.tesseract_ocr.language)
        self.assertIsNone(config.pages_creator.end_page)
        self.assertEqual(["eng"], config.easy_ocr.language)

    def test_generated_fields(self) -> None:
        config_type = _config_type()
        self.assertIs(config_type.model_fields["tesseract_ocr"].annotation, LangConfig)
        self.assertIs(config_type.model_fields["pages_creator"].annotation, RangeConfig)

    def test_from_global(self) -> None:
        config = _config_type().from_global({"language": ["rus"], "end_page": 5})

        self.assertEqual(["rus"], config.tesseract_ocr.language)
        self.assertEqual(["rus"], config.easy_ocr.language)
        self.assertEqual(5, config.pages_creator.end_page)

    def test_from_global_param_goes_to_all_matching_modules(self) -> None:
        config = _config_type().from_global({"language": ["en"]})
        self.assertEqual(["en"], config.tesseract_ocr.language)
        self.assertEqual(["en"], config.easy_ocr.language)

    def test_from_global_unknown_param(self) -> None:
        with self.assertRaises(RuntimeConfigError):
            _config_type().from_global({"unknown_param": 1})

    def test_from_global_module_name_rejected(self) -> None:
        with self.assertRaises(RuntimeConfigError):
            _config_type().from_global({"tesseract_ocr": {"language": ["eng"]}})

    def test_from_global_invalid_value(self) -> None:
        with self.assertRaises(RuntimeConfigError):
            _config_type().from_global({"end_page": "five"})

    def test_extra_field_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            _config_type()(unknown_module={"language": ["eng"]})

    def test_from_global_on_base_class(self) -> None:
        with self.assertRaises(TypeError):
            RuntimeConfig.from_global({})

    def test_for_module(self) -> None:
        config = _config_type()(tesseract_ocr={"language": ["rus"]})

        tesseract_params = config.for_module("tesseract_ocr")
        self.assertIsInstance(tesseract_params, LangConfig)
        self.assertEqual(["rus"], tesseract_params.language)
        self.assertIsNone(config.for_module("pages_creator").end_page)

    def test_for_module_unknown_module(self) -> None:
        with self.assertRaises(ConfigError):
            _config_type()().for_module("unknown_module")
