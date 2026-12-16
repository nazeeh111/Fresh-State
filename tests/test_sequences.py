"""Differential checks across reopen, failure, compaction and membership churn."""
import ast
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from fresh_state import Conflict, Workspace
from fresh_state.index import CallIndex


class Sequences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_changing_program(self):
        rng = random.Random(20261216)
        for d in ("lib", "lib/extra", "outside"):
            (self.root / d).mkdir()
        paths = [self.root / d / f"client{i}.py"
                 for d in ("lib", "lib/extra", "outside") for i in range(3)]
        previous = None
        for turn in range(40):
            source = rng.choice(paths)
            if source.is_file() and rng.randrange(4) == 0:
                source.unlink()
            else:
                program = rng.choice(["# rate(0)", "rate(1)", "lib.rate(2)", "other(3)",
                                      'message = "rate(3)"', "rate(rate(1))", ""])
                source.write_text(f"# edit {turn}\n" + program + "\n")
            snapshot = {p.relative_to(self.root).as_posix():p.read_bytes()
                        for p in (self.root / "lib").rglob("*.py")}
            ws = Workspace(self.root)
            index = CallIndex(ws, "rate", "lib/**/*.py")
            if previous:
                old, receipt = previous
                self.assertEqual(ws.inspect(index.result)["status"],
                                 "stale" if snapshot != old else "current")
                if old != snapshot:
                    with self.assertRaises(Conflict):
                        index.edit(receipt, {"accidental.py":"# obsolete"})
                    self.assertFalse((self.root / "accidental.py").exists())
            current = index.get()
            expected = {}
            for path, text in snapshot.items():
                ids = [n.lineno for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Call)
                       and ast.unparse(n.func).split(".")[-1] == "rate"]
                if ids:
                    expected[path] = sorted(ids)
            self.assertEqual(current["calls"], expected)
            self.assertEqual(set(current["work"]["reuse"]),
                             {p for p, data in snapshot.items() if previous and previous[0].get(p)==data})
            previous = snapshot, current
            if turn % 5 == 0:
                self.assertTrue(ws.compact()["bindings"])

    def test_failed_mutation_is_not_partially_checkpointed(self):
        ws = Workspace(self.root)
        ws.run("values = [1,2]\nalias = values\nscore=sum(values)")
        with self.assertRaises(FileNotFoundError):
            ws.run("alias.append(3)\nincomplete = read('missing')")
        restored = Workspace(self.root)
        self.assertEqual(restored.run("[values,alias,score]")["value"], [[1,2],[1,2],3])
        restored.run("alias.append(4)")
        self.assertEqual(restored.get("score")["value"], 7)

    def test_external_effect_is_only_a_record(self):
        done = subprocess.check_output(
            [sys.executable, "-I", "-B", "-S", "-c",
             "import json; open('counter','a').write('one\\n'); print(json.dumps({'status':'sent'}))"],
            cwd=self.root, text=True)
        ws = Workspace(self.root)
        ws.request("record", name="message", value=json.loads(done), reason="external action")
        ws.compact()
        for client in (Workspace(self.root), ws.fork("separate")):
            self.assertEqual(client.inspect("message")["status"], "unknown")
            with self.assertRaises(Conflict):
                client.run('x = message["status"]')
            client.run('message = "verified separately"')
            record, = client.request("history", name="message")["history"]
            self.assertEqual(record["status"], "historical")
            self.assertEqual(record["value"], {"status":"sent"})
        self.assertEqual((self.root / "counter").read_text(), "one\n")
