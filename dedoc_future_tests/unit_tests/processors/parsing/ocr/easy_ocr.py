import unittest
from unittest import TestCase

from dedoc_future.configs.ocr import OcrConfig
from dedoc_future.processors.parsing.ocr.easy_ocr import EasyOcr


@unittest.skipUnless(EasyOcr.is_available(strict=False), "easyocr is not available")
class TestEasyOcr(TestCase):
    def test_config(self) -> None:
        self.assertEqual(["eng"], OcrConfig().language)
        self.assertIsInstance(EasyOcr.from_config(OcrConfig()), EasyOcr)


class TestEasyOcrAvailability(TestCase):
    def test_is_available_bool(self) -> None:
        self.assertIsInstance(EasyOcr.is_available(strict=False), bool)
        self.assertIsInstance(EasyOcr.is_available(strict=True), bool)
