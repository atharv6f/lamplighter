import unittest

from backoff import TemporaryError, retry


def failing(times):
    tries = []

    def action():
        tries.append(1)
        if len(tries) <= times:
            raise TemporaryError("not yet")
        return "done"

    return action, tries


class Waits(unittest.TestCase):
    def test_no_wait_before_the_first_try(self):
        waits = []
        action, _ = failing(0)
        self.assertEqual(retry(action, sleep=waits.append), "done")
        self.assertEqual(waits, [])

    def test_a_wait_after_each_failed_try_but_the_last(self):
        waits = []
        action, tries = failing(2)
        self.assertEqual(retry(action, sleep=waits.append), "done")
        self.assertEqual((waits, len(tries)), ([1.0, 2.0], 3))

    def test_the_last_failure_is_raised_with_no_wait_after_it(self):
        waits = []
        action, tries = failing(5)
        with self.assertRaises(TemporaryError):
            retry(action, attempts=4, base_delay=0.5, sleep=waits.append)
        self.assertEqual((waits, len(tries)), ([0.5, 1.0, 2.0], 4))
