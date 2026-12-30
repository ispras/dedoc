from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.pdf.preprocessing.skew_correction import SkewCorrection as SkewCorrectionProcessor


class SkewCorrection(SimpleModule):
    name = "skew_correction"
    description = "Correct the skew (small rotation angles) of the page images."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return SkewCorrectionProcessor
