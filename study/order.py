"""Counterbalance first-turn menu positions on the two caller interventions."""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import itertools
import json
from pathlib import Path

from .analyze import EVIDENCE, Intervals, measurements, require, validated
from .choice import MODELS, Router, append, key, records, seal
from .integrity import episode_ok
from .loop import MENU, episode
from .replay import stable

OUT = EVIDENCE / "order"
SUMMARY = EVIDENCE / "order-summary.json"
POLICIES = ("unmanaged", "selective")
CHANGES = ("caller", "concurrent")
OFFSETS = (1, 2, 3)


def sequence(seed):
    return sorted(MENU, key=lambda action: key([seed, action]))


@lru_cache(maxsize=None)
def permutation(task, shift):
    """The hash changes only the displayed order. Keep all original protocol code."""
    base = sequence([task, 0])
    target = base[shift:] + base[:shift]
    for nonce in range(4096):
        seed = [task, 0, "rotation", shift, nonce]
        if sequence(seed) == target:
            return seed
    raise RuntimeError("menu seed search failed")


def environment():
    rows, tasks, _, design = validated()
    prefix = {(r["model"], r["task"], r["branch"], r["arm"]): r for r in rows
              if r["branch"] in CHANGES and r["arm"] in POLICIES}
    root = Path(__file__).resolve().parent
    plan = key([key(design), sorted(r["seal"] for r in prefix.values()),
                *[hashlib.sha256((root/name).read_bytes()).hexdigest()
                  for name in ("order.py", "order-protocol.md")]])
    return prefix, tasks, key(design), plan


class Rotating(Router):
    def __init__(self, family, plan, primary, read_only):
        super().__init__(family, OUT, freeze=plan, replay=read_only)
        prior = Router(family, EVIDENCE / "test", freeze=primary, replay=True)
        require(not self.cache.keys() & prior.cache.keys(), "duplicate primary inference")
        self.initial = set(prior.cache)
        self.cache.update(prior.cache)
        self.blocked.update(prior.blocked)
        self.shift = 0

    def decide(self, question, menu, seed, remaining=600):
        if seed[1] == 0:
            require(menu == MENU, "unexpected starting choices")
            seed = permutation(seed[0], self.shift)
        return super().decide(question, menu, seed, remaining=remaining)


def checked(row, plan, router, original):
    uid = row["model"], *episode_ok(row, plan, router)
    prior = original[uid]
    shift = row["shift"]
    require(shift in OFFSETS and row["original"] == prior["seal"], "rotation mismatch")
    require(row["prefix"] == prior["prefix"], "different initial state")
    require(row["outcome"]["reference"] == prior["outcome"]["reference"], "wrong target")
    base = prior["calls"][0]["menu"]
    require(row["calls"][0]["menu"] == base[shift:] + base[:shift], "wrong action order")
    return (*uid, shift)


def load_rows(path, plan, router, original):
    previous = {}
    for row in records(path):
        uid = checked(row, plan, router, original)
        require(uid not in previous, "duplicate rotation")
        previous[uid] = row
    return previous


def collect(name, replay):
    original, tasks, primary, plan = environment()
    OUT.mkdir(exist_ok=True)
    router = Rotating(name, plan, primary, replay)
    path = OUT / (name + ".episodes.jsonl")
    previous = load_rows(path, plan, router, original)
    schedule = list(itertools.product(tasks, CHANGES, POLICIES, OFFSETS))
    schedule.sort(key=lambda j: key(["rotate", j[0]["key"], *j[1:], name]))
    if replay:
        require(len(previous) == len(schedule), "incomplete rotation replay")
    try:
        for i, (task, change, policy, shift) in enumerate(schedule, 1):
            uid = name, task["key"], change, policy, shift
            if uid in previous and not replay:
                continue
            router.shift = shift
            row = episode(router, task, change, policy)
            row.update(shift=shift, original=original[uid[:-1]]["seal"])
            seal(row, plan)
            require(uid == checked(row, plan, router, original), "assignment drift")
            if replay:
                require(stable(row) == stable(previous[uid]), "replay mismatch")
            else:
                append(path, row)
            print(name, i, "of", len(schedule), "new decisions", len(router.cache)-len(router.initial),
                  flush=True)
    finally:
        router.close()


def summarize():
    original, tasks, primary, plan = environment()
    rows = [dict(r, shift=0) for r in original.values()]
    counts = {}
    for name in MODELS:
        router = Rotating(name, plan, primary, True)
        more = load_rows(OUT / (name+".episodes.jsonl"), plan, router, original)
        observed = {c["id"] for r in more.values() for c in r["calls"]}
        require(observed - router.initial == set(router.cache)-router.initial, "unaccounted call")
        counts[name] = dict(added_episodes=len(more), unique_new=len(observed-router.initial),
                            input_and_output=sum(router.cache[i]["input"]+1 for i in observed-router.initial),
                            logical_tokens=sum(r["tokens"] for r in more.values()),
                            logical_calls=sum(len(r["calls"]) for r in more.values()))
        rows.extend(more.values())
    require(not list(records(OUT / "failures.jsonl")), "unresolved worker failure")
    require(len(rows) == 4*len(original), "rotation grid in progress")
    intervals = Intervals([t["key"] for t in tasks])
    groups = {}
    for model, b, which in itertools.product(("all", *MODELS), ("all", *CHANGES), ("all", 0, *OFFSETS)):
        part = [dict(r, branch=r["branch"] + str(r["shift"])) for r in rows
                if model in ("all", r["model"]) and b in ("all", r["branch"])
                and which in ("all", r["shift"])]
        u, s = ([r for r in part if r["arm"] == name] for name in POLICIES)
        first = [r["calls"][0] for r in u]
        groups[f"{model}/{b}/{which}"] = dict(
            unmanaged=measurements(u,intervals), selective=measurements(s,intervals),
            paired=intervals.paired(s,u),
            first_position=sum(c["menu"][0]==c["action"] for c in first))
    return dict(primary=primary, plan=plan, new=counts, n=len(rows), groups=groups)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model", choices=MODELS)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--summarize", action="store_true")
    p.add_argument("--replay", action="store_true")
    opt = p.parse_args()
    if opt.model:
        collect(opt.model, opt.replay)
    else:
        result = summarize()
        data = json.dumps(result, sort_keys=True, indent=2) + "\n"
        if opt.verify:
            require(SUMMARY.read_text() == data, "rotation summary drift")
        else:
            SUMMARY.write_text(data)
        print("Verified",result["n"],"original and rotated assignments")
