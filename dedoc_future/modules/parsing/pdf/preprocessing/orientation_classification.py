from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.pdf.preprocessing.orientation_classification import OrientationClassification as OrientationClassificationProcessor


class OrientationClassification(SimpleModule):
    name = "orientation_classification"
    description = "Classify the orientation of the page images (0, 90, 180 or 270 degrees)."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return OrientationClassificationProcessor
