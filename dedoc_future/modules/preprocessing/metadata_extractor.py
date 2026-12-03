from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.preprocessing.metadata_extractor import MetadataExtractor as MetadataExtractorProcessor


class MetadataExtractor(SimpleModule):
    name = "metadata_extractor"
    description = "Extract basic file info (name, size, modification times, guessed mime) into the file node metadata."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return MetadataExtractorProcessor
