import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fresh_state import Conflict, Workspace
from fresh_state.index import CallIndex


class Redelivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "a.py"
        self.path.write_text("a()\nb()")
        self.ws = Workspace(tmp.name)

    def mcp(self, name, args):
        rows = [{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}},
                {"jsonrpc":"2.0","method":"notifications/initialized"},
                {"jsonrpc":"2.0","method":"tools/call","id":2,
                 "params":{"name":"fresh_"+name, "arguments":args}}]
        p = subprocess.run([sys.executable,"-m","fresh_state","mcp","--root",str(self.root),
                            "--allow-edits"], text=True, input="\n".join(map(json.dumps,rows))+"\n",
                           capture_output=True, check=True, timeout=120)
        reply = json.loads(p.stdout.splitlines()[-1])["result"]
        return reply["isError"], json.loads(reply["content"][0]["text"])

    def test_exact_mcp_request_redelivery(self):
        err, query = self.mcp("callers", {"symbol":"a"})
        self.assertFalse(err)
        edit = dict(tokens=query["tokens"], changes={"a.py":{
            "before":query["proof"]["file:a.py"], "text":"c()\nb()"}})
        self.assertFalse(self.mcp("edit", edit)[0])
        self.assertEqual(self.path.read_text(), "c()\nb()")
        self.path.write_text("a()\nb()")
        err, failure = self.mcp("edit", edit)
        self.assertTrue(err)
        self.assertEqual(failure["error"], "Conflict")
        self.assertEqual(self.path.read_text(), "a()\nb()")

    def test_shared_glob_cannot_bypass_no_refresh(self):
        a = CallIndex(self.ws, "a")
        a.get()
        b = CallIndex(self.ws, "b")
        b.get()
        before = self.ws.inspect(a.result)["rev"]
        (self.root / "b.py").write_text("a()\nb()")
        b.get()
        self.assertEqual(self.ws.inspect(a.result)["status"], "stale")
        with self.assertRaises(Conflict):
            CallIndex(Workspace(self.root), "a").get(refresh=False)
        self.assertEqual(self.ws.inspect(a.result)["rev"], before)
        self.assertEqual(a.get()["calls"], {"a.py":[1],"b.py":[1]})

    def test_normalized_name(self):
        self.path.write_text("ﬂag()\nobj.ﬂag()")
        a = CallIndex(self.ws, "ﬂag").get()
        b = CallIndex(self.ws, "flag").get()
        self.assertEqual(a["calls"], {"a.py":[1,2]})
        self.assertEqual(a["tokens"], b["tokens"])

    def test_interrupted_write_consumes_session_receipt(self):
        idx = CallIndex(self.ws, "a")
        r = idx.get()
        original = self.ws.files.replace

        def interrupted(*args):
            original(*args)
            raise OSError("lost acknowledgement")

        with patch.object(self.ws.files, "replace", interrupted), self.assertRaises(Conflict):
            idx.edit(r, {"a.py": "changed()"})
        self.path.write_text("a()\nb()")
        with self.assertRaises(Conflict):
            idx.edit(r, {"a.py": "changed()"})
        fresh = idx.get()
        self.assertEqual(fresh["work"]["reuse"], ["a.py"])
        self.assertNotEqual(r["tokens"], fresh["tokens"])
        idx.edit(fresh, {"a.py":"reviewed()"})
        self.assertEqual(self.path.read_text(), "reviewed()")
