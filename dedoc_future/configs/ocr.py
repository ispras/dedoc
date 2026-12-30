from pydantic import Field

from dedoc_future.abstract.config import ImmutableBaseModel


class OcrConfig(ImmutableBaseModel):
    """
    Recognition language of the OCR processor.
    """
    language: list[str] = Field(default_factory=lambda: ["eng"], title="OCR language codes (tesseract: ['eng', 'rus'], easyocr: ['en', 'ru'])")
