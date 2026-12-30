from dedoc_future.abstract.modules import AbstractModule, ChooseModule
from dedoc_future.modules.parsing.ocr.easy_ocr import EasyOcr
from dedoc_future.modules.parsing.ocr.tesseract_ocr import TesseractOcr


class ChooseOcr(ChooseModule):
    name = "choose_ocr"
    description = "Pick the OCR engine for the pages."

    default_option = TesseractOcr.name

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return TesseractOcr, EasyOcr
