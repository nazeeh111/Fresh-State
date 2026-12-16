"""Second, exploratory benchmark of two pinned components under the recorded agent loop.

The original comparison, including its model-facing code, stays frozen. The only
replacement here is the storage behind the unmanaged client's analyze/use methods.
The decision router refuses any question outside the exact recorded prompts.
"""
from __future__ import annotations

import argparse
import contextlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from . import external, loop
from .analyze import EVIDENCE, Intervals, measurements, require, validated
from .choice import MODELS, Router, append, key, records, seal, validate_seal
from .pins import EXT, PINS, check
from .replay import stable

CLIENTS = {"Unharnessed": external.Repl, "strata": external.Strata}
OUT = EVIDENCE / "native.jsonl"
SUMMARY = EVIDENCE / "native-summary.json"
VERSION = "recursive-lookup-1"


def query(old):
    # Both native clients store one cell result in the same variable.
    return ("import glob\n"
            "from pathlib import Path\n"
            "paths = {'paths': sorted(p for p in glob.glob('**/*.py', recursive=True) "
            f"if {old!r} in Path(p).read_bytes().decode('utf8')), "
            "'meta': Path('project.txt').read_text().strip()}")


def sources():
    for name in [*CLIENTS, "vestigo"]:
        check(name)
    sys.path[:0] = [str(EXT / "strata/src"), str(EXT / "vestigo/src")]


def trial(system, router, task, branch):
    # The one-shot driver is single-threaded. Scope both adapter overrides to a
    # single call and release the upstream kernel even if the grader fails.
    with contextlib.ExitStack() as clean:
        cache = Path(clean.enter_context(tempfile.TemporaryDirectory(prefix="native-store-")))
        clean.enter_context(patch.object(external, "QUERY", query(task["old"])))

        class NativeTool(loop.Tool):
            def analyze(self, *, prime=False, shared=False):
                with loop.clock(self.row, "analysis_ns"):
                    self.client = CLIENTS[system](self.root, cache)
                    clean.callback(self.client.close)
                    self.saved = self.client.first()
                for k, value in self.saved.items():
                    self.event("compute", k, value)
                return self.saved

            def use(self):
                result, hit = self.client.second()
                for k, value in result.items():
                    self.event("reuse" if hit else "refresh", k, value)
                self.saved = result
                return result, None

        clean.enter_context(patch.object(loop, "Tool", NativeTool))
        row = loop.episode(router, task, branch, "unmanaged")
    row.update(arm=system, revision=PINS[system][1], adapter=VERSION)
    return row


def reference():
    rows, tasks, _, design = validated()
    baseline = {(r["task"], r["model"], r["branch"]): r for r in rows if r["arm"] == "unmanaged"}
    arm = [r for r in rows if r["arm"] == "selective"]
    return baseline, arm, tasks, key(design)


def check_row(row, primary, plan):
    validate_seal(row, plan)
    ident = row["task"], row["model"], row["branch"]
    base = primary[ident]
    arm = row["arm"]
    require(arm in CLIENTS and row["revision"] == PINS[arm][1] and row["adapter"] == VERSION,
            "wrong native pin or adapter")
    require(row["baseline"] == base["seal"], "original trajectory changed")
    for field in ("prefix", "calls", "retries", "tokens"):
        require(row[field] == base[field], "different trajectory " + field)
    grade = row["outcome"]
    require(grade["reference"] == base["outcome"]["reference"], "different target tree")
    require(grade["success"] == (grade["tree"] == grade["reference"] and grade["syntax"]),
            "wrong grade")
    attempts = row["attempts"]
    require(all(a["applied"] for a in attempts), "unexpected guard")
    for phase in ("use", "edit"):
        stale = any(a["paths"] != a["fresh_at_" + phase] for a in attempts)
        require(row["wrong_" + phase] == stale, "stale count")
    require(row["harmful"] == any(a["reused"] and a["stale_at_edit"] and a["repaired"]
                                   and not grade["success"] for a in attempts), "harmful count")
    require(row["any_reuse"] == any(e["action"] == "reuse" for e in row["events"]), "reuse count")
    require(row["needless"] == sum(e.get("equivalent", False) for e in row["events"]), "equal count")
    return (*ident, arm)


def checked(path, primary, plan):
    complete = {}
    for r in records(path):
        uid = check_row(r, primary, plan)
        require(uid not in complete, "duplicate assignment")
        complete[uid] = r
    return complete


def collect(target, replay=False):
    primary, _, tasks, plan = reference()
    previous = checked(target, primary, plan)
    expected = len(primary)*len(CLIENTS)
    if replay:
        require(len(previous) == expected, "incomplete native records")
    sources()
    routers = {m: Router(m, EVIDENCE / "test", replay=True, freeze=plan) for m in MODELS}
    jobs = [(t, m, b, arm) for t in tasks for m in MODELS for b in loop.BRANCHES for arm in CLIENTS]
    jobs.sort(key=lambda j: key([VERSION, j[0]["key"], *j[1:]]))
    for i, (t, model, branch, system) in enumerate(jobs, 1):
        uid = t["key"], model, branch, system
        if uid in previous and not replay:
            continue
        row = trial(system, routers[model], t, branch)
        row["baseline"] = primary[uid[:3]]["seal"]
        seal(row, plan)
        require(uid == check_row(row, primary, plan), "wrong assignment")
        if replay:
            require(stable(row) == stable(previous[uid]), "changed native replay " + str(uid))
        else:
            append(target, row)
        if i % 10 == 0 or i == 1:
            print("verified" if replay else "recorded", i, "of", expected, flush=True)
    require(len(checked(target, primary, plan)) == expected, "incomplete native run")


def summary(target):
    primary, arm, tasks, plan = reference()
    rows = checked(target, primary, plan)
    require(len(rows) == len(primary)*len(CLIENTS), "incomplete native pairs")
    intervals = Intervals([t["key"] for t in tasks])
    groups = {}
    for model in ("all", *MODELS):
        for branch in ("all", *loop.BRANCHES):
            def matches(row):
                return model in ("all", row["model"]) and branch in ("all", row["branch"])
            selected = [r for r in arm if matches(r)]
            group = {}
            for name in CLIENTS:
                members = [r for r in rows.values() if r["arm"] == name and matches(r)]
                group[name] = measurements(members, intervals, grid=branch == "all")
                group[name]["selective_minus"] = intervals.paired(selected, members)
            groups[f"{model}/{branch}"] = group
    return dict(n=len(rows), repositories=len(tasks), freeze=plan, adapter=VERSION, groups=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--summary-file", type=Path, default=SUMMARY)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", action="store_true", help="repeat all native calls and clean grades")
    mode.add_argument("--summarize", action="store_true", help="regenerate aggregates offline")
    mode.add_argument("--verify", action="store_true", help="verify aggregates without upstream code")
    args = parser.parse_args()
    if not args.summarize and not args.verify:
        collect(args.out, args.replay)
    result = summary(args.out)
    text = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.verify or args.replay:
        require(args.summary_file.read_text() == text, "native aggregate drift")
    else:
        args.summary_file.write_text(text)
    print("Verified", result["n"], "native trajectories")
