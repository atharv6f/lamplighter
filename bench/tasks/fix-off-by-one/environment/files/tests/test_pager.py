import unittest

from pager import page_count


class PageCount(unittest.TestCase):
    def test_full_pages(self):
        self.assertEqual(page_count(list(range(6)), 3), 2)

    def test_a_part_page_counts(self):
        self.assertEqual(page_count(list(range(7)), 3), 3)
