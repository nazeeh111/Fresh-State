import unittest

from study.order import OFFSETS, MENU, sequence, permutation
from study.reproduce import commands


class ProtocolChecks(unittest.TestCase):
    def test_starting_positions_are_balanced(self):
        for identifier in ("repo", "some-user--project", "unicode-π"):
            original = sequence([identifier, 0])
            orders = [original] + [sequence(permutation(identifier, i)) for i in OFFSETS]
            for i, menu in enumerate(orders):
                self.assertEqual(menu, original[i:] + original[:i])
            for column in zip(*orders):
                self.assertEqual(set(column), set(MENU))

    def test_offline_path_never_runs_an_inference_entry_point(self):
        for check in [True, False]:
            steps = list(commands(check, True))
            for args in steps:
                if args[0] == "-m":
                    self.assertNotIn(args[1], ("study.run", "study.live", "study.shift", "study.sources"))
                    if args[1] in ("study.order", "study.behavior", "study.native"):
                        self.assertIn(args[-1], ("--verify", "--summarize"))
                if check:
                    self.assertIn("--verify", args)
                self.assertNotIn("--model", args)
            self.assertEqual(steps[-1][0], "paper/build.py")
            self.assertEqual(steps[:-1], list(commands(check, False)))
