from dedoc_future.abstract.modules import CompositeModule, ModuleSpec
from dedoc_future.modules.auto_parser import AutoParser
from dedoc_future.modules.preprocessing import ContentMimeDetector, MetadataExtractor


class DocumentParser(CompositeModule):
    name = "document_parser"
    description = "The root pipeline: file metadata, mime detection, and format-based parsing."

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(MetadataExtractor),
            ModuleSpec(ContentMimeDetector, blockers=(MetadataExtractor.name,)),
            ModuleSpec(AutoParser, blockers=(ContentMimeDetector.name,)),
        )
