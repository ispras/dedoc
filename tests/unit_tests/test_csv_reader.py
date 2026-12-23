import os
import tempfile
import unittest

from dedoc.readers.csv_reader.csv_reader import CSVReader


class TestCSVReader(unittest.TestCase):
    def test_tsv_separator(self) -> None:
        reader = CSVReader()
        with tempfile.TemporaryDirectory() as directory:
            for suffix in (".tsv", ".TSV", ".Tsv"):
                with self.subTest(suffix=suffix):
                    path = os.path.join(directory, "data" + suffix)
                    with open(path, "w", encoding="utf-8") as stream:
                        stream.write("name\tvalue\nA,B\t42\n")

                    document = reader.read(path, parameters={"encoding": "utf-8"})
                    cells = document.tables[0].cells
                    self.assertEqual([cell.get_text() for cell in cells[1]], ["A,B", "42"])

    def test_explicit_separator_takes_priority(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "data.TSV")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("name;value\n")

            document = CSVReader().read(path, parameters={"encoding": "utf-8", "delimiter": ";"})
            self.assertEqual([cell.get_text() for cell in document.tables[0].cells[0]], ["name", "value"])
