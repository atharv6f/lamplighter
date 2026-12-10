import unittest

from receipt import receipt


class Receipt(unittest.TestCase):
    def test_lines_then_the_total(self):
        self.assertEqual(
            receipt([("tea", 2, 150), ("bun", 1, 95)]),
            "2 x tea: 3.00\n1 x bun: 0.95\nTotal: 3.95",
        )
