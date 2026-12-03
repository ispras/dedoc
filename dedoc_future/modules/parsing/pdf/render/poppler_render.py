from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.pdf.render.poppler_render import PopplerRender as PopplerRenderProcessor


class PdfRender(SimpleModule):
    name = "pdf_render"
    description = "Render the original image of each PDF page with poppler."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return PopplerRenderProcessor
