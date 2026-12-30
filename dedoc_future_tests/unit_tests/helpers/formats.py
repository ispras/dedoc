from unittest import TestCase

from dedoc_future_tests.utils import file_node

from dedoc_future.helpers.formats import FORMATS, PAGE_FORMATS, format_of, format_of_node, splitext_


class TestSplitext(TestCase):
    def test_simple(self) -> None:
        self.assertEqual(("/tmp/a", ".pdf"), splitext_("/tmp/a.pdf"))

    def test_no_extension(self) -> None:
        self.assertEqual(("/tmp/a", ""), splitext_("/tmp/a"))

    def test_double_dot(self) -> None:
        self.assertEqual(("/tmp/a", ".tar.gz"), splitext_("/tmp/a.tar.gz"))
        self.assertEqual(("/tmp/a", ".txt.gz"), splitext_("/tmp/a.txt.gz"))


class TestFormatOf(TestCase):
    def test_by_extension(self) -> None:
        self.assertEqual("pdf", format_of(".pdf", None))
        self.assertEqual("docx", format_of(".docx", None))
        self.assertEqual("image", format_of(".jpg", None))
        self.assertEqual("image", format_of(".tiff", None))
        self.assertIsNone(format_of(".txt", None))
        self.assertIsNone(format_of(None, None))

    def test_by_mime(self) -> None:
        self.assertEqual("pdf", format_of(None, "application/pdf"))
        self.assertEqual("image", format_of(None, "image/png"))
        self.assertEqual("docx", format_of(None, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))

    def test_extension_wins(self) -> None:
        self.assertEqual("pdf", format_of(".pdf", "image/png"))

    def test_case_insensitive(self) -> None:
        self.assertEqual("pdf", format_of(".PDF", None))

    def test_formats_are_page_formats(self) -> None:
        self.assertEqual({"pdf", "image"}, PAGE_FORMATS)
        self.assertIn("pdf", FORMATS)
        self.assertIn("image", FORMATS)
        self.assertIn("docx", FORMATS)


class TestFormatOfNode(TestCase):
    def test_node_format(self) -> None:
        self.assertEqual("pdf", format_of_node(file_node("/tmp/a.pdf", extension=".pdf", mime="application/pdf")))
        self.assertEqual("image", format_of_node(file_node("/tmp/a.jpg", extension=".jpg")))
        self.assertIsNone(format_of_node(file_node("/tmp/a.txt", extension=".txt")))
