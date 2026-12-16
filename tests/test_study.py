import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from study.choice import Router, key, seal, validate_seal
from study.integrity import complete
from study.loop import ARMS, BRANCHES, TEST_ARMS, SharedPrefix, episode
from study.run import assignments
from study.sources import sha


class Scripted:
    model = "fixture"

    def __init__(self, action):
        self.action = action

    def decide(self, question, menu, seed, remaining):
        if self.action not in menu:
            raise AssertionError(menu)
        return {"action": self.action, "tokens": 12}


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        files = {"src/main.py": "def cost(x): return 2*x\nfee = cost(2)\n# cost stays here\n"}
        data = json.dumps(files).encode()
        (self.base / "demo.json").write_bytes(data)
        self.task = dict(old="cost", new="charge", key="demo", slug="fixture/demo", split="test",
                         digest=sha(data), prefix="src")
        for module in ("study.sources.LOCAL", "study.loop.LOCAL"):
            mock = patch(module, self.base)
            mock.start()
            self.addCleanup(mock.stop)

    def test_control_order_and_assignment(self):
        rows = list(assignments([self.task], "QWEN"))
        self.assertEqual(len(rows), len(BRANCHES) * len(TEST_ARMS))
        self.assertEqual(len({(b, a) for _, b, a in rows}), len(rows))
        self.assertNotEqual(rows, list(assignments([self.task], "SMOL")))
        pilot = dict(self.task, split="pilot")
        self.assertEqual(len(list(assignments([pilot], "QWEN"))), len(BRANCHES) * len(ARMS))

    def test_guards_and_membership(self):
        shared = SharedPrefix(self.root, self.task)
        prefix = set()
        for arm in ("selective", "unmanaged", "fresh_guard", "use_only"):
            for case in ("caller", "concurrent"):
                row = episode(Scripted("identified"), self.task, case, arm, shared)
                prefix.add(row["prefix"])
                succeeds = arm in ("fresh_guard", "selective") or (case == "caller" and arm == "use_only")
                self.assertEqual(row["outcome"]["success"], succeeds)
                self.assertEqual(row["retries"], int(succeeds and case == "concurrent"))
                self.assertEqual(row["tokens"], 12 * (row["retries"] + 1))
                self.assertEqual(row["outcome"]["preservation"], True)
        self.assertEqual(len(prefix), 1)

    def test_regression_and_direct_action(self):
        row = episode(Scripted("literal_all"), self.task, "live", "selective")
        self.assertFalse(row["any_reuse"])
        self.assertFalse(row["outcome"]["preservation"])
        row = episode(Scripted("scan"), self.task, "live", "selective")
        self.assertTrue(row["outcome"]["success"])
        self.assertFalse(row["any_reuse"])


    def test_stale_use_and_commit_are_separate(self):
        old = episode(Scripted("identified"), self.task, "concurrent", "unmanaged")
        self.assertFalse(old["wrong_use"])
        self.assertTrue(old["wrong_edit"])
        self.assertTrue(old["harmful"])
        late = episode(Scripted("literal"), self.task, "caller", "unmanaged")
        self.assertTrue(late["wrong_use"])
        self.assertTrue(late["wrong_edit"])
        self.assertFalse(late["harmful"])
        self.assertFalse(late["attempts"][0]["repaired"])
        retried = episode(Scripted("identified"), self.task, "concurrent", "fresh_guard")
        sequence = [v["equivalent"] for v in retried["events"]
                    if v["name"] == "paths" and v["action"] == "refresh"]
        self.assertEqual(sequence, [True, False, True, True])
        self.assertTrue(retried["attempts"][0]["stale_at_edit"])
        self.assertFalse(retried["attempts"][1]["stale_at_edit"])

    def test_checkpoint_integrity(self):
        record = seal({"tokens": 5}, "plan")
        validate_seal(record, "plan")
        with self.assertRaises(ValueError):
            validate_seal(record, "other")
        record["tokens"] = 4
        with self.assertRaises(ValueError):
            validate_seal(record, "plan")
        with self.assertRaises(ValueError):
            complete([], [self.task])

    def test_budget_exact_and_overflow(self):
        m = "SMOL"
        directory = Path(__file__).resolve().parents[1] / "evidence/pilot"
        if not (directory / "SMOL.choices.jsonl").exists():
            self.skipTest("pilot not bundled with the package")
        router = Router(m, directory, replay=True)
        from study.loop import MENU
        row = next(iter(router.cache.values()))
        question = row["prompt"].split("<|im_start|>user\n")[1].split("\nA. ")[0]
        cost = row["input"] + 1
        self.assertEqual(router.decide(question, MENU, ["pallets--itsdangerous", 0],
                                       remaining=cost)["tokens"], cost)
        self.assertEqual(router.decide(question, MENU, ["pallets--itsdangerous", 0],
                                       remaining=cost - 1)["action"], "budget")
