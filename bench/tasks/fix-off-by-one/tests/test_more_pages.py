import unittest

from pager import page_count


class MorePages(unittest.TestCase):
    def test_no_items_fill_no_page(self):
        self.assertEqual(page_count([], 4), 0)

    def test_one_item_a_page(self):
        self.assertEqual(page_count(list(range(5)), 1), 5)

    def test_one_item_more_than_a_page(self):
        self.assertEqual(page_count(list(range(11)), 10), 2)
