import io
import json
import tempfile
import unittest
from pathlib import Path

from fresh_state import Workspace
from fresh_state.mcp import Server, serve


class MCP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.s = Server(Workspace(self.root))

    def rpc(self, method, **params):
        return self.s.respond({"jsonrpc": "2.0", "method": method, "params": params, "id": 1})

    def start(self):
        init = self.rpc("initialize", protocolVersion="2025-06-18")
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.s.respond({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, tool_name, **args):
        return self.rpc("tools/call", name="fresh_" + tool_name, arguments=args)

    def test_mcp_read_only(self):
        self.assertIn("error", self.rpc("tools/list"))
        self.start()
        self.assertEqual(len(self.rpc("tools/list")["result"]["tools"]), 7)
        (self.root / "data.py").write_text("old() # old")
        proposal = self.call("rename_plan", old="old", new="new")["result"]
        self.assertFalse(proposal["isError"])
        proposed = json.loads(proposal["content"][0]["text"])
        self.assertEqual(proposed["changes"]["data.py"]["text"], "new() # old")
        self.assertEqual((self.root / "data.py").read_text(), "old() # old")
        self.assertFalse(self.call("run", code="x=3")["result"]["isError"])
        self.assertIn("error", self.call("edit", tokens={}, changes={}))
        self.assertIn("error", self.call("get", name="x", refresh="false"))
        self.assertTrue(self.call("get", name="missing")["result"]["isError"])
        self.assertIn("error", self.call("run", code="a=1", op="edit"))

    def test_edit_token(self):
        path = self.root / "code.py"
        path.write_text("x = 1")
        self.s = Server(Workspace(self.root), allow_edits=True)
        self.start()
        self.call("run", code='code = read("code.py")')
        receipt = json.loads(self.call("get", name="code")["result"]["content"][0]["text"])
        path.write_text("x = 2")
        out = self.call("edit", tokens={"code": receipt["token"]},
                        changes={"code.py": {"before": receipt["proof"]["file:code.py"], "text": "x = 3"}})
        self.assertTrue(out["result"]["isError"])
        self.assertEqual(path.read_text(), "x = 2")

    def test_bad_line_recovery(self):
        output = io.StringIO()
        serve(self.s, io.StringIO('bad\n{"jsonrpc":"2.0","method":"ping","id":2}\n'), output)
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(rows[0]["error"]["code"], -32700)
        self.assertEqual(rows[1]["result"], {})
