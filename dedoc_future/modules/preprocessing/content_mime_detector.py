from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.preprocessing.content_mime_detector import ContentMimeDetector as ContentMimeDetectorProcessor


class ContentMimeDetector(SimpleModule):
    name = "content_mime_detector"
    description = "Determine the real file mime type from its content and mark the file as parseable."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return ContentMimeDetectorProcessor
