"""Exploratory throughput under measured spend and attribution of paired wins."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json

from .analyze import EVIDENCE, Intervals, require, success, quantile, validated
from .choice import MODELS, key
from .loop import TEST_ARMS

OUTPUT = EVIDENCE / "efficiency.json"
SCALES = {"tokens": 10_000, "serial_ns": 1_000_000_000_000}


def rollup(rows, names):
    """Keep integer costs until division. Both zero-success and retried trials enter."""
    total = defaultdict(Counter)
    for row in rows:
        c = total[row["task"]]
        c["trials"] += 1
        c["passes"] += success(row)
        c["tokens"] += row["tokens"]
        c["serial_ns"] += row["tool_ns"] + sum(q["ns"] for q in row["calls"])
    require(set(names) == set(total) and len({r["trials"] for r in total.values()}) == 1,
            "unbalanced clusters")
    return {k: tuple(total[n][k] for n in names) for k in ("passes", *SCALES)}


def draws(totals, cost, sample):
    numerator, denominator = totals["passes"], totals[cost]
    require(min(denominator) > 0, "zero-cost block")
    rate = SCALES[cost]
    original = rate * sum(numerator) / sum(denominator)
    boot = [rate * sum(pick(numerator)) / sum(pick(denominator)) for pick in sample.take]
    return original, boot


def estimate(actual, values):
    ordered = sorted(values)
    return [actual, quantile(ordered, .025), quantile(ordered, .975)]


def efficiency(rows, sample):
    total = {a: rollup([r for r in rows if r["arm"] == a], sample.ids) for a in TEST_ARMS}
    output = {}
    for cost in SCALES:
        estimates, contrasts = {}, {}
        x, xs = draws(total["selective"], cost, sample)
        estimates["selective"] = estimate(x, xs)
        for a in TEST_ARMS:
            if a == "selective":
                continue
            y, ys = draws(total[a], cost, sample)
            estimates[a] = estimate(y, ys)
            contrasts[a] = estimate(x-y, [p-q for p, q in zip(xs, ys, strict=True)])
        output[cost] = dict(rates=estimates, selective_minus=contrasts)
    return output


def decisions(rows):
    """Distinguish a different decision on retry from correction of an identical action."""
    outcomes = Counter()
    initial = Counter()
    refer = {(r["model"], r["branch"], r["task"]): r for r in rows if r["arm"] == "unmanaged"}
    for r in rows:
        if r["arm"] != "selective":
            continue
        uid = r["model"], r["branch"], r["task"]
        other = refer[uid]
        require(r["calls"][:len(other["calls"])] == other["calls"], "decisions diverge before refusal")
        if r["attempts"]:
            initial[r["attempts"][0]["action"]] += 1
        if not r["retries"]:
            why = "single_attempt"
        else:
            why = ("changed_action" if r["attempts"][0]["action"] != r["attempts"][-1]["action"]
                   else "same_action")
            outcomes["retry_" + why] += 1
        delta = success(r) - success(other)
        if delta:
            win = "win" if delta > 0 else "loss"
            outcomes[win + "_" + why] += 1
            outcomes[win + "_repairable" if other["harmful"] else win + "_other"] += 1
        elif other["harmful"] and not success(r):
            outcomes["repairable_but_failed"] += 1
    return dict(attempted_action=initial, counts=outcomes)


def analysis():
    rows, tasks, _, design = validated()
    sample = Intervals([t["key"] for t in tasks])
    result = dict(freeze=key(design), units=dict(tokens="per 10,000 tokens", serial_ns="per 1,000 s"),
                  groups={})
    for family in ("all", *MODELS):
        part = [r for r in rows if family in (r["model"], "all")]
        result["groups"][family] = dict(throughput=efficiency(part, sample), **decisions(part))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    verify = parser.parse_args().verify
    data = analysis()
    content = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if verify:
        require(OUTPUT.read_text() == content, "efficiency drift")
    else:
        OUTPUT.write_text(content)
    print("Verified", OUTPUT.name, "for", len(data["groups"]), "groups")
