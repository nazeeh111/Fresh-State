import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fresh_state import Conflict, Unsafe, Workspace


class Review(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.w = Workspace(directory.name)

    def test_lazy_inputs_protect_edits(self):
        (self.root / "input.txt").write_text("first")
        (self.root / "target").write_text("independent")
        self.w.run('a = [read("target")]\na.extend(read(p) for p in glob("*.txt"))')
        old = self.w.get("a")
        (self.root / "input.txt").write_text("next")
        self.assertEqual(self.w.inspect("a")["status"], "stale")
        with self.assertRaises(Conflict):
            self.w.get("a")
        with self.assertRaises(Conflict):
            self.w.edit(old, {"target": "obsolete"})
        self.assertEqual((self.root / "target").read_text(), "independent")

    def test_callback_reads(self):
        (self.root / "one").write_text("1")
        (self.root / "two").write_text("2")
        self.w.run('ranked = ["two", "one"]\nranked.sort(key=read)')
        self.assertEqual(set(self.w.get("ranked")["proof"]), {"file:one", "file:two"})
        (self.root / "two").write_text("0")
        self.assertEqual(self.w.inspect("ranked")["status"], "stale")

    def test_own_glob_insertions(self):
        self.w.run('names = glob("**/*.py")')
        self.w.edit(self.w.get("names"), {"one.py": "x=1", "two.py": "y=1"})
        self.assertEqual(self.w.get("names")["value"], ["one.py", "two.py"])

    def test_unplanned_glob_insertions(self):
        self.w.run('names = glob("*.py")')
        old = self.w.get("names")
        original = self.w.files.replace

        def insert(*args):
            result = original(*args)
            (self.root / "three.py").write_text("# theirs")
            return result

        with patch.object(self.w.files, "replace", insert), self.assertRaises(Conflict):
            self.w.edit(old, {"one.py": "x=1", "two.py": "y=1"})
        self.assertFalse((self.root / "two.py").exists())
        self.assertEqual((self.root / "three.py").read_text(), "# theirs")

    def test_module_state_is_explicit(self):
        for code in ("items=[]", "items=({},)", "items = (v for v in range(3))"):
            (self.root / "cfg.py").write_text(code)
            with self.assertRaises(Unsafe):
                self.w.run("import cfg\npair = [cfg.items, cfg.items]")
