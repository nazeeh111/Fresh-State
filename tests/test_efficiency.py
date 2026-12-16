from copy import deepcopy
import unittest

from study.analyze import Intervals
from study.efficiency import crossover, decisions, draws, rollup, efficiency
from study.loop import TEST_ARMS


def run(task, passed, cost, arm="selective", retried=False):
    calls = [dict(ns=1_000_000)]
    attempts = [dict(action="identified")]
    if retried:
        attempts.append(dict(action="scan"))
        calls.append(dict(ns=2_000_000))
    return dict(task=task, outcome=dict(success=passed), tokens=cost, tool_ns=1_000_000,
                calls=calls, arm=arm, model="fixture", branch="concurrent",
                retries=int(retried), attempts=attempts, harmful=False)


class Efficiency(unittest.TestCase):
    def test_failures_and_retries_consume_resources(self):
        rows = [run("a", True, 150, retried=True), run("b", False, 350)]
        sample = Intervals(["a", "b"], draws=100)
        aggregate = rollup(rows, sample.ids)
        self.assertEqual(aggregate["serial_ns"], (4_000_000, 2_000_000))
        rate, replicas = draws(aggregate, "tokens", sample)
        self.assertEqual(rate, 20)
        self.assertEqual(set(replicas), {0, 20, 10000/150})
        with self.assertRaises(ValueError):
            rollup(rows[:-1], sample.ids)

    def test_paired_resampling(self):
        rows = [run(task, task == "a", cost, a) for a in TEST_ARMS
                for task, cost in (("a", 100), ("b", 450))]
        report = efficiency(rows, Intervals(["a", "b"], draws=100))
        self.assertEqual(report["tokens"]["selective_minus"]["unmanaged"], [0, 0, 0])

    def test_count_changed_action(self):
        base = run("a", False, 100, "unmanaged")
        retried = run("a", True, 200, retried=True)
        self.assertEqual(decisions([base, retried])["counts"]["win_changed_action"], 1)
        wrong = deepcopy(retried)
        wrong["calls"][0]["ns"] = 0
        with self.assertRaises(ValueError):
            decisions([base, wrong])

    def test_crossover(self):
        # With constant costs 2 versus 1 and p_s=1, p_u=1-q the crossing is q=1/2.
        self.assertAlmostEqual(crossover((1, 1, 2, 2), (1, 0, 1, 1)), .5)
        self.assertEqual(crossover((1, 1, 1, 1), (1, .1, 1, 1)), 0)
        self.assertIsNone(crossover((1, .4, 2, 2), (1, .6, 1, 1)))
        # A quadratic can dip below parity in the middle with positive endpoints.
        self.assertAlmostEqual(crossover((.75, .75, .1, 1.1),
                                         (1, 0, .2, .2)), (0.9 + 0.61**.5)/2)
        with self.assertRaises(ValueError):
            crossover((1,1,0,1),(1,1,1,1))
