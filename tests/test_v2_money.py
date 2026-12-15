"""2권 3장: 금액 규칙."""
from django.test import SimpleTestCase

from common.money import cut, split, won


class MoneyTest(SimpleTestCase):
    def test_won(self):
        self.assertEqual([won('2.5'), won('3.5'), won('-2.5'), won('491.66')], [3, 4, -3, 492])

    def test_cut(self):
        self.assertEqual([cut(12345), cut(12345, 100), cut(-12345), cut('9.99')], [12340, 12300, -12340, 0])

    def test_split_adds_up(self):
        self.assertEqual(split(100, [1, 1, 1]), [34, 33, 33])
        self.assertEqual(split(1000, [3, 0, 7]), [300, 0, 700])
        self.assertEqual(split(-100, [1, 1, 1]), [-34, -33, -33])
        for total in (1, 7, 99, 12345):
            self.assertEqual(sum(split(total, [3, 5, 11, 2])), total)

    def test_split_zero_weights(self):
        with self.assertRaises(ValueError):
            split(10, [0, 0])
        with self.assertRaises(ValueError):
            split(10, [3, -1])
