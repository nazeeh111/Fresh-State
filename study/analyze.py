"""Regenerate aggregate evidence offline. Refuse partial or modified blocks."""
from __future__ import annotations

import argparse
import collections
import csv
from functools import lru_cache
import io
import json
from operator import itemgetter
import random
from statistics import fmean, median

from .choice import MODELS, ROOT, Router, key, records
from .design import verify, pool
from .integrity import complete, episode_ok
from .loop import ARMS, BRANCHES, TEST_ARMS
from .live_tasks import TASKS
from .pins import PINS

EVIDENCE = ROOT / "evidence"
TOKEN_CAPS = (100, 150, 200, 250, 300, 400, 500, 600)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def success(row):
    return int(row["outcome"]["success"])


def serial(row):
    return (row["tool_ns"] + sum(c["ns"] for c in row["calls"])) / 1e9


def quantile(data, p):
    pos = (len(data)-1) * p
    i = int(pos)
    return data[i] + (data[min(i+1, len(data)-1)]-data[i]) * (pos-i)


class Intervals:
    """All metrics share the same resampled repository indices."""
    def __init__(self, tasks, draws=20000, seed=20261216):
        self.ids = sorted(tasks)
        self.n = len(tasks)
        rng = random.Random(seed)
        self.take = [itemgetter(*rng.choices(range(self.n), k=self.n)) for _ in range(draws)]
        self.samples = draws

    @lru_cache(maxsize=None)
    def vector(self, xs):
        require(len(xs) == self.n, "cluster vector mismatch")
        estimate = fmean(xs)
        if min(xs) == max(xs):
            return [estimate, estimate, estimate]
        values = sorted(sum(sample(xs)) / self.n for sample in self.take)
        return [estimate, quantile(values, .025), quantile(values, .975)]

    def estimate(self, rows, fn):
        groups = collections.defaultdict(list)
        for r in rows:
            groups[r["task"]].append(fn(r))
        require(set(groups) == set(self.ids) and len(set(map(len, groups.values()))) == 1,
                "incomplete repository strata")
        return self.vector(tuple(fmean(groups[k]) for k in self.ids))

    def paired(self, a, b, fn=success):
        def uid(r):
            return r["task"], r["branch"], r["model"]
        control = {uid(r):r for r in b}
        require(set(map(uid, a)) == set(control) and len(a) == len(b) == len(control),
                "contrast not paired")
        def diff(row):
            return fn(row) - fn(control[uid(row)])
        values = [diff(r) for r in a]
        return dict(delta=self.estimate(a, diff), wins=sum(x > 0 for x in values),
                    losses=sum(x < 0 for x in values),
                    discordant_repos=len({r["task"] for r in a if diff(r) != 0}))


def measurements(rows, intervals, grid=False):
    point = lambda fn: intervals.estimate(rows, fn)
    metric = dict(n=len(rows), passed=sum(map(success, rows)), completion=point(success),
                  zero_reuse=sum(not r["any_reuse"] for r in rows),
                  no_path_reuse=sum(not r["reused"] for r in rows),
                  no_opportunity=sum(not any(e["action"] == "compute" for e in r["events"])
                                     for r in rows),
                  wrong_use=sum(r["wrong_use"] for r in rows),
                  wrong_edit=sum(r["wrong_edit"] for r in rows),
                  harmful=sum(r["harmful"] for r in rows),
                  interventions=sum(not a["applied"] for r in rows for a in r["attempts"]),
                  retries=sum(r["retries"] for r in rows),
                  retry_successes=sum(success(r) for r in rows if r["retries"]),
                  failed_preservation=sum(not r["outcome"]["preservation"] for r in rows),
                  recomputed=sum(r["refreshes"] for r in rows),
                  equal=sum(r["needless"] for r in rows),
                  tokens=point(lambda r:r["tokens"]), tools=point(lambda r:r["tool_ns"] / 1e9),
                  calls=fmean(len(r["calls"]) for r in rows), serial=point(serial),
                  median_tools=median(r["tool_ns"] / 1e9 for r in rows))
    if grid:
        metric["by_token"] = {str(cap): point(lambda r: success(r) if r["tokens"] <= cap else 0)
                              for cap in TOKEN_CAPS}
        metric["by_step"] = {str(cap): point(lambda r: success(r) if len(r["calls"]) <= cap else 0)
                             for cap in (1, 2, 3)}
        for name, fn in (("harmful_rate", lambda r:int(r["harmful"])),
                         ("no_reuse_rate", lambda r:int(not r["any_reuse"])),
                         ("mean_equal", lambda r:r["needless"]),
                         ("mean_retries", lambda r:r["retries"])):
            metric[name] = point(fn)
    return metric


