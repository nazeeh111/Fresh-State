import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from fresh_state import Conflict, Workspace
from fresh_state.cli import handle


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = Workspace(self.root)

    def test_wire_values_and_recovery(self):
        commands = [
            dict(op="run", code='x = {(1,2): "ok", 1: "one", "1": "string"}\nx'),
            dict(op="run", code='{"$python":"dict","items":[]}'),
            dict(op="run", code="float('inf')"),
            dict(op="run", code='open("file","w")'),
            dict(op="get", name="x"),
        ]
        r = subprocess.run([sys.executable, "-m", "fresh_state", "serve", "--root", str(self.root)],
                           input="\n".join(map(json.dumps, commands)), capture_output=True,
                           text=True, check=True)
        rows = [json.loads(line) for line in r.stdout.splitlines()]
        self.assertEqual(len(rows), len(commands))
        expected = {"$python": "dict", "items": [
            [{"$python": "tuple", "items": [1, 2]}, "ok"], [1, "one"], ["1", "string"]]}
        self.assertEqual(rows[0]["result"]["value"], expected)
        self.assertEqual(rows[1]["result"]["value"]["items"][0], ["$python", "dict"])
        self.assertEqual(rows[2]["result"]["value"], {"$python": "float", "value": "inf"})
        self.assertFalse(rows[3]["ok"])
        self.assertEqual(rows[4]["result"]["value"], expected)

    def test_fork_and_independent_branches(self):
        self.w.run('def paths():\n    return glob("*.py")\nfiles = paths()\ndata = {"x": []}\nitems=data["x"]')
        forks = [self.w.fork(f"branch{i}") for i in range(3)]
        (self.root / "irrelevant").write_text("changed")
        forks[1].run("items.append(1)")
        self.assertEqual(forks[0].get("data")["value"]["x"], [])
        self.assertEqual(forks[1].get("data")["value"]["x"], [1])
        self.assertEqual(forks[1].get("files")["events"][0]["action"], "reuse")
        (self.root / "mod.py").write_text("changed")
        self.assertEqual(forks[2].get("files")["value"], ["mod.py"])
        self.assertEqual(self.w.inspect("files")["status"], "stale")

    def test_conditional_edges(self):
        for name in ("a", "b", "flag"):
            (self.root / name).write_text(name)
        self.w.run('which = read("flag")\nvalue = read("a") if which == "flag" else read("b")')
        self.assertIn("file:a", self.w.get("value")["proof"])
        (self.root / "flag").write_text("alternate")
        new = self.w.get("value")
        self.assertEqual(new["value"], "b")
        self.assertNotIn("file:a", new["proof"])
        (self.root / "a").write_text("unneeded")
        self.assertEqual(self.w.get("value")["token"], new["token"])

    def test_inaccessible_file_is_unknown(self):
        path = self.root / "target"
        path.write_text("v1")
        self.w.run('x = read("target")')
        receipt = self.w.get("x")
        path.rename(self.root / "elsewhere")
        path.symlink_to("elsewhere")
        self.assertEqual(self.w.inspect("x")["status"], "unknown")
        with self.assertRaises(Conflict):
            self.w.edit(receipt, {"target": "no"})
        self.assertEqual((self.root / "elsewhere").read_text(), "v1")

    def test_two_writers_one_receipt(self):
        path = self.root / "value"
        path.write_text("old")
        self.w.run('saved=read("value")')
        r = self.w.get("saved")
        commands = [dict(op="edit", tokens={"saved":r["token"]},
                         changes={"value":{"before":r["proof"]["file:value"], "text":v}})
                    for v in ("one", "two")]
        processes = []
        for command in commands:
            p = subprocess.Popen([sys.executable, "-m", "fresh_state", "request",
                                  "--root", str(self.root)], text=True, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p.stdin.write(json.dumps(command))
            p.stdin.close()
            processes.append(p)
        try:
            observed = [json.loads(p.stdout.read()) for p in processes]
            self.assertEqual(sum(x["ok"] for x in observed), 1)
            self.assertIn(path.read_text(), {"one", "two"})
            self.assertEqual(next(x["error"] for x in observed if not x["ok"]), "Conflict")
        finally:
            for p in processes:
                p.wait(timeout=90)
                p.stderr.close()
                p.stdout.close()

    def test_private_snapshot_is_bound_to_project(self):
        self.w.run('a=3')
        with tempfile.TemporaryDirectory() as second:
            directory = Path(second) / ".fresh-state"
            directory.mkdir(mode=0o700)
            file = directory / "main.json"
            file.write_bytes((self.root / ".fresh-state/main.json").read_bytes())
            with self.assertRaises(Conflict):
                Workspace(second).get("a")

    def test_compaction_returns_counts_not_files(self):
        for i in range(16):
            (self.root / f"src{i}.txt").write_text("ok")
        self.w.run('found = [read(p) for p in glob("*.txt")]')
        summary = handle(self.w, '{"op":"compact"}')["result"]["bindings"]
        self.assertEqual(summary[0]["inputs"], 17)
        self.assertNotIn("src0.txt", json.dumps(summary))
        self.assertEqual(len(self.w.get("found")["proof"]), 17)
