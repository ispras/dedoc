from dedoc_future.abstract.modules import CompositeModule, ModuleSpec
from dedoc_future.modules.parsing.pdf.parsing.choose_ocr import ChooseOcr
from dedoc_future.modules.parsing.pdf.postprocessing.pages_merger import PagesMerger
from dedoc_future.modules.parsing.pdf.preprocessing.binarization import Binarization
from dedoc_future.modules.parsing.pdf.preprocessing.orientation_classification import OrientationClassification
from dedoc_future.modules.parsing.pdf.preprocessing.skew_correction import SkewCorrection
from dedoc_future.modules.parsing.pdf.render.pages_creator import PagesCreator
from dedoc_future.modules.parsing.pdf.render.pages_splitter import PagesSplitter
from dedoc_future.modules.parsing.pdf.render.poppler_render import PdfRender


class PdfModule(CompositeModule):
    name = "pdf_module"
    description = "Parse a pdf (or image) file: create pages, render and recognize text page by page, merge the results."

    @classmethod
    def submodules(cls) -> tuple[ModuleSpec, ...]:
        return (
            ModuleSpec(PagesCreator),
            ModuleSpec(PagesSplitter, blockers=(PagesCreator.name,)),
            ModuleSpec(PdfRender, blockers=(PagesSplitter.name,)),
            ModuleSpec(Binarization, optional=True, blockers=(PdfRender.name,)),
            # every stage of the image chain blocks on the stages before it: an optional stage that is
            # unavailable is dropped at materialization, so the required base (PdfRender) is always listed
            ModuleSpec(OrientationClassification, optional=True, blockers=(PdfRender.name, Binarization.name)),
            ModuleSpec(SkewCorrection, optional=True, blockers=(PdfRender.name, Binarization.name, OrientationClassification.name)),
            # tesseract_ocr/easy_ocr are the options of the OCR stage
            ModuleSpec(ChooseOcr, blockers=(PdfRender.name, Binarization.name, OrientationClassification.name, SkewCorrection.name)),
            ModuleSpec(PagesMerger, split=PagesSplitter.name),
        )
