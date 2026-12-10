import unittest

from textkit import initials


class Initials(unittest.TestCase):
    def test_each_word_gives_a_capital(self):
        self.assertEqual(initials("made up name"), "MUN")
