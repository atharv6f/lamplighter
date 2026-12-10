import unittest
from decimal import Decimal

from rounding import round_price


class HalfToEven(unittest.TestCase):
    def test_half_goes_to_the_even_cent(self):
        cases = {
            "2.665": "2.66",
            "2.675": "2.68",
            "0.125": "0.12",
            "0.135": "0.14",
            "-1.005": "-1.00",
            "10.0050": "10.00",
        }
        for value, rounded in cases.items():
            self.assertEqual(round_price(value), Decimal(rounded), value)

    def test_other_values_round_to_the_nearest_cent(self):
        self.assertEqual(round_price("1.234"), Decimal("1.23"))
        self.assertEqual(round_price("1.236"), Decimal("1.24"))
        self.assertEqual(round_price("3"), Decimal("3.00"))
