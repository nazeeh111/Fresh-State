"""Verify a cleanly installed CLI over two independently launched upstream REPLs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .choice import ROOT
from .external import Repl
from .pins import check


def scenario(binary):
    check("Unharnessed")
    setup = (ROOT / "examples/repl_client.py").read_text()
    setup += f"\nfresh = connect({str(binary.resolve())!r}, '.', 'review')\n"
    with tempfile.TemporaryDirectory(prefix="fresh-repl-") as tmp:
        root = Path(tmp) / "source"
        root.mkdir()
        (root / "a.py").write_text("rate(3)\n")
        (root / "factor").write_text("6")
        first = Repl(root, root.parent)
        try:
            first.execute(setup)
            first.execute('fresh("run", code="def twice(x):\\n    return 2*x\\nstable=twice(int(read(\'factor\')))")')
            initial = first.execute('fresh("callers", symbol="rate")')
            stable = first.execute('fresh("get",name="stable")')
        finally:
            first.close()
        subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                        "open('b.py','x').write('rate(4) # partner')"], cwd=root, check=True)
        second = Repl(root, root.parent)
        try:
            second.execute(setup)
            value = second.execute('fresh("run",code="twice(6)")')
            state = second.execute('fresh("get",name="stable")')
            if value["value"] != 12 or state["token"] != stable["token"]:
                raise RuntimeError("lost restored value")
            changes = {"a.py":{"before":initial["proof"]["file:a.py"], "text":"changed(3)\n"}}
            check_old = (
                "try:\n"
                f"    fresh('edit', tokens={initial['tokens']!r}, changes={changes!r})\n"
                "except RuntimeError as exc:\n"
                "    rejected = 'Conflict' in str(exc)\n"
                "else:\n"
                "    rejected = False\n"
                "rejected")
            if not second.execute(check_old):
                raise RuntimeError("old plan accepted")
            new = second.execute('fresh("callers", symbol="rate")')
            if new["calls"] != {"a.py":[1], "b.py":[1]} or new["work"]["reuse"] != ["a.py"]:
                raise RuntimeError("restored call index")
            second.execute('''report=fresh("callers",symbol="rate")
edits={p: {"before":report["proof"]["file:"+p], "text":Path(p).read_text().replace("rate(", "changed(")}
       for p in report["calls"]}
fresh("edit",tokens=report["tokens"],changes=edits)''')
        finally:
            second.close()
        result = {p.name:p.read_text() for p in root.glob("*.py")}
        if result != {"a.py":"changed(3)\n","b.py":"changed(4) # partner"}:
            raise RuntimeError("unexpected edits")
        return dict(kernels=2, stable=state["value"], refused=True, work=new["work"], files=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    print(json.dumps(scenario(parser.parse_args().binary), sort_keys=True))
