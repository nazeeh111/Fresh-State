"""Exploratory direct-import replay with package-level behavior checks."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from . import loop
from .analyze import EVIDENCE, Intervals, require, success, validated
from .choice import MODELS, Router, append, key, records, seal, validate_seal
from .design import pool, verify
from .integrity import episode_ok
from .replay import stable
from .run import assignments
from .sources import HERE, load

MODULES = {
    "andialbrecht--sqlparse": "sqlparse.engine.grouping",
    "pallets--click": "click._base_utils",
    "python-hyper--h11": "h11._headers",
    "more-itertools--more-itertools": "more_itertools.recipes",
    "pytest-dev--iniconfig": "iniconfig._parse",
    "Delgan--loguru": "loguru._handler",
}
OUT = EVIDENCE / "behavior.jsonl"
SUMMARY = EVIDENCE / "behavior-summary.json"
VERSION = "package-import-1"


class ImportedCaller(loop.World):
    def intervene(self, point):
        if (point, self.branch) not in {("after_index", "caller"), ("before_edit", "concurrent")}:
            return super().intervene(point)
        module = MODULES[self.task["key"]]
        symbol = self.task["old"]
        filename = self.task["prefix"] + "/external_client.py"
        contents = (f"# Keep the public spelling {symbol} in this comment.\n"
                    f"from {module} import {symbol}\n\n"
                    "def partner(*args, **kwargs):\n"
                    f"    return 'partner', {symbol}(*args, **kwargs)\n")
        if self.branch == "concurrent":
            subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                            "import sys; open(sys.argv[1],'x').write(sys.stdin.read())", filename],
                           input=contents, cwd=self.root, check=True, text=True)
        else:
            with (self.root / filename).open("x") as dest:
                dest.write(contents)
        self.extra[filename] = contents
        return True


def probe(world, original=False):
    t = world.task
    present = t["prefix"] + "/external_client.py" in world.extra
    with tempfile.TemporaryDirectory(prefix="probe-home-") as home:
        args = [sys.executable, "-I", "-B", "-S", HERE / "behavior_probe.py",
                str(Path(t["prefix"]).parent), MODULES[t["key"]],
                t["old"] if original else t["new"], "yes" if present else "no"]
        env = {"PATH": os.defpath, "HOME": home, "TMPDIR": home, "LC_ALL": "C"}
        data = subprocess.check_output(args, env=env, cwd=world.root, text=True, timeout=120)
    return json.loads(data)


def preflight():
    tasks = pool(json.loads((HERE / "sources.json").read_text()))[:verify()["clusters"]]
    selected = [t for t in tasks if t["key"] in MODULES]
    require(len(selected) == len(MODULES), "package missing")
    for t in selected:
        with tempfile.TemporaryDirectory(prefix="direct-preflight-") as tmp:
            w = ImportedCaller(t, "caller", Path(tmp))
            loop.make_files(w.root, load(t))
            w.intervene("after_index")
            result = probe(w, original=True)
            print("Baseline", t["key"], result, flush=True)
            require(result["ok"], "baseline behavior failed")
            negative = probe(w)
            require(not negative["ok"] and negative["stage"] == "definition",
                    "unchanged source passed the rename check")
            path = w.root / t["prefix"] / "external_client.py"
            path.write_text(path.read_text().replace("'partner'", "'lost'"))
            damaged = probe(w, original=True)
            require(not damaged["ok"] and damaged["stage"] == "behavior",
                    "missing collaborator tag was accepted")


def trial(router, t, branch, arm):
    grade = loop.grade

    def check(world, attempts):
        outcome = grade(world, attempts)
        outcome["probe"] = probe(world)
        return outcome

    with patch.object(loop, "World", ImportedCaller), patch.object(loop, "grade", check):
        return loop.episode(router, t, branch, arm)


def reference():
    rows, tasks, _, design = validated()
    original = {(r["model"], r["task"], r["branch"], r["arm"]): r
                for r in rows if r["task"] in MODULES}
    tasks = [t for t in tasks if t["key"] in MODULES]
    require(len(tasks) == len(MODULES), "sample drift")
    return original, tasks, key(design)


def verify_row(r, original, plan, routers):
    validate_seal(r, plan)
    uid = r["model"], *episode_ok(r, plan, routers[r["model"]])
    base = original[uid]
    require(r["baseline"] == base["seal"] and r["adapter"] == VERSION, "probe drift")
    for k in ("prefix", "calls", "tokens", "retries"):
        require(base[k] == r[k], "recorded history mismatch")
    result = r["outcome"]["probe"]
    require(result["ok"] == (result["stage"] == "passed"), "probe result drift")
    return uid


def checked(target, original, plan, routers):
    previous = {}
    for row in records(target):
        uid = verify_row(row, original, plan, routers)
        require(uid not in previous, "duplicate direct import observation")
        previous[uid] = row
    return previous


def collect(target, replay=False):
    preflight()
    original, tasks, plan = reference()
    routers = {m: Router(m, EVIDENCE / "test", replay=True, freeze=plan) for m in MODELS}
    previous = checked(target, original, plan, routers)
    if replay:
        require(set(previous) == set(original), "incomplete direct import replay")
    for model in MODELS:
        for i, (t, branch, arm) in enumerate(assignments(tasks, model), 1):
            uid = model, t["key"], branch, arm
            if uid in previous and not replay:
                continue
            row = trial(routers[model], t, branch, arm)
            row.update(baseline=original[uid]["seal"], adapter=VERSION)
            seal(row, plan)
            require(uid == verify_row(row, original, plan, routers), "wrong trajectory")
            if replay:
                require(stable(row) == stable(previous[uid]), "probe replay mismatch")
            else:
                append(target, row)
            if i % 10 == 0:
                print("verified" if replay else "recorded", model, i, "of", len(original)//len(MODELS),
                      flush=True)


def summary(target):
    original, tasks, plan = reference()
    routers = {m: Router(m, EVIDENCE / "test", replay=True, freeze=plan) for m in MODELS}
    observations = checked(target, original, plan, routers)
    require(set(observations) == set(original), "incomplete direct import sensitivity")
    rows = list(observations.values())
    intervals = Intervals([t["key"] for t in tasks])
    def both(r):
        return int(success(r) and r["outcome"]["probe"]["ok"])
    def info(part):
        return dict(n=len(part), lexical=sum(map(success, part)), joint=sum(map(both, part)),
                    stage=Counter(r["outcome"]["probe"]["stage"] for r in part),
                    failures_after_lexical=Counter(r["outcome"]["probe"]["stage"] for r in part
                                                  if success(r) and not both(r)))
    arms = {a: [r for r in rows if r["arm"] == a] for a in loop.TEST_ARMS}
    groups = {a: dict(info(part), estimate=intervals.estimate(part, both),
                      selective_minus=intervals.paired(arms["selective"], part, both))
              for a, part in arms.items()}
    return dict(n=len(rows), freeze=plan, adapter=VERSION, arms=groups, all=info(rows),
                tasks={t["key"]: info([r for r in rows if r["task"] == t["key"]]) for t in tasks},
                lexical_differences=sum(success(row) != success(original[uid])
                                        for uid, row in observations.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--summary-file", type=Path, default=SUMMARY)
    mode = parser.add_mutually_exclusive_group()
    for name in ("preflight", "summarize", "verify", "replay"):
        mode.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if args.preflight:
        preflight()
        sys.exit()
    if not args.summarize and not args.verify:
        collect(args.out, args.replay)
    data = summary(args.out)
    text = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if args.verify or args.replay:
        require(args.summary_file.read_text() == text, "probe summary drift")
    else:
        args.summary_file.write_text(text)
    print("Verified", data["n"], "direct import trajectories")
