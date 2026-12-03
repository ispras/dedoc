from dedoc_future.abstract.modules import AbstractModule, AutoModule
from dedoc_future.modules.parsing.office.docx.docx_module import DocxModule
from dedoc_future.modules.parsing.pdf.pdf_module import PdfModule


class AutoParser(AutoModule):
    name = "auto_parser"
    description = "Pick the parser for the input file: pdf/image to the pdf module, docx to the docx module."

    @classmethod
    def options(cls) -> tuple[type[AbstractModule], ...]:
        return PdfModule, DocxModule
