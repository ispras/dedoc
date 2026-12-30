from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.ocr.easy_ocr import EasyOcr as EasyOcrProcessor


class EasyOcr(SimpleModule):
    name = "easy_ocr"
    description = "Recognize page text with EasyOCR."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return EasyOcrProcessor
