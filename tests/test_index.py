import json
from pathlib import Path
import tempfile
import unittest

from fresh_state import Conflict, Workspace
from fresh_state.cli import handle
from fresh_state.index import CallIndex


class Index(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = Workspace(self.root)
        self.idx = CallIndex(self.w, "old")

    def test_editing_a_previously_negative_file(self):
        (self.root / "a.py").write_text("x.old(1)\n")
        (self.root / "b.py").write_text("# old(1)\n")
        first = self.idx.get()
        self.assertEqual(first["calls"], {"a.py": [1]})
        (self.root / "b.py").write_text("# old(1)\nold(9)\n")
        with self.assertRaises(Conflict):
            self.idx.edit(first, {"a.py": "x.new(1)"})
        with self.assertRaises(Conflict):
            self.idx.get(refresh=False)
        now = CallIndex(Workspace(self.root), "old").get()
        self.assertEqual(now["work"], dict(reuse=["a.py"], refresh=["b.py"], compute=[]))
        self.assertEqual(now["calls"]["b.py"], [2])
        (self.root / "b.py").unlink()
        self.assertEqual(self.idx.get()["calls"], {"a.py": [1]})

    def test_empty_membership_and_failed_parse(self):
        prior = self.idx.get()
        (self.root / "new.py").write_text("old(")
        with self.assertRaises(SyntaxError):
            self.idx.get()
        with self.assertRaises(Conflict):
            self.idx.edit(prior, {"extra.py": ""})
        (self.root / "new.py").write_text("old(1)")
        self.assertEqual(self.idx.get()["calls"], {"new.py":[1]})

    def test_protocol_and_binding_collision(self):
        (self.root / "x.py").write_text("old()")
        row = handle(self.w, json.dumps(dict(op="callers", symbol="old")))
        self.assertEqual(row["result"]["calls"], {"x.py":[1]})
        self.w.run(f"{self.idx.membership} = []")
        with self.assertRaises(Conflict):
            self.idx.get()

    def test_combined_proof_covers_zero_hits_and_private_symbols(self):
        (self.root / "first.py").write_text("_internal()")
        (self.root / "other.py").write_text("no()")
        index = CallIndex(self.w, "_internal")
        result = index.get()
        self.assertEqual(result["calls"], {"first.py":[1]})
        self.assertEqual(len(result["tokens"]), 1)
        self.assertEqual(result["tokens"], index.get()["tokens"])
        (self.root / "other.py").write_text("_internal()")
        with self.assertRaises(Conflict):
            index.edit(result, {"first.py": "new()"})
        with self.assertRaises(Conflict):
            index.edit(dict(result, tokens={}), {"first.py": "new()"})
