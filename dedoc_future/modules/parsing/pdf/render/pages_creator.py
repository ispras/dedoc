from dedoc_future.abstract import AbstractProcessor
from dedoc_future.abstract.modules import SimpleModule
from dedoc_future.processors.parsing.pdf.render.pages_creator import PagesCreator as PagesCreatorProcessor


class PagesCreator(SimpleModule):
    name = "pages_creator"
    description = "Create a page node per page of the input file (PDF pages, or a single page for image files)."

    @classmethod
    def processor_type(cls) -> type[AbstractProcessor]:
        return PagesCreatorProcessor
