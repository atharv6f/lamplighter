"""The made-up shop's prices."""

import unittest

from prices import discounted, order_total


class PricesTest(unittest.TestCase):
    def test_an_order_total_sums_each_line(self) -> None:
        self.assertEqual(order_total([(3, 250), (1, 99)]), 849)

    def test_an_empty_order_costs_nothing(self) -> None:
        self.assertEqual(order_total([]), 0)

    def test_a_discount_rounds_down(self) -> None:
        self.assertEqual(discounted(999, 10), 900)


if __name__ == "__main__":
    unittest.main()
