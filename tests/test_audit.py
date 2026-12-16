import itertools
import unittest
from collections import Counter

from study.audit import exact, quantile


class ExactBootstrap(unittest.TestCase):
    def test_negative_and_tied_differences(self):
        v = [-2, 0, 1, 1, 2]
        draws = sorted(map(sum, itertools.product(v, repeat=len(v))))
        out = exact(v, len(v)*2)
        self.assertEqual(out["quantiles"], [draws[len(draws)//40], draws[39*len(draws)//40]])
        self.assertEqual(out["total"], 2)
        self.assertEqual(quantile(Counter({2:39, -3:1}), 1, 40), -3)

    def test_zero_width(self):
        self.assertEqual(exact([0]*24, 240)["estimate"], [0, 0, 0])
