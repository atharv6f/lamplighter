import unittest

import ledger
from ledger.totals import total_of


class Renamed(unittest.TestCase):
    def test_the_new_name_adds_up(self):
        self.assertEqual(total_of([("a", 1), ("b", 2)]), 3)

    def test_the_package_offers_the_new_name(self):
        self.assertIs(ledger.total_of, total_of)
        self.assertFalse(hasattr(ledger, "sum_entries"))
