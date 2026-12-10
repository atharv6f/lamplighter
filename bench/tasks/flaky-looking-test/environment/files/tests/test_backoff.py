import unittest

from backoff import TemporaryError, retry


class Retry(unittest.TestCase):
    def test_a_second_try_succeeds(self):
        tries = []

        def action():
            tries.append(1)
            if len(tries) == 1:
                raise TemporaryError("not yet")
            return "done"

        self.assertEqual(retry(action), "done")
        self.assertEqual(len(tries), 2)
