"""Turn disjoint pilots into a fixed sample, policy and cost threshold."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
from statistics import mean, stdev, NormalDist

from .choice import key, records, MODELS, ROOT
from .loop import ARMS, BRANCHES, TEST_ARMS, LIMIT, TOKEN_LIMIT

HERE = ROOT / "study"
PILOT = ROOT / "evidence/pilot"
SPEC = HERE / "freeze.json"


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pool(manifest):
    return sorted((r for r in manifest if r["split"] == "test"),
                  key=lambda r: key(["20261216", r["slug"]]))


def planning():
    manifest = json.loads((HERE / "sources.json").read_text())
    pilots = [r for r in manifest if r["split"] == "pilot"]
    unseen = pool(manifest)
    if len(set(t["slug"].casefold() for t in manifest)) != len(manifest) or len(pilots) != 5:
        raise ValueError("overlap or unexpected pilot count")
    trial = {}
    for m in MODELS:
        for row in records(PILOT / (m + ".episodes.jsonl")):
            uid = row["task"], m, row["branch"], row["arm"]
            if uid in trial or m != row["model"]:
                raise ValueError("duplicate or misplaced episode")
            trial[uid] = row
    expected = itertools.product([r["key"] for r in pilots], MODELS, BRANCHES, ARMS)
    if set(expected) != set(trial):
        raise ValueError("incomplete pilot blocks")

    def arm_cost(arm):
        return mean(r["tool_ns"] + sum(c["ns"] for c in r["calls"])
                    for r in trial.values() if r["arm"] == arm) / 1e9

    def completion(task, arm):
        return mean(int(trial[task, m, b, arm]["outcome"]["success"])
                    for m in MODELS for b in BRANCHES)

    effects = [completion(t["key"], "selective") - completion(t["key"], "unmanaged")
               for t in pilots]
    p = mean(completion(t["key"], "unmanaged") for t in pilots)
    c0, c1 = arm_cost("unmanaged"), arm_cost("selective")
    # Equal expected successes per estimated serial second requires p1 >= p0 * C1/C0.
    # Operational floor: save at least one extra task per 20, round up to 2.5 points.
    delta = max(.05, math.ceil(40 * p * (c1 / c0 - 1)) / 40)
    # 10th percentile, chi-square(4). A conservative planning input with five blocks.
    lo, hi = 0., 20.
    for _ in range(100):
        x = (lo + hi) / 2
        if 1.0 - math.exp(-x/2) * (1 + x/2) < .10:
            lo = x
        else:
            hi = x
    upper = stdev(effects) * math.sqrt(4 / hi)
    sigma = max(.20, upper)
    z = NormalDist().inv_cdf(.975) + NormalDist().inv_cdf(.8)
    target = max(24, math.ceil((z * sigma / delta)**2))
    n = min(len(unseen), target)
    measured_files = [HERE / name for name in (
        "actions.py", "integrity.py", "loop.py", "choice.py", "choice.cpp", "grader.py", "run.py", "scan.py", "sources.py",
        "sources.json", "protocol.md", "design.py")]
    measured_files += [ROOT / "src/fresh_state" / name for name in
                       ("engine.py", "__init__.py", "files.py", "storage.py", "language.py")]
    measured_files += sorted(PILOT.glob("*.jsonl"))
    return dict(clusters=n, available=len(unseen), target=target, tasks=key(unseen[:n]),
                planned_episodes=n * len(BRANCHES) * len(MODELS) * len(TEST_ARMS),
                pilot_episodes=len(trial), pilot_effects=effects,
                pilot_cost_seconds=dict(unmanaged=c0, selective=c1),
                pilot_reference_completion=p, pilot_cluster_sd=stdev(effects),
                planning_sd=sigma, useful_absolute_change=delta, arms=list(TEST_ARMS),
                branches=list(BRANCHES), max_decisions=LIMIT, max_total_tokens=TOKEN_LIMIT,
                model_sha256=MODELS, decoding="greedy one-token, no reasoning generation",
                primary="selective minus unmanaged, all assigned branches and models equally weighted",
                policy="validate on use and pre-write, refresh only provably pure stale dependencies, refuse unknown",
                intervals="paired cluster percentile 95%, 20000 resamples, seed 20261216",
                files={str(p.relative_to(ROOT)): file_hash(p) for p in measured_files})


def verify():
    expected = json.loads(SPEC.read_text())
    if planning() != expected:
        raise ValueError("frozen comparison drift")
    return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--verify", action="store_true")
    opts = parser.parse_args()
    result = verify() if opts.verify else planning()
    if opts.freeze:
        if (ROOT / "evidence/test").exists():
            raise ValueError("held-out data already exist")
        with SPEC.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    print(json.dumps({k: v for k, v in result.items() if k != "files"}, indent=2))
