from pydantic import Field, model_validator
from typing_extensions import Self

from dedoc_future.abstract.config import ImmutableBaseModel


class PdfBaseConfig(ImmutableBaseModel):
    """
    Page range of the parsed document (1-based page numbers, ``start_page`` <= ``end_page``).
    """

    start_page: int | None = Field(default=None, ge=1, title="First page of the reading page range (counting starts from 1)")
    end_page: int | None = Field(default=None, ge=1, title="Last page of the reading page range (included in the range)")

    @model_validator(mode="after")
    def _check_page_range(self) -> Self:
        if self.start_page is not None and self.end_page is not None and self.start_page > self.end_page:
            raise ValueError("`start_page` should be less than or equal to `end_page`")
        return self