def summarize(rows, intervals, *, detailed=False):
    groups = {a:[r for r in rows if r["arm"] == a] for a in TEST_ARMS}
    baseline = groups["selective"]
    arms = {a:measurements(arm, intervals, detailed) for a,arm in groups.items()}
    comparisons = {name: intervals.paired(baseline, arm)
                   for name, arm in groups.items() if name != "selective"}
    for name, arm in groups.items():
        if name != "selective":
            comparisons[name]["tool_delta"] = intervals.paired(
                baseline, arm, lambda r:r["tool_ns"] / 1e9)["delta"]
            comparisons[name]["token_delta"] = intervals.paired(
                baseline, arm, lambda r:r["tokens"])["delta"]
            comparisons[name]["serial_delta"] = intervals.paired(baseline, arm, serial)["delta"]
    return dict(arms=arms, selective_minus=comparisons)


def validated():
    freeze = verify()
    tasks = pool(json.loads((ROOT / "study/sources.json").read_text()))[:freeze["clusters"]]
    rows, charges, seal = [], {}, key(freeze)
    for model in MODELS:
        router = Router(model, EVIDENCE / "test", replay=True, freeze=seal)
        family = list(records(EVIDENCE / "test" / (model + ".episodes.jsonl")))
        for row in family:
            episode_ok(row, seal, router)
            attempts = row["attempts"]
            for a in attempts:
                require(a["stale_at_use"] == (a["paths"] != a["fresh_at_use"]), "use label")
                require(a["stale_at_edit"] == (a["paths"] != a["fresh_at_edit"]), "edit label")
            require(row["harmful"] == any(a["reused"] and a["applied"] and a["stale_at_edit"]
                                            and a["repaired"] and not success(row) for a in attempts),
                    "counterfactual mismatch")
            require(row["wrong_use"] == any(a["stale_at_use"] for a in attempts), "use mismatch")
            require(row["wrong_edit"] == any(a["stale_at_edit"] and a["applied"] for a in attempts),
                    "application mismatch")
            last, equal, total = {}, 0, 0
            for e in row["events"]:
                name = e["name"]
                if e["action"] in ("rescan", "refresh") and name in last:
                    total += 1
                    equal += (e["digest"] == last[name])
                last[name] = e["digest"]
            require((total, equal) == (row["refreshes"], row["needless"]), "refresh count")
            require(row["any_reuse"] == any(e["action"] == "reuse" for e in row["events"]),
                    "reuse count")
        ids = {d["id"] for r in family for d in r["calls"]}
        require(ids == set(router.cache), "unassigned model output")
        charges[model] = dict(unique=len(ids), logical=sum(len(r["calls"]) for r in family),
                              logical_tokens=sum(r["tokens"] for r in family),
                              physical_tokens=sum(c["input"] + 1 for c in router.cache.values()),
                              measured_model_seconds=sum(c["ns"] for c in router.cache.values()) / 1e9,
                              max_cost=max(r["tokens"] for r in family),
                              refused=sum("exhausted" in r for r in family),
                              first_option=sum(c["action"] == c["menu"][0] for r in family
                                               for c in r["calls"]))
        rows.extend(family)
    complete(rows, tasks)
    require(len(rows) == freeze["planned_episodes"], "wrong sample size")
    require(not list(records(EVIDENCE / "test/failures.jsonl")), "unresolved inference failures")
    return rows, tasks, charges, freeze


def supplements():
    components = list(records(EVIDENCE / "components.jsonl"))
    cases = ("unchanged", "irrelevant", "matching_no_call", "changed_file", "new_caller", "concurrent")
    systems = {}
    require(len(components) == 36, "component sample incomplete")
    for name in ("Unharnessed", "strata"):
        own = [r for r in components if r["system"] == name and r["pin"] == PINS[name][1]]
        require({(r["trial"],r["case"]) for r in own} ==
                {(i,b) for i in range(3) for b in cases}, "component drift")
        systems[name] = {}
        for b in cases:
            s = [r for r in own if r["case"] == b]
            systems[name][b] = {k:sum(bool(r[k]) for r in s) for k in ("success","hit","wrong_at_use","needless")}
            systems[name][b]["median_ms"] = median(r["use_ns"] for r in s)/1e6
    shifts, live = {}, {}
    for m in MODELS:
        rows = list(records(EVIDENCE / "shift" / (m + ".episodes.jsonl")))
        require(len(rows) == 12 and {(r["arm"], r["shifted"]) for r in rows} ==
                {(a, b) for a in ARMS for b in [False, True]}, "shift sample incomplete")
        require(len({r["prefix"] for r in rows}) == 1, "shift prefixes differ")
        router = Router(m, EVIDENCE / "shift", replay=True)
        for row in rows:
            for c in row["calls"]:
                logits = router.cache[c["id"]]["logits"]
                require(c["action"] == c["menu"][max(range(len(logits)), key=logits.__getitem__)],
                        "shift action")
            verdict = row["outcome"]
            require(verdict["p2p"]["n"] == 59 and verdict["f2p"]["n"] == 1, "shift test count")
        shifts[m] = {a:{("shift" if r["shifted"] else "clean"):
                         dict(passed=r["outcome"]["success"], stale=r["stale_position"],
                              action=r["calls"][0]["action"], p2p=r["outcome"]["p2p"]["passed"])
                         for r in rows if r["arm"] == a} for a in ARMS}
        rows = list(records(EVIDENCE / "live" / (m + ".episodes.jsonl")))
        require(len(rows) == 2*len(TASKS) and {(r["arm"], r["task"]) for r in rows} ==
                {(a, t[0]) for a in ("fresh", "selective") for t in TASKS}, "live sample incomplete")
        answers = {r["id"]:r for r in records(EVIDENCE / "live" / (m + ".generation.jsonl"))}
        for r in rows:
            require(r["tokens"] == sum(answers[c]["input"]+answers[c]["output"] for c in r["calls"])
                    <= 900 and len(r["calls"]) <= 3, "free generation accounting")
        live[m] = {}
        for a in ("fresh", "selective"):
            part = [r for r in rows if r["arm"] == a]
            live[m][a] = dict(n=len(part), passed=sum(r["grade"]["success"] for r in part),
                              edited=sum(r["edited"] for r in part),
                              invalid=sum(r["grade"]["rejected"] for r in part),
                              retries=sum(r["retries"] for r in part),
                              no_reuse=sum(not r["reused"] for r in part),
                              tokens=sum(r["tokens"] for r in part))
    return dict(components=systems, shift=shifts, live=live)


