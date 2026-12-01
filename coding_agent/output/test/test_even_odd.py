import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creation"))

from even_odd import is_even


class TestIsEven(unittest.TestCase):
    def test_even_numbers(self):
        for n in (0, 2, 4, 100, 123456):
            self.assertTrue(is_even(n), n)

    def test_odd_numbers(self):
        for n in (1, 3, 7, 99, 123457):
            self.assertFalse(is_even(n), n)

    def test_negative_numbers(self):
        self.assertTrue(is_even(-2))
        self.assertFalse(is_even(-3))


if __name__ == "__main__":
    unittest.main()
