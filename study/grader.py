"""Clean-process package grader. No files, expected edits or test outputs go to a model."""
import ast
import hashlib
import io
import json
import runpy
import sys
import tokenize
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def expected(source, old, new):
    # Apply byte-preserving edits from right to left, independently of the agent tool.
    lines = source.splitlines(keepends=True)
    locations = []
    for tok in tokenize.tokenize(io.BytesIO(source.encode()).readline):
        if tok.type == tokenize.NAME and tok.string == old:
            locations.append((tok.start[0] - 1, tok.start[1], tok.end[1]))
    for i, a, b in reversed(locations):
        lines[i] = lines[i][:a] + new + lines[i][b:]
    return "".join(lines), len(locations)


def grade(req):
    task = req["task"]
    base = Path(req["data"]).read_bytes()
    if sha(base) != task["digest"]:
        raise ValueError("wrong baseline")
    before = json.loads(base)
    before.update(req["extra"])
    root = Path(req["root"])
    observed = {p.relative_to(root).as_posix(): p.read_bytes().decode()
                for p in root.rglob("*") if p.is_file()
                and not any(k.startswith(".") for k in p.relative_to(root).parts)}
    wanted = {}
    syntax = preservation = True
    changes = 0
    misses = 0
    for p, source in before.items():
        reference, count = (expected(source, task["old"], task["new"])
                            if p.endswith(".py") else (source, 0))
        changes += count
        wanted[p] = reference
        if observed.get(p) != reference:
            if count:
                misses += 1
            if observed.get(p) != source:
                preservation = False
        if p.endswith(".py"):
            try:
                ast.parse(observed.get(p, ""))
            except SyntaxError:
                syntax = False
    preservation &= set(before) == set(observed)
    def tree(items):
        return sha(json.dumps(items, sort_keys=True, ensure_ascii=True).encode())
    # Audit the submitted plan against both instants, including rejected attempts.
    # The original tool only generates counterfactual candidates. It never
    # computes the reference or judges itself.
    transform = runpy.run_path(str(Path(__file__).with_name("actions.py")))["patch"]
    audit = []
    initial = json.loads(base)

    def fresh(names):
        for p, s in {**initial, **{n: before[n] for n in names}}.items():
            if p.endswith(".py") and s.find(task["old"]) >= 0:
                yield p

    for attempt in req["attempts"]:
        at_use = sorted(fresh(attempt["use_files"]))
        at_edit = sorted(fresh(attempt["edit_files"]))
        candidate = before.copy()
        for path in at_edit:
            candidate[path] = transform(before[path], task["old"], task["new"],
                                        attempt["action"].startswith("literal"))
        audit.append(dict(stale_at_use=attempt["paths"] != at_use,
                          stale_at_edit=attempt["paths"] != at_edit, repaired=candidate == wanted,
                          fresh_at_use=at_use, fresh_at_edit=at_edit))
    return dict(audit=audit, success=bool(changes and wanted == observed and syntax),
                preservation=preservation, syntax=syntax, missed=misses, tokens_changed=changes,
                tree=tree(observed), reference=tree(wanted),
                # Separate lexical ground truth from the substring search used in analysis.
                necessary=sorted(p for p in before if wanted[p] != before[p]))


if __name__ == "__main__":
    print(json.dumps(grade(json.load(sys.stdin))))
