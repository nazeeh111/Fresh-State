"""Reproduce one import failure and apply a separately reviewed export repair.

This is a release regression check, outside all agent scores. The second
change intentionally goes beyond the strict no-string-edit lexical task.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import tempfile

from fresh_state import Workspace
from fresh_state.edits import submit
from fresh_state.rename import propose
from .behavior import ImportedCaller, probe
from .choice import ROOT, key
from .loop import make_files
from .sources import HERE, load

OUT = ROOT / "evidence/export-check.json"
MODULE = "more_itertools/recipes.py"


def run():
    task, = [t for t in json.loads((HERE/"sources.json").read_text())
             if t["key"] == "more-itertools--more-itertools"]
    with tempfile.TemporaryDirectory(prefix="reviewed-export-") as tmp:
        root = Path(tmp)
        make_files(root, load(task))
        state = ImportedCaller(task, "caller", root)
        state.intervene("after_index")
        baseline = probe(state, original=True)
        ws = Workspace(root)
        plan = propose(ws, task["old"], task["new"])
        submit(ws, tokens=plan["tokens"], changes=plan["changes"])
        strict = probe(state)
        if not baseline["ok"] or strict != {"ok":False, "stage":"import", "error":"AttributeError"}:
            raise ValueError("preconditions changed")
        # A new receipt for the actual post-rename source. Review only the
        # direct string in this one pinned __all__ list. Do not touch docstrings.
        ws.run(f"export_source = read({MODULE!r})")
        actual = ws.get("export_source")
        src = actual["value"]
        member, = [e for n in ast.parse(src).body if isinstance(n, ast.Assign)
                   and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "__all__"
                   and isinstance(n.value, (ast.List, ast.Tuple))
                   for e in n.value.elts if isinstance(e, ast.Constant) and e.value == task["old"]]
        if plan["exports"] != {MODULE: [member.lineno]}:
            raise ValueError("expected an explicit export warning")
        lines = src.splitlines(keepends=True)
        i = member.lineno - 1
        if lines[i].count(task["old"]) != 1:
            raise ValueError("ambiguous export line")
        lines[i] = lines[i].replace(task["old"], task["new"])
        reviewed = "".join(lines)
        submit(ws, tokens={"export_source": actual["token"]},
               changes={MODULE: {"before":actual["proof"]["file:"+MODULE], "text":reviewed}})
        repaired = probe(state)
        if not repaired["ok"] or (root/MODULE).read_bytes() != reviewed.encode():
            raise ValueError("export repair failed")
        return dict(task=task["key"], commit=task["commit"], source=task["digest"],
                    original=baseline, lexical=strict, export_lines=plan["exports"],
                    reviewed=repaired, lexical_digest=key(src), reviewed_digest=key(reviewed))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = run()
    content = json.dumps(result, sort_keys=True, indent=2)+"\n"
    if args.verify:
        if OUT.read_text() != content:
            raise ValueError("export repair replay drift")
    else:
        OUT.write_text(content)
    print(content)
