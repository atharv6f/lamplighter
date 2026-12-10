import unittest

from inventory import Item, total_value


class TotalValue(unittest.TestCase):
    def test_the_items_add_up(self):
        items = [Item("cup", 2, 1.5), Item("plate", 1, 4.25)]
        self.assertEqual(total_value(items), 7.25)
