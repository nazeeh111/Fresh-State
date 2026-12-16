"""Measure the cost of three index lifetimes on the frozen packages, without inference."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import resource
from statistics import median
import subprocess
import sys
import tempfile
import time

from fresh_state import Workspace
from fresh_state.index import CallIndex
from .choice import ROOT, append, key, records
from .design import pool, verify
from .loop import make_files
from .sources import HERE, load

STAGES = ("cold", "unchanged", "docs", "new_noncaller", "new_caller", "modified")
RUNNERS = ("script", "whole", "file")
OUT = ROOT / "evidence/granularity.jsonl"


def cpu():
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time_ns() + round(1e9 * (children.ru_utime + children.ru_stime))


def sample(task, trial):
    original = load(task)
    name = task["old"]
    rows = []
    with tempfile.TemporaryDirectory(prefix="fresh-ast-") as tmp:
        root = Path(tmp)
        make_files(root, original)
        whole, per_file = Workspace(root, "whole"), Workspace(root, "file")
        for phase in STAGES:
            if phase == "docs":
                (root / "release.md").write_text("Review the packaging change.\n")
            if phase == "new_noncaller":
                (root / "notes_example.py").write_text("# Another Python module.\n")
            if phase == "new_caller":
                (root / "late_client.py").write_text(f"result = {name}(10)\n")
            if phase == "modified":
                (root / "late_client.py").write_text(f"# added by collaborator\nresult = {name}(9)\n")
            count = len(list(root.rglob("*.py")))
            output = {}
            for runner in sorted(RUNNERS, key=lambda r: key([trial, task["key"], phase, r])):
                start, work = time.monotonic_ns(), cpu()
                if runner == "script":
                    command = [sys.executable, "-I", "-S", "-B", HERE / "fresh_calls.py", name]
                    all_paths = json.loads(subprocess.check_output(command, cwd=root))
                    result = {p: v for p, v in all_paths.items() if v}
                    parsed = len(all_paths)
                elif runner == "whole":
                    if phase == "cold":
                        whole.run(f'result = {{p: call_lines(read(p), {name!r}) for p in glob("**/*.py")}}')
                    saved = whole.get("result")
                    result = {p: v for p, v in saved["value"].items() if v}
                    parsed = count if phase == "cold" or saved["events"][-1]["action"] == "refresh" else 0
                else:
                    r = CallIndex(Workspace(root, "file"), name).get()
                    result = r["calls"]
                    parsed = len(r["work"]["compute"]) + len(r["work"]["refresh"])
                used, elapsed = cpu() - work, time.monotonic_ns() - start
                output[runner] = result
                rows.append(dict(stage=phase, engine=runner, parsed=parsed, files=count, hits=len(result),
                                 cpu_ns=used, wall_ns=elapsed, digest=key(result)))
            if not output["script"] == output["whole"] == output["file"]:
                raise RuntimeError((task["key"], trial, phase, "not fresh-equivalent"))
    return dict(task=task["key"], trial=trial, source=task["digest"], rows=rows)


def summarize(data):
    groups = defaultdict(list)
    for run in data:
        expected = {(stage,r) for stage in STAGES for r in RUNNERS}
        if len(run["rows"]) != len(expected) or {(e["stage"], e["engine"]) for e in run["rows"]} != expected:
            raise ValueError("incomplete runtime measurements")
        for stage in STAGES:
            if len({e["digest"] for e in run["rows"] if e["stage"] == stage}) != 1:
                raise ValueError("different results")
        for row in run["rows"]:
            groups[run["task"], row["stage"], row["engine"]].append(row)
    result = {}
    tasks = sorted({k[0] for k in groups})
    for stage in STAGES:
        by_engine = {}
        for engine in RUNNERS:
            obs = [groups[t, stage, engine] for t in tasks]
            if any(len(r) != 3 for r in obs):
                raise ValueError("missing repetitions")
            by_engine[engine] = dict(
                median_cpu_ms=median(median(r["cpu_ns"] for r in group) for group in obs) / 1e6,
                median_wall_ms=median(median(r["wall_ns"] for r in group) for group in obs) / 1e6,
                parsed=sum(median(r["parsed"] for r in group) for group in obs),
                files=sum(median(r["files"] for r in group) for group in obs))
        ratios = []
        for t in tasks:
            full = median(r["cpu_ns"] for r in groups[t,stage,"whole"])
            split = median(r["cpu_ns"] for r in groups[t,stage,"file"])
            ratios.append(full / split)
        by_engine["median_whole_over_file"] = median(ratios)
        by_engine["faster_files"] = sum(v > 1 for v in ratios)
        result[stage] = by_engine
    return result


def validate(data, tasks):
    expected = {(t["key"], i) for t in tasks for i in range(3)}
    if len(data) != len(expected) or {(row["task"],row["trial"]) for row in data} != expected:
        raise ValueError("missing or duplicated runtime block")
    digests = {t["key"]:t["digest"] for t in tasks}
    if any(digests[row["task"]] != row["source"] for row in data):
        raise ValueError("input drift")
    return summarize(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--summary", action="store_true")
    options = parser.parse_args()
    design = verify()
    tasks = pool(json.loads((HERE / "sources.json").read_text()))[:design["clusters"]]
    if not options.summary:
        complete = {(r["task"],r["trial"]) for r in records(options.out)}
        for rep in range(3):
            for t in tasks:
                if (t["key"],rep) in complete:
                    continue
                row = sample(t, rep)
                append(options.out, row)
                print(rep, t["key"], flush=True)
    print(json.dumps(validate(list(records(options.out)), tasks), indent=2))
