import unittest

from stock import Shelf, total_count


class TotalCount(unittest.TestCase):
    def test_the_shelves_add_up(self):
        self.assertEqual(total_count([Shelf("tea", 4, 2), Shelf("jam", 1, 3)]), 5)
