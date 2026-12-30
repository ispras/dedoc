from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.office.docx.docx_processor import DocxProcessor


class DocxModule(SimpleModule):
    name = "docx_module"
    description = "Parse a docx file into text nodes (one text node per paragraph)."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return DocxProcessor
