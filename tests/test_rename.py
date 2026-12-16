import json
from pathlib import Path
import tempfile
import unittest

from fresh_state import Workspace, Conflict, Unsafe
from fresh_state.cli import handle
from fresh_state.edits import submit
from fresh_state.rename import propose


class Proposals(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ws = Workspace(folder.name)
        self.path = self.root / "caller.py"

    def test_proposal_is_read_only_and_preserves_format(self):
        text = ("from api import charge\r\n# charge for partner\r\n"
                "__all__ = ['charge']\r\n"
                "if True:\r\n\tvalue = charge(8) - 1\r\n"
                "s = 'uncharged'\r\nlabel='💬'; charge(4)")
        self.path.write_bytes(text.encode())
        reply = handle(self.ws, json.dumps(dict(op="rename_plan", old="charge", new="fee")))
        self.assertTrue(reply["ok"], reply)
        result = reply["result"]
        self.assertEqual(self.path.read_bytes(), text.encode())
        self.assertEqual(result["string_mentions"], {"caller.py": [3]})
        self.assertEqual(result["counts"], {"caller.py": 3})
        self.assertEqual(result["exports"], {"caller.py": [3]})
        expected = text.replace("import charge", "import fee").replace("charge(", "fee(")
        self.assertEqual(result["changes"]["caller.py"]["text"], expected)
        submit(self.ws, tokens=result["tokens"], changes=result["changes"])
        self.assertEqual(self.path.read_bytes(), expected.encode())

    def test_added_caller_and_preexisting_target(self):
        self.path.write_text("price(8)\nnewprice(1)\n")
        other = self.root / "partner.py"
        initial = propose(self.ws, "price", "newprice")
        self.assertEqual(initial["existing_target"], {"caller.py": [2]})
        other.write_text("from api import price\nprice(4) # price\n")
        with self.assertRaises(Conflict):
            submit(self.ws, tokens=initial["tokens"], changes=initial["changes"])
        self.assertEqual(self.path.read_text(), "price(8)\nnewprice(1)\n")
        updated = propose(Workspace(self.root), "price", "newprice")
        self.assertEqual(updated["work"]["reuse"], ["caller.py"])
        self.assertEqual(updated["work"]["compute"], ["partner.py"])
        submit(self.ws, tokens=updated["tokens"], changes=updated["changes"])
        self.assertEqual(other.read_text(), "from api import newprice\nnewprice(4) # price\n")

    def test_unchanged_file_is_part_of_proof(self):
        self.path.write_text("module.fn(1)\n")
        notes = self.root / "notes.py"
        notes.write_text("'fn'\n")
        initial = propose(self.ws, "fn", "next_fn")
        self.assertNotIn("notes.py", initial["changes"])
        self.assertEqual(initial["string_mentions"], {"notes.py": [1]})
        notes.write_text("fn(2)\n")
        with self.assertRaises(Conflict):
            submit(self.ws, tokens=initial["tokens"], changes=initial["changes"])

    def test_invalid_renames(self):
        self.path.write_text("x(1)\n")
        for old, new in (("x", "for"), ("x", "x"), ("x", "a.b"), ("x", "match"),
                         ("if", "word"), ("x", "a\\nb")):
            with self.assertRaises(Unsafe):
                propose(self.ws, old, new)
        self.assertEqual(self.path.read_text(), "x(1)\n")

    def test_mixed_bindings_and_no_final_line_break(self):
        self.path.write_text("oldest = old = 2\nprint(old)  # old")
        plan = propose(self.ws, "old", "rate")
        self.assertEqual(plan["changes"]["caller.py"]["text"],
                         "oldest = rate = 2\nprint(rate)  # old")

    def test_exports_are_flagged_without_rewriting_strings(self):
        code = """__all__: list[str] = ["old"]
__all__ += ("old",)
def old():
    return "old"
"""
        self.path.write_text(code)
        plan = propose(self.ws, "old", "new")
        self.assertEqual(plan["exports"], {"caller.py": [1, 2]})
        self.assertEqual(plan["string_mentions"], {"caller.py": [1, 2, 4]})
        self.assertEqual(plan["changes"]["caller.py"]["text"], code.replace("def old", "def new"))

    def test_fstring_reference_is_never_silently_missed(self):
        self.path.write_text("""old = 12
display = f"{old + 1}"
""")
        try:
            result = propose(self.ws, "old", "amount")
        except Unsafe as error:
            self.assertIn("compound token", str(error))
        else:
            self.assertIn("{amount + 1}", result["changes"]["caller.py"]["text"])
