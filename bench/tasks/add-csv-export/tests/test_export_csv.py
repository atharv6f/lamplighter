import os
import tempfile
import unittest

from inventory import Item, export_csv


def written(items):
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "out.csv")
    export_csv(items, path)
    with open(path, "rb") as file:
        return file.read().decode("utf-8")


class ExportCsv(unittest.TestCase):
    def test_the_header_and_a_row_each_in_order(self):
        items = [Item("plate", 1, 4.25), Item("cup", 2, 1.5)]
        self.assertEqual(
            written(items), "name,count,price\nplate,1,4.25\ncup,2,1.50\n"
        )

    def test_prices_have_two_digits(self):
        self.assertEqual(
            written([Item("bowl", 3, 7)]), "name,count,price\nbowl,3,7.00\n"
        )

    def test_a_name_with_a_comma_or_quote_is_quoted(self):
        items = [Item("mug, large", 1, 2.0), Item('the "best" jug', 1, 3.0)]
        self.assertEqual(
            written(items),
            'name,count,price\n"mug, large",1,2.00\n"the ""best"" jug",1,3.00\n',
        )

    def test_no_items_write_the_header_alone(self):
        self.assertEqual(written([]), "name,count,price\n")

    def test_names_past_ascii_are_utf_8(self):
        self.assertEqual(
            written([Item("caf\u00e9 cup", 1, 2.5)]),
            "name,count,price\ncaf\u00e9 cup,1,2.50\n",
        )

    def test_it_returns_nothing(self):
        folder = tempfile.mkdtemp()
        self.assertIsNone(export_csv([], os.path.join(folder, "out.csv")))
