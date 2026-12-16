"""Run one family at a time. Each prompt and episode is a durable checkpoint."""
import argparse
import itertools
import json
from pathlib import Path
import tempfile

from .choice import Router, MODELS, append, key, records, seal
from .loop import ARMS, TEST_ARMS, BRANCHES, SharedPrefix, episode
from .sources import HERE
from .design import verify, pool
from .integrity import episode_ok, expected_cells


def assignments(tasks, model):
    for task in tasks:
        block = list(itertools.product(BRANCHES, TEST_ARMS if task["split"] == "test" else ARMS))
        block.sort(key=lambda b: key(["order", task["key"], model, b]))
        for branch, arm in block:
            yield task, branch, arm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pilot", "test"))
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    tasks = [t for t in json.loads((HERE / "sources.json").read_text()) if t["split"] == args.phase]
    freeze_id = None
    if args.phase == "test":
        freeze = verify()
        freeze_id = key(freeze)
        tasks = pool(tasks)[:freeze["clusters"]]
        if key(tasks) != freeze["tasks"]:
            raise ValueError("task drift")
    directory = HERE.parent / "evidence" / args.phase
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / (args.model + ".episodes.jsonl")
    router = Router(args.model, directory, replay=args.replay, freeze=freeze_id)
    existing = {}
    allowed = expected_cells(tasks)
    for row in records(output):
        uid = episode_ok(row, freeze_id, router)
        if uid in existing or uid not in allowed:
            raise ValueError("duplicate assignment")
        existing[uid] = row
    tmp, shared = None, None
    try:
        for task, branch, arm in assignments(tasks, args.model):
            uid = task["key"], branch, arm
            if uid in existing and not args.replay:
                continue
            if args.phase == "test" and branch != "live" and (shared is None or task != shared.task):
                if tmp is not None:
                    tmp.cleanup()
                tmp = tempfile.TemporaryDirectory(prefix="fresh-prefix-")
                shared = SharedPrefix(Path(tmp.name), task)
            row = episode(router, task, branch, arm, shared if branch != "live" else None)
            if args.replay:
                previous = existing[uid]
                fields = row.keys() - {"analysis_ns", "tool_ns", "grade_ns"}
                if args.phase == "pilot":
                    # The pilot predated the pre-edit versus at-use audit and
                    # equivalent-action checks. Its original diagnostics are retired.
                    fields = {"task", "model", "arm", "branch", "prefix", "tokens", "outcome",
                              "calls", "retries", "reused", "any_reuse"}
                for field in fields:
                    if previous[field] != row[field]:
                        raise ValueError((uid, field, previous[field], row[field]))
            else:
                seal(row, freeze_id)
                episode_ok(row, freeze_id, router)
                append(output, row)
            print(*uid, row["tokens"], row["outcome"]["success"], "retry", row["retries"],
                  "decisions", len(router.cache), flush=True)
    finally:
        router.close()
        if tmp is not None:
            tmp.cleanup()


if __name__ == "__main__":
    main()
