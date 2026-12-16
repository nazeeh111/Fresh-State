import unittest
from study.analyze import Intervals, quantile


class Statistics(unittest.TestCase):
    def test_paired_clusters(self):
        sample = Intervals(["a", "b", "c", "d"], draws=300)
        def row(task, success, model):
            return dict(task=task, branch="control", model=model, outcome=dict(success=success))
        left = [row(t, t == "d", m) for t in "abcd" for m in (1, 2)]
        right = [row(t, False, m) for t in "abcd" for m in (1, 2)]
        x = sample.paired(left, right)
        self.assertEqual(x["delta"][0], .25)
        self.assertEqual(x["wins"], 2)
        self.assertEqual(x["discordant_repos"], 1)
        self.assertEqual(sample.paired(left, left)["delta"], [0, 0, 0])
        with self.assertRaises(ValueError):
            sample.paired(left, right[:-1])

    def test_quantiles(self):
        self.assertAlmostEqual(quantile([0, 2, 6], .25), 1.0)
        self.assertAlmostEqual(quantile([0, 2, 6], 1.0), 6.0)
