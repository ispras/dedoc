from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.pdf.preprocessing.binarization import Binarizer as BinarizerProcessor


class Binarization(SimpleModule):
    name = "binarization"
    description = "Turn the rendered page images into black-and-white."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return BinarizerProcessor
