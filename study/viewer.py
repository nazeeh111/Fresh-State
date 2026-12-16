"""Build a single offline HTML view of complete matched decisions."""
import argparse
import base64
import json
import random

from .analyze import validated, EVIDENCE
from .choice import ROOT, MODELS, records
from .loop import ARMS, TEST_ARMS, BRANCHES
from .figures import LABELS


def compact(r, pilot):
    return dict(tokens=r["tokens"], ok=r["outcome"]["success"], reuse=r["any_reuse"],
                retries=r["retries"], actions=[c["action"] for c in r["calls"]],
                identifiers=[c["id"] for c in r["calls"]],
                misses=r["outcome"]["missed"], intact=r["outcome"]["preservation"],
                refresh=[e["name"] for e in r["events"] if e["action"]=="refresh"],
                attempts=[dict(used=a.get("stale_at_use"), edit=a.get("stale_at_edit"),
                               applied=a["applied"], paths=len(a["paths"]),
                               fixed=a.get("repaired")) for a in r["attempts"]],
                tool=round(r["tool_ns"] / 1e9, 3),
                harmful=r["harmful"] if not pilot else None)


def build(pilot=False, verify=False):
    if pilot:
        tasks = [t for t in json.loads((ROOT/"study/sources.json").read_text()) if t["split"] == "pilot"]
        samples = [r for m in MODELS for r in records(EVIDENCE / "pilot" / (m+".episodes.jsonl"))]
        output = ROOT / ".local/viewer/index.html"
    else:
        samples, tasks, _, _ = validated()
        output = EVIDENCE / "explore.html"
    table = {(r["task"],r["model"],r["branch"],r["arm"]):r for r in samples}
    arms = ARMS if pilot else TEST_ARMS
    packages = sorted(tasks, key=lambda t:t["key"])
    rows = []
    for i,t in enumerate(packages):
        for model in MODELS:
            for branch in BRANCHES:
                rows.append(dict(repo=i, slug=t["slug"], old=t["old"], new=t["new"], model=model,
                                 branch=branch, commit=t["commit"],
                                 runs={a:compact(table[t["key"],model,branch,a],pilot) for a in arms}))
    rng = random.Random(20261216)
    n = len(packages)
    draws = bytes(j for _ in range(20000) for j in rng.choices(range(n), k=n))
    data = dict(n=n, rows=rows, sample=base64.b64encode(draws).decode(), arms=arms,
                labels=LABELS, branches=BRANCHES, pilot=pilot)
    encoded = json.dumps(data, separators=(",", ":"), ensure_ascii=True).replace("<", "\\u003c")
    html = (ROOT / "study/viewer.html.in").read_text()
    output.parent.mkdir(exist_ok=True,parents=True)
    rendered = html.replace("__RECORDS__", encoded)
    if verify:
        if rendered != output.read_text():
            raise ValueError("viewer has stale data")
    else:
        output.write_text(rendered)
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--verify", action="store_true")
    options = p.parse_args()
    print(build(options.pilot, options.verify))
