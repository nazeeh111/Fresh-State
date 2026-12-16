"""Independently reconstruct the main comparison from plain JSON and CSV.

This audit does not import the agent, grader, runtime, or statistical analysis.
It computes the full distribution of paired repository-bootstrap counts by
integer convolution. This is a check on Monte Carlo error, not a sampling model.
"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
OUT = EVIDENCE / "audit.json"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def quantile(counts, numerator, denominator):
    threshold = sum(counts.values()) * numerator
    cumulative = 0
    for v, n in sorted(counts.items()):
        cumulative += n
        if cumulative * denominator >= threshold:
            return v
    raise ValueError("empty distribution")


def exact(values, size):
    """All ordered draws of n clusters with replacement, keeping ties."""
    n = len(values)
    require(n and size, "empty sample")
    mass = Counter(values)
    current = Counter({0: 1})
    for _ in range(n):
        following = Counter()
        for x, a in current.items():
            for y, b in mass.items():
                following[x+y] += a*b
        current = following
    require(sum(current.values()) == n**n, "bootstrap mass lost")
    bounds = [quantile(current, tail, 40) for tail in (1, 39)]
    return dict(repository_net_counts={str(v): k for v,k in sorted(mass.items())},
                total=sum(values), n=size, quantiles=bounds,
                estimate=[x/size for x in [sum(values), *bounds]])


def read(f):
    with f.open() as stream:
        for line in stream:
            yield json.loads(line)


def one(row, name):
    return row["outcome"][name]


def pair(grid, comparator, metric):
    aggregate = Counter()
    for (repo, _, _), cells in grid.items():
        aggregate[repo] += metric(cells["selective"]) - metric(cells[comparator])
    return exact(list(aggregate.values()), len(grid))


def audit(receipts=False):
    design = json.loads((ROOT / "study/freeze.json").read_text())
    seal = digest(design)
    grid = defaultdict(dict)
    proof, metadata = {}, {}
    assignments = design["planned_episodes"]
    for model in design["model_sha256"]:
        directory = EVIDENCE / "test"
        decisions = {}
        for c in read(directory / f"{model}.choices.jsonl"):
            stamp = c.pop("seal")
            require(c["freeze"] == seal and stamp == digest(c), "decision checksum")
            require(c["id"] not in decisions and c["model"] == model, "duplicate or misplaced choice")
            decisions[c["id"]] = c
        metadata[model] = dict(first_option_unique=sum(max(c["logits"])==c["logits"][0]
                                                     for c in decisions.values()),
                               unique=len(decisions))
        for r in read(directory / f"{model}.episodes.jsonl"):
            stamp = r.pop("seal")
            require(r["freeze"] == seal and stamp == digest(r), "episode checksum")
            require(r["model"] == model and r["branch"] in design["branches"], "condition drift")
            proof[stamp] = digest({k:v for k,v in r.items()
                                   if k not in ("analysis_ns", "tool_ns", "grade_ns", "freeze")})
            cells = grid[r["task"], model, r["branch"]]
            require(r["arm"] not in cells, "duplicate condition")
            cells[r["arm"]] = r
            require(one(r, "success") == (one(r,"tree") == one(r,"reference") and one(r,"syntax")),
                    "grade drift")
            require(len(r["calls"]) <= design["max_decisions"], "too many calls")
            budget = 0
            for call in r["calls"]:
                choice = decisions[call["id"]]
                budget += choice["input"] + choice["output"]
                require(choice["output"] == 1 and choice["input"] < 512, "response length")
                best = choice["logits"].index(max(choice["logits"]))
                require(call["action"] == call["menu"][best], "choice")
            require(r["tokens"] == budget <= design["max_total_tokens"], "cost drift")
    require(len(proof) == assignments, "sample size")
    require(len({t for t,_,_ in grid}) == design["clusters"], "repository count")
    for cells in grid.values():
        require(set(cells) == set(design["arms"]), "incomplete matched set")
        require(len({one(r,"reference") for r in cells.values()}) == 1, "target differs")
        require(len({r["prefix"] for r in cells.values()}) == 1, "prefix differs")

    def rate(r):
        return int(one(r, "success"))

    def loss(r):
        return int(not one(r, "preservation"))

    output = dict(freeze=seal, counts=metadata, completion={}, preservation_loss={})
    totals = {}
    for arm in design["arms"]:
        rows = [cells[arm] for cells in grid.values()]
        totals[arm] = dict(passed=sum(map(rate, rows)), failures_with_alterations=sum(map(loss, rows)),
                           no_reuse=sum(not any(e["action"]=="reuse" for e in r["events"]) for r in rows),
                           token_count=sum(r["tokens"] for r in rows),
                           different_from_selective_tree=sum(
                               one(cells[arm],"tree") != one(cells["selective"],"tree") for cells in grid.values()),
                           different_from_selective_calls=sum(
                               cells[arm]["calls"] != cells["selective"]["calls"] for cells in grid.values()))
        for name, fn in (("completion", rate), ("preservation_loss", loss)):
            output[name][arm] = pair(grid, arm, fn)
    output["totals"] = totals
    data = json.loads((EVIDENCE / "summary.json").read_text())
    require(data["freeze"] == seal, "wrong primary summary")
    with (EVIDENCE / "results.csv").open() as f:
        csv_rows = list(csv.DictReader(f))
    require(len(csv_rows) == 3*6*8, "incomplete CSV")
    seen = set()
    for row in csv_rows:
        family, branch, arm = row["family"], row["condition"], row["arm"]
        uid = family, branch, arm
        require(uid not in seen, "duplicate CSV row")
        seen.add(uid)
        rr = [cell[arm] for (_, m, b), cell in grid.items()
              if family in ("all", m) and branch in ("all", b)]
        require(len(rr) == int(row["n"]) and sum(map(rate, rr)) == int(row["pass"]), "tabular endpoint")
        require(abs(float(row["mean_tokens"])*len(rr)-sum(r["tokens"] for r in rr)) < 1e-8, "tabular cost")
        require(data["groups"][family+"/"+branch]["arms"][arm]["passed"] == int(row["pass"]), "stored rate")
    exact_main = output["completion"]["unmanaged"]["estimate"]
    monte_carlo = data["groups"]["all/all"]["selective_minus"]["unmanaged"]["delta"]
    output["max_abs_primary_quantile_difference"] = max(abs(x-y) for x,y in zip(exact_main, monte_carlo))
    if receipts:
        seen = set()
        for receipt in read(EVIDENCE / "replay.jsonl"):
            uid = receipt["seal"]
            require(uid not in seen and receipt["freeze"] == seal and proof[uid] == receipt["observed"],
                    "incorrect or duplicate replay receipt")
            seen.add(uid)
        require(seen == set(proof), "incomplete clean replay")
        print("Checked",len(seen),"clean replay receipts")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--receipts", action="store_true")
    args = parser.parse_args()
    result = audit(args.receipts)
    content = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.verify:
        require(content == OUT.read_text(), "audit drift")
    else:
        OUT.write_text(content)
    print("Exact repository bootstrap", result["completion"]["unmanaged"])
    print("Extra submissions with unintended changes", result["preservation_loss"]["unmanaged"])
