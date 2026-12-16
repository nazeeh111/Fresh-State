"""Replay complete model × repository blocks. Resume after each verified episode."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile

from .choice import ROOT, MODELS, Router, append, key, records
from .design import pool, verify
from .integrity import episode_ok, expected_cells
from .loop import episode, SharedPrefix
from .run import assignments

VARIABLE = {"analysis_ns", "tool_ns", "grade_ns", "freeze", "seal"}


def stable(row):
    return {k:v for k,v in row.items() if k not in VARIABLE}


def replay(source, log, *, complete_only=False):
    design = verify()
    freeze_id = key(design)
    tasks = pool(json.loads((ROOT / "study/sources.json").read_text()))[:design["clusters"]]
    allowed = expected_cells(tasks)
    log.parent.mkdir(exist_ok=True, parents=True)
    previous = {}
    for receipt in records(log):
        uid = receipt["seal"]
        if uid in previous or receipt["freeze"] != freeze_id:
            raise ValueError("foreign or repeated replay receipt")
        previous[uid] = receipt["observed"]
    assigned = {}
    for model in MODELS:
        router = Router(model, source, replay=True, freeze=freeze_id)
        current = {}
        for r in records(source / (model+".episodes.jsonl")):
            k = episode_ok(r, freeze_id, router)
            if k in current or k not in allowed:
                raise ValueError("unexpected episode")
            current[k] = r
            assigned[r["seal"]] = key(stable(r))
        if not complete_only and set(current) != allowed:
            raise ValueError("incomplete evidence")
        for t in tasks:
            expected = expected_cells([t])
            if not expected.issubset(current):
                print("incomplete", model, t["key"], flush=True)
                continue
            if all(current[uid]["seal"] in previous for uid in expected):
                continue
            with tempfile.TemporaryDirectory(prefix="fresh-replay-") as scratch:
                common = SharedPrefix(Path(scratch), t)
                for task, branch, arm in assignments([t], model):
                    row = current[task["key"], branch, arm]
                    if row["seal"] in previous:
                        continue
                    out = episode(router, task, branch, arm, common if branch != "live" else None)
                    if stable(out) != stable(row):
                        changed = [k for k in stable(out).keys() | stable(row).keys()
                                   if stable(row).get(k) != stable(out).get(k)]
                        raise ValueError((task["key"], model, branch, arm, changed))
                    stamp = dict(freeze=freeze_id, seal=row["seal"], observed=key(stable(out)))
                    append(log, stamp)
                    previous[stamp["seal"]] = stamp["observed"]
                print("replayed", model, t["key"], len(previous), flush=True)
    if any(assigned.get(k) != v for k,v in previous.items()):
        raise ValueError("receipt drift")
    if not complete_only and previous != assigned:
        raise ValueError("not all episodes replayed")
    print("verified", len(previous), "of",design["planned_episodes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / "evidence/test")
    parser.add_argument("--log", type=Path, default=ROOT / ".local/replay.jsonl")
    parser.add_argument("--complete-blocks-only", action="store_true",
                        help="check the available complete blocks and report missing ones")
    opt = parser.parse_args()
    replay(opt.source, opt.log, complete_only=opt.complete_blocks_only)
