from dedoc_future.modules.parsing.ocr import EasyOcr, TesseractOcr
from dedoc_future.modules.parsing.office import DocxModule
from dedoc_future.modules.parsing.pdf import (
    Binarization,
    ChooseOcr,
    OrientationClassification,
    PagesCreator,
    PagesMerger,
    PagesSplitter,
    PdfModule,
    PdfRender,
    SkewCorrection,
)

__all__ = [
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