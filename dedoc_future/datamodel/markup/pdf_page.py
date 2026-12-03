from abc import ABCMeta, abstractmethod

from immutabledict import immutabledict
from tdm.abstract.datamodel import AbstractMarkup
from tdm.wrapper.node import modifier
from typing_extensions import Self


class AbstractPdfPageMarkup(metaclass=ABCMeta):
    @property
    @abstractmethod
    def angle(self) -> float | None:
        pass

    @property
    @abstractmethod
    def text_layer(self) -> bool | None:
        pass

    @modifier
    @abstractmethod
    def set_angle(self, angle: float) -> Self:
        pass

    @modifier
    @abstractmethod
    def set_text_layer(self, text_layer: bool) -> Self:
        pass


class PdfPageMarkup(AbstractMarkup, AbstractPdfPageMarkup):
    def __init__(self, angle: float | None = None, text_layer: bool | None = None) -> None:
        self._angle = angle
        self._text_layer = text_layer

    def __hash__(self) -> int:
        return hash((self.angle, self.text_layer))

    @property
    def markup(self) -> immutabledict:
        res_dict = {}

        if self._angle is not None:
            res_dict["angle"] = self._angle

        if self._text_layer is not None:
            res_dict["text_layer"] = self._text_layer

        return immutabledict(res_dict)

    @classmethod
    def from_markup(cls, markup: AbstractMarkup) -> Self:
        markup_dict = markup.markup
        return cls(angle=markup_dict.get("angle"), text_layer=markup_dict.get("text_layer"))

    @property
    def angle(self) -> float | None:
        return self._angle

    @property
    def text_layer(self) -> bool | None:
        return self._text_layer

    def set_angle(self, angle: float) -> Self:
        return PdfPageMarkup(angle=angle, text_layer=self._text_layer)

    def set_text_layer(self, text_layer: bool) -> Self:
        return PdfPageMarkup(angle=self._angle, text_layer=text_layer)
