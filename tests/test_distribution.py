"""The wheel is small. The source release also runs the research tests."""
import base64
import csv
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import build_wheel as backend


class Distributions(unittest.TestCase):
    def test_wheel_integrity_and_contents(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = (root / backend.build_wheel(temp)).read_bytes()
            self.assertEqual(first, (root / backend.build_wheel(temp)).read_bytes())
            with zipfile.ZipFile(io.BytesIO(first)) as wheel:
                names = wheel.namelist()
                self.assertIn("fresh_state/rename.py", names)
                self.assertTrue(all(x.startswith(("fresh_state/", backend.STEM+".dist-info/"))
                                    for x in names))
                rec = backend.STEM+".dist-info/RECORD"
                rows = list(csv.reader(io.StringIO(wheel.read(rec).decode())))
                self.assertEqual(set(names), {r[0] for r in rows})
                for name, checksum, size in rows:
                    if name != rec:
                        data = wheel.read(name)
                        raw = hashlib.sha256(data).digest()
                        encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
                        self.assertEqual((checksum, int(size)), ("sha256="+encoded, len(data)))

    def test_source_release_is_self_contained(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / backend.build_sdist(temp)
            expected = set(backend.listed()) | {"PKG-INFO"}
            self.assertTrue({"study/loop.py", "evidence/pilot/SMOL.choices.jsonl",
                             "tests/test_study.py", "src/fresh_state/cli.py"}.issubset(expected))
            with tarfile.open(path) as archive:
                found = set()
                for entry in archive:
                    self.assertTrue(entry.isfile())
                    self.assertFalse(entry.uname or entry.gname or entry.uid or entry.gid or entry.mtime)
                    name = entry.name.removeprefix(backend.STEM+"/")
                    payload = archive.extractfile(entry).read()
                    self.assertEqual(payload, backend.metadata() if name == "PKG-INFO"
                                     else backend.content(name))
                    found.add(name)
                self.assertEqual(expected, found)

    def test_reject_unpublished_inputs(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(backend,"ROOT",Path(folder)):
            target = Path(folder) / backend.LIST
            target.parent.mkdir()
            for name in ("/outside", "../outside", ".local/draft", "tests/.hidden/file",
                         "sample.key", "trial.log", "draft.pem", "tests/../run"):
                target.write_text("0"*64 + "  " + name + "\n")
                with self.assertRaises(ValueError):
                    backend.listed()
