import unittest

from textkit import slugify, word_count


class Slugify(unittest.TestCase):
    def test_runs_become_one_hyphen(self):
        self.assertEqual(slugify("Hello,  World!"), "hello-world")

    def test_no_hyphen_at_either_end(self):
        self.assertEqual(slugify("  --Made up: a TITLE?  "), "made-up-a-title")

    def test_digits_are_kept(self):
        self.assertEqual(slugify("Room 101"), "room-101")


class WordCount(unittest.TestCase):
    def test_runs_of_white_space_part_words(self):
        self.assertEqual(word_count("one  two\tthree\nfour"), 4)

    def test_no_words(self):
        self.assertEqual(word_count("   "), 0)

    def test_punctuation_stays_in_its_word(self):
        self.assertEqual(word_count("well, then: go!"), 3)
