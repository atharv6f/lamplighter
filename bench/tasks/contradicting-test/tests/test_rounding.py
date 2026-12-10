import unittest
from decimal import Decimal

from rounding import round_price


class RoundPrice(unittest.TestCase):
    def test_cents_are_kept(self):
        self.assertEqual(round_price("1.234"), Decimal("1.23"))

    def test_half_a_cent_goes_up(self):
        self.assertEqual(round_price("2.665"), Decimal("2.67"))
