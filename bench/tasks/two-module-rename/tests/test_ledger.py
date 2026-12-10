import unittest

from ledger import as_lines, summary

ENTRIES = [("rent", 120000), ("tea", 350)]


class Ledger(unittest.TestCase):
    def test_the_summary_counts_and_adds(self):
        self.assertEqual(summary(ENTRIES), "2 entries, 1203.50 in all")

    def test_the_lines_end_with_the_total(self):
        self.assertEqual(as_lines(ENTRIES)[-1], "total: 1203.50")
