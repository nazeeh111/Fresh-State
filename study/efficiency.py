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


def crossover(selective, unmanaged):
    """Lowest caller share after which selective has at least equal throughput.

    Each arm supplies (success on other tasks, success on arrivals,
    seconds on other tasks, seconds on arrivals). Cross multiplication gives
    a quadratic because all times are positive. Use the final upward root.
    """
    s0, s1, c0, c1 = selective
    u0, u1, b0, b1 = unmanaged
    require(min(c0,c1,b0,b1)>0, "throughput requires positive times")
    a = (s1-s0)*(b1-b0) - (u1-u0)*(c1-c0)
    b = (s1-s0)*b0 + s0*(b1-b0) - (u1-u0)*c0 - u0*(c1-c0)
    c = s0*b0-u0*c0
    def net(q):
        return (a*q + b)*q + c
    if s1*b1 < u1*c1:
        return None
    start = 0.
    if c >= 0:
        if a <= 0:
            return 0.
        vertex = -b / (2*a)
        if not 0 < vertex < 1 or net(vertex) >= 0:
            return 0.
        start = vertex
    end = 1.
    for _ in range(50):
        mid = (start + end)/2
        if net(mid) < 0:
            start = mid
        else:
            end = mid
    return end


def exposure(rows, sample, threshold):
    """Post hoc standardization, preserving the matched cost/outcome pairing."""
    arms = ("selective", "unmanaged")
    vectors = []
    for name in arms:
        cells = []
        for exposed in (False, True):
            group = [r for r in rows if r["arm"] == name and
                     (r["branch"] in {"caller", "concurrent"}) == exposed]
            totals = rollup(group, sample.ids)
            denominator = len(group) / len(sample.ids)
            cells.append(([v/denominator for v in totals["passes"]],
                          [v/(1e9*denominator) for v in totals["serial_ns"]]))
        vectors += [cells[0][0], cells[1][0], cells[0][1], cells[1][1]]

    def evaluate(sampled):
        s,u = sampled[:4], sampled[4:]
        require(s[0]==u[0] and s[1]-u[1]>=threshold, "invalid exposure assumptions")
        return threshold/(s[1]-u[1]), crossover(s,u)

    n = len(sample.ids)
    full = [sum(x)/n for x in vectors]
    target, parity = evaluate(full)
    draws = [evaluate([sum(draw(v))/n for v in vectors]) for draw in sample.take]
    require(parity is not None and all(t is not None for _,t in draws),
            "no throughput crossing for one or more samples")
    return dict(useful_gain_share=estimate(target,[q for q,_ in draws]),
                serial_parity_share=estimate(parity,[t for _,t in draws]),
                cells={arm:dict(other_success=full[i], caller_success=full[i+1],
                                other_s=full[i+2], caller_s=full[i+3])
                       for arm,i in zip(arms, (0,4), strict=True)})


def analysis():
    rows, tasks, _, design = validated()
    sample = Intervals([t["key"] for t in tasks])
    result = dict(freeze=key(design), units=dict(tokens="per 10,000 tokens", serial_ns="per 1,000 s"),
                  groups={})
    result["exposure"] = exposure(rows, sample, design["useful_absolute_change"])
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
