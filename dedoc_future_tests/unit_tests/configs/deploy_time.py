from unittest import TestCase

from pydantic import ValidationError

from dedoc_future.abstract.config import ImmutableBaseModel
from dedoc_future.configs.deploy_time import DeployConfig
from dedoc_future.modules import (
    AutoParser,
    Binarization,
    ChooseOcr,
    ContentMimeDetector,
    DocumentParser,
    DocxModule,
    EasyOcr,
    MetadataExtractor,
    OrientationClassification,
    PagesCreator,
    PagesMerger,
    PagesSplitter,
    PdfModule,
    PdfRender,
    SkewCorrection,
    TesseractOcr,
)

MODULE_TYPES = {
    module.name: module
    for module in (
        DocumentParser,
        MetadataExtractor,
        ContentMimeDetector,
        AutoParser,
        PdfModule,
        PagesCreator,
        PagesSplitter,
        PdfRender,
        Binarization,
        OrientationClassification,
        SkewCorrection,
        ChooseOcr,
        TesseractOcr,
        EasyOcr,
        PagesMerger,
        DocxModule,
    )
}


class TestDeployConfigGeneration(TestCase):
    def test_generated_fields(self) -> None:
        config_type = DeployConfig.for_modules("document_parser", tuple(MODULE_TYPES.values()))

        self.assertEqual("document_parser", config_type.model_fields["root_module"].default)
        for name in MODULE_TYPES:
            self.assertIn(name, config_type.model_fields, f"no field for module `{name}`")

    def test_field_types(self) -> None:
        config_type = DeployConfig.for_modules("document_parser", tuple(MODULE_TYPES.values()))

        # a module without deploy config: the base schema
        self.assertIs(config_type.model_fields["metadata_extractor"].annotation, ImmutableBaseModel)
        self.assertIs(config_type.model_fields["pages_creator"].annotation, ImmutableBaseModel)

        # composites without optional submodules: an empty schema (required submodules are not configurable)
        self.assertEqual({}, config_type.model_fields["document_parser"].annotation.model_fields)

        # a composite with an optional submodule: a generated schema with a bool per optional submodule
        pdf_module_fields = config_type.model_fields["pdf_module"].annotation.model_fields
        self.assertEqual({"binarization", "orientation_classification", "skew_correction"}, set(pdf_module_fields))
        self.assertTrue(pdf_module_fields["binarization"].default)

        # auto modules: a generated schema with a bool field per option
        for name in ("choose_ocr", "auto_parser"):
            annotation = config_type.model_fields[name].annotation
            self.assertTrue(issubclass(annotation, ImmutableBaseModel), name)
            for field_name, field in annotation.model_fields.items():
                self.assertIs(field.annotation, bool, f"{name}.{field_name}")
                self.assertTrue(field.default, f"{name}.{field_name}")

    def test_defaults(self) -> None:
        config = DeployConfig.from_declarative("document_parser", tuple(MODULE_TYPES.values()))

        self.assertEqual("document_parser", config.root_module)
        self.assertIsInstance(config.metadata_extractor, ImmutableBaseModel)
        self.assertIsInstance(config.pages_creator, ImmutableBaseModel)
        self.assertTrue(config.choose_ocr.tesseract_ocr)
        self.assertTrue(config.choose_ocr.easy_ocr)

    def test_unknown_module_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            DeployConfig.from_declarative("document_parser", tuple(MODULE_TYPES.values()), {"unknown_module": {}})

    def test_invalid_value_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            DeployConfig.from_declarative("document_parser", tuple(MODULE_TYPES.values()), {"choose_ocr": {"tesseract_ocr": 123}})

        with self.assertRaises(ValidationError):
            DeployConfig.from_declarative("document_parser", tuple(MODULE_TYPES.values()), {"pages_creator": "not a model"})
