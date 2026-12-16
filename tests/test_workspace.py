import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fresh_state import Conflict, Unsafe, Workspace
from fresh_state.cli import handle
from fresh_state.demo import demo


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.w = Workspace(self.root)

    def write(self, path, data):
        (self.root / path).write_text(data)

    def test_compaction_restore_transitive_and_content(self):
        self.write("n", "2")
        self.w.run('x = int(read("n"))\ndef add(y):\n    return x + y\nz = add(3)\nanswer = z * 2')
        self.assertEqual(self.w.get("answer")["value"], 10)
        self.assertEqual(len(self.w.compact()["bindings"]), 4)
        w = Workspace(self.root)
        st = (self.root / "n").stat()
        self.write("n", "7")
        os.utime(self.root / "n", ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(w.inspect("answer")["status"], "stale")
        with self.assertRaises(Conflict):
            w.get("answer", refresh=False)
        self.assertEqual(w.get("answer")["value"], 20)
        self.assertEqual(w.request("history", name="answer")["history"],
                         [{"name": "answer", "status": "historical", "rev": 4,
                           "kind": "value", "value": 10}])
        w.run("def add(y):\n    return x - y")
        self.assertEqual(w.get("answer")["value"], 8)

    def test_empty_membership_and_irrelevant_files(self):
        self.w.run('names = glob("**/*.txt")\nlines = [read(p) for p in names]')
        old = self.w.get("lines")
        self.write("README.md", "hi")
        self.assertEqual(old["token"], self.w.get("lines")["token"])
        (self.root / "lib").mkdir()
        self.write("lib/n.txt", "new")
        self.assertEqual(self.w.get("lines")["value"], ["new"])
        (self.root / "lib/n.txt").unlink()
        self.assertEqual(self.w.get("lines")["value"], [])

    def test_aliased_nested_mutation_survives_restore(self):
        self.w.run('a = {"x": [1, 2]}\nb = a["x"]\nmore = [b]\ns = sum(a["x"])')
        self.w.run('b.append(5)')
        self.assertEqual(self.w.inspect("s")["status"], "stale")
        self.assertEqual(self.w.get("s")["value"], 8)
        Workspace(self.root).run("more[0][0] = 9")
        self.assertEqual(self.w.get("b")["value"], [9, 2, 5])
        self.assertEqual(self.w.get("s")["value"], 16)
        detached = self.w.get("a")["value"]
        detached["x"].clear()
        self.assertEqual(self.w.get("s")["value"], 16)
        with self.assertRaises(Unsafe):
            self.w.run("b.append(b)")
        self.assertEqual(self.w.get("b")["value"], [9, 2, 5])

    def test_no_mutation_replay(self):
        self.write("n", "3")
        self.w.run('a = [read("n")]\na.append("local")')
        self.write("n", "5")
        self.assertEqual(self.w.inspect("a")["status"], "stale")
        with self.assertRaises(Conflict):
            self.w.get("a")
        self.assertEqual(self.w.request("history", name="a")["history"][0]["value"], ["3"])

    def test_import_and_nested_import(self):
        self.write("scale.py", "RATE = 3")
        self.write("billing.py", "from scale import RATE\ndef price(x):\n    return RATE * x")
        self.w.run("import billing\nfrom billing import price\np = price(4) + billing.price(6)")
        self.assertEqual(self.w.get("p")["value"], 30)
        self.write("scale.py", "RATE = 5")
        self.assertEqual(self.w.inspect("p")["status"], "stale")
        self.assertEqual(self.w.get("p")["value"], 50)
        self.write("billing.py", 'open("effect","w").write("bad")')
        with self.assertRaises(Unsafe):
            self.w.get("p")
        self.assertFalse((self.root / "effect").exists())

    def test_no_implicit_effect(self):
        for code in ['open("x","w")', 'exec("x=1")', 'import os', 'import subprocess',
                     'x = (1).__class__', 's = "x".format()', 'x = globals()',
                     'def f():\n    return open("x","w")\nx = f()']:
            self.assertFalse(handle(self.w, json.dumps(dict(op="run", code=code)))["ok"], code)
        self.assertFalse((self.root / "x").exists())

    def test_opaque_refuses_derived_use(self):
        self.w.request("record", name="outside", value=2, reason="untracked tool")
        self.assertEqual(self.w.inspect("outside")["status"], "unknown")
        with self.assertRaises(Conflict):
            self.w.run("y = outside + 1")
        self.w.run("outside = 8")
        self.assertEqual(self.w.request("history", name="outside")["history"][0]["value"], 2)

    def test_state_separation_and_no_private_paths(self):
        for p in ("../etc", "/etc/passwd", ".git/config", ".fresh-state/main.json",
                  "private.key", ".env", "config.env", "nested/.env.test"):
            with self.assertRaises(Unsafe):
                self.w.run(f"v = read({p!r})")
        self.write("hello", "ok")
        (self.root / "link").symlink_to(self.root / "hello")
        with self.assertRaises(OSError):
            self.w.run('x = read("link")')
        self.w.run('x = read("hello")')
        fork = self.w.fork("other")
        self.assertEqual(fork.get("x")["value"], "ok")
        fork.run('x = "own"')
        self.assertEqual(self.w.get("x")["value"], "ok")
        with self.assertRaises(Conflict):
            fork.edit(self.w.get("x"), {"hello": "bad"})
        with self.assertRaises(FileExistsError):
            self.w.fork("other")
        with self.assertRaises(Unsafe):
            Workspace(self.root, "../outside")

    def test_edit_rechecks_proof_and_target(self):
        self.write("a.py", "x = 1")
        self.w.run('files = {p: read(p) for p in glob("*.py")}')
        old = self.w.get("files")
        self.write("b.py", "x = 2")
        with self.assertRaises(Conflict):
            self.w.edit(old, {"a.py": "x = 3"})
        newer = self.w.get("files")
        with self.assertRaises(Conflict):
            self.w.edit(old, {"a.py": "x = 3"})
        self.write("a.py", "# contributor")
        with self.assertRaises(Conflict):
            self.w.edit(newer, {"a.py": "x = 3"})
        self.assertEqual((self.root / "a.py").read_text(), "# contributor")

    def test_mid_edit_change_and_explicit_retry(self):
        self.write("a", "1")
        self.w.run('s = read("a")')
        receipt = self.w.get("s")
        replace = self.w.files.replace

        def intervene(*args):
            self.write("a", "collaborator")
            return replace(*args)

        with patch.object(self.w.files, "replace", intervene), self.assertRaises(Conflict):
            self.w.edit(receipt, {"a": "2"})
        self.assertEqual((self.root / "a").read_text(), "collaborator")
        self.w.edit(self.w.get("s"), {"a": "2"})
        self.assertEqual(self.w.get("s")["value"], "2")

    def test_cli_turns(self):
        def call(request):
            result = subprocess.run([sys.executable, "-m", "fresh_state", "request",
                                     "--root", str(self.root)], text=True,
                                    input=json.dumps(request), capture_output=True, check=True)
            return json.loads(result.stdout)["result"]

        call({"op": "run", "code": "def twice(n):\n    return n * 2\nx = 7"})
        self.assertEqual(call({"op": "run", "code": "twice(x)"})["value"], 14)

    def test_migration(self):
        self.assertTrue(demo()["collaborator_preserved"])


if __name__ == "__main__":
    unittest.main()
