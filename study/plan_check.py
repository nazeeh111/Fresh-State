"""Exercise the released optional planner on all pinned primary source trees.

The planner came after the model comparison. These checks of exact lexical
changes are separate from agent scores and do not establish behavioral safety.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from fresh_state import Workspace, Conflict
from fresh_state.index import CallIndex
from fresh_state.rename import propose
from fresh_state.edits import submit
from .choice import ROOT, key, records, append
from .design import verify, pool
from .grader import expected
from .loop import make_files
from .sources import HERE, load

OUT = ROOT / "evidence/planner.jsonl"


def direct_caller(task, sources):
    name = task["old"]
    path, = [p for p,s in sources.items() for node in ast.parse(s).body
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name]
    parts = list(Path(path).relative_to(Path(task["prefix"]).parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return (f"# Keep {name} in this comment.\nfrom {'.'.join(parts)} import {name}\n"
            f"def partner(*a, **kw):\n    return 'partner', {name}(*a, **kw)\n")


def check(task):
    original = load(task)
    caller = task["prefix"] + "/external_client.py"
    code = direct_caller(task, original)
    with tempfile.TemporaryDirectory(prefix="plan-regression-") as tmp:
        root = Path(tmp)
        make_files(root, original)
        ws = Workspace(root)
        initial = CallIndex(ws, task["old"])
        old = initial.get()
        ws.compact()
        subprocess.run([sys.executable, "-I", "-B", "-S", "-c",
                        "import sys; open(sys.argv[1], 'x').write(sys.stdin.read())", caller],
                       cwd=root, input=code, text=True, check=True)
        path = sorted(original)[0]
        try:
            initial.edit(old, {path: "out of date"})
        except Conflict:
            pass
        else:
            raise ValueError("obsolete receipt accepted")
        ws = Workspace(root)
        plan = propose(ws, task["old"], task["new"])
        work = plan["work"]
        if (work["reuse"] != sorted(original) or work["compute"] != [caller]
                or work["refresh"] or caller not in plan["changes"]):
            raise ValueError("wrong incremental work")
        current = dict(original, **{caller: code})
        reference = {p:expected(s, task["old"], task["new"])[0] for p,s in current.items()}
        proposed = {p:plan["changes"].get(p, {}).get("text", s) for p,s in current.items()}
        if reference != proposed:
            raise ValueError("wrong proposal for " + task["key"])
        submit(ws, tokens=plan["tokens"], changes=plan["changes"])
        actual = {p:(root/p).read_bytes().decode() for p in reference}
        if actual != reference:
            raise ValueError("wrong submitted bytes")
        if CallIndex(Workspace(root), task["old"]).get()["calls"]:
            raise ValueError("remaining calls")
        return dict(task=task["key"], source=task["digest"], caller=caller, tree=key(actual),
                    parsed=work["compute"], reused=len(work["reuse"]), changes=len(plan["changes"]),
                    names=sum(plan["counts"].values()), mentions=len(plan["string_mentions"]),
                    existing=len(plan["existing_target"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--replay", action="store_true")
    opt = p.parse_args()
    tasks = pool(json.loads((HERE / "sources.json").read_text()))[:verify()["clusters"]]
    known = list(records(opt.out))
    done = {r["task"]: r for r in known}
    if (len(known) != len(done) or set(done) - {t["key"] for t in tasks} or
            any(done[t["key"]]["source"] != t["digest"] for t in tasks if t["key"] in done)):
        raise ValueError("invalid planner checkpoint")
    for task in tasks:
        if task["key"] in done and not opt.replay:
            continue
        result = check(task)
        if opt.replay:
            if result != done[task["key"]]:
                raise ValueError("planner replay drift")
        else:
            append(opt.out, result)
        print("verified", task["key"], "existing files",result["reused"], flush=True)
