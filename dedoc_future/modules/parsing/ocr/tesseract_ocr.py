from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.ocr.tesseract_ocr import TesseractOcr as TesseractOcrProcessor


class TesseractOcr(SimpleModule):
    name = "tesseract_ocr"
    description = "Recognize page text with Tesseract (one text node per line)."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return TesseractOcrProcessor