def table(data):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["family", "condition", "arm", "n", "pass", "completion", "low", "high",
                     "no_reuse", "no_path_reuse", "stale_use", "stale_edit", "harmful", "rebuilds",
                     "equal", "retries", "mean_tokens", "tool_s", "estimated_serial_s"])
    for group, values in data["groups"].items():
        for arm, m in values["arms"].items():
            writer.writerow([*group.split("/"), arm, m["n"], m["passed"], *m["completion"],
                             m["zero_reuse"], m["no_path_reuse"], m["wrong_use"], m["wrong_edit"],
                             m["harmful"], m["recomputed"], m["equal"], m["retries"],
                             m["tokens"][0], m["tools"][0], m["serial"][0]])
    return out.getvalue()


def analyze():
    rows, tasks, charges, freeze = validated()
    separate = supplements()
    intervals = Intervals([t["key"] for t in tasks])
    data = dict(groups={}, charges=charges, freeze=key(freeze), n=len(rows), repositories=len(tasks),
                upper_zero_discordance=1-.05**(1/len(tasks)), **separate)
    for model in ("all", *MODELS):
        for condition in ("all", *BRANCHES):
            part = [r for r in rows if model in ("all", r["model"])
                    and condition in ("all", r["branch"])]
            data["groups"][model + "/" + condition] = summarize(part, intervals,
                                                                   detailed=(condition == "all"))
    # Exploratory standardization to different frequencies of caller changes.
    # Preserve each package, model and branch within the resampled cluster.
    affected = {"caller", "concurrent"}
    data["mixtures"] = []
    for share in (0., .1, .2, .3, .4, .5, .6, .7, .8, .9, 1.):
        def weighted(row):
            mass = share / 2 if row["branch"] in affected else (1-share) / 3
            return len(BRANCHES) * mass * success(row)
        policies = {a:[r for r in rows if r["arm"] == a] for a in TEST_ARMS}
        data["mixtures"].append(dict(
            share=share,
            differences={a:intervals.paired(policies["selective"], policies[a], weighted)["delta"]
                         for a in ("unmanaged", "fresh", "fresh_guard")}))
    # Exploratory time-matched sensitivity. The reference comes from the pilot.
    # Charge every logical invocation even if the same prompt was shared.
    data["serial_sensitivity"] = []
    baseline = freeze["pilot_cost_seconds"]["unmanaged"]
    for scale in (1, 2, 4):
        cap = baseline * scale
        by_arm = {a:[r for r in rows if r["arm"] == a] for a in TEST_ARMS}
        def affordable(row):
            return success(row) if serial(row) <= cap else 0
        data["serial_sensitivity"].append(dict(seconds=cap,
            completion={a:intervals.estimate(rr,affordable) for a,rr in by_arm.items()},
            selective_minus={a:intervals.paired(by_arm["selective"],by_arm[a],affordable)
                             for a in ("unmanaged", "fresh_guard")}))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    final = analyze()
    for name, text in (("summary.json", json.dumps(final, sort_keys=True, indent=2) + "\n"),
                       ("results.csv", table(final))):
        path = EVIDENCE / name
        if args.verify:
            require(path.read_text() == text, name + " differs")
        else:
            path.write_text(text)
    print("Assignments", final["n"], "repositories", final["repositories"])
    print(json.dumps(final["groups"]["all/all"]["selective_minus"], indent=2))
