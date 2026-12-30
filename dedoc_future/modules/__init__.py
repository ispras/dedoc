from dedoc_future.modules.auto_parser import AutoParser
from dedoc_future.modules.document_parser import DocumentParser
from dedoc_future.modules.parsing import (
    Binarization,
    ChooseOcr,
    DocxModule,
    EasyOcr,
    OrientationClassification,
    PagesCreator,
    PagesMerger,
    PagesSplitter,
    PdfModule,
    PdfRender,
    SkewCorrection,
    TesseractOcr,
)
from dedoc_future.modules.preprocessing import ContentMimeDetector, MetadataExtractor
from dedoc_future.modules.registry import ModuleRegistry

__all__ = [
    "ModuleRegistry",
    "default_registry",
    "DocumentParser",
    "MetadataExtractor",
    "ContentMimeDetector",
    "AutoParser",
    "PdfModule",
    "PagesCreator",
    "PagesSplitter",
    "PdfRender",
    "Binarization",
    "OrientationClassification",
    "SkewCorrection",
    "ChooseOcr",
    "TesseractOcr",
    "EasyOcr",
    "PagesMerger",
    "DocxModule",
]


def default_registry() -> ModuleRegistry:
    """The registry with all pipeline module types."""
    registry = ModuleRegistry()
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
    ):
        registry.register(module)
    return registry
