from dedoc_future.modules.parsing.ocr import EasyOcr, TesseractOcr
from dedoc_future.modules.parsing.office import DocxModule
from dedoc_future.modules.parsing.pdf import Binarization, ChooseOcr, PagesCreator, PagesMerger, PagesSplitter, PdfModule, PdfRender

__all__ = [
    "PdfModule",
    "PagesCreator",
    "PagesSplitter",
    "PdfRender",
    "Binarization",
    "ChooseOcr",
    "TesseractOcr",
    "EasyOcr",
    "PagesMerger",
    "DocxModule",
]
