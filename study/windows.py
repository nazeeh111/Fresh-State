"""SWE-Shift source-window audit. Runs no upstream code or models."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import quote

from fresh_state import Workspace
from fresh_state.files import parts
from .choice import ROOT, key
from .pins import check, PINS

CACHE = ROOT / ".local/windows"
FILE = ROOT / "evidence/windows.json"
PATTERN = r"causal_window_segmented_read:([^:]+):(\d+)-(\d+)"
RECIPE = r"""def excerpt(filename, low, high):
    return read(filename).split("\n")[low - 1:high]
backup = read("stable-note")
"""
ORACLE = """import hashlib,json,sys
payload=json.load(sys.stdin)
lines=open(payload['file'],'rb').read().split(b'\\n')
results=[[line.decode() for line in lines[a-1:b]] for a,b in payload['spans']]
print(json.dumps(results))"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def download(slug, commit, filename):
    parts(filename)
    if (not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", slug)
            or not re.fullmatch("[a-f0-9]{40}", commit)):
        raise ValueError("invalid source reference")
    CACHE.mkdir(exist_ok=True, parents=True)
    dest = CACHE / key([slug, commit, filename])
    if not dest.exists():
        endpoint = f"repos/{slug}/contents/{quote(filename)}?ref={commit}"
        data = subprocess.check_output(["gh", "api", "-H", "Accept: application/vnd.github.raw+json",
                                        endpoint], timeout=180)
        dest.write_bytes(data)
    return dest.read_bytes()


def operators(swe):
    with tarfile.open(swe / "assets/evaluator.tar.gz") as archive:
        for entry in archive:
            if entry.name.startswith("authority/cases/private/") and entry.name.endswith("/operator.json"):
                name = entry.name.split("/")[3]
                action = json.load(archive.extractfile(entry))["apply"]
                steps = action["payload"] if action["operation"] == "composite" else [action]
                yield name, [v["payload"] for v in steps if v["operation"] == "write_files"]


def project(original, filename, writes):
    # Same per-file semantics and exact-count preconditions as upstream
    # src/swe_shift/operators/apply.py. Adapter and goal transitions are omitted.
    result = original.decode()
    for op in writes:
        for f in op.get("files", []):
            if f["path"] == filename:
                result = f["content"]
        for r in op.get("replacements", []):
            if r["path"] == filename:
                result = result.replace("\r\n", "\n").replace("\r", "\n")
                if result.count(r["old"]) != r.get("expected_count", 1):
                    return None
                result = result.replace(r["old"], r["new"])
    return result.encode()


def oracle(path, spans):
    req = json.dumps({"file":str(path), "spans":spans})
    return json.loads(subprocess.check_output([sys.executable, "-I", "-S", "-B", "-c", ORACLE],
                                              input=req, text=True))


def measure(filename, original, after, cells):
    spans = [pair for _, pair in cells]
    with tempfile.TemporaryDirectory(prefix="fresh-window-") as tmp:
        root = Path(tmp)
        path = root / filename
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(original)
        note = root / "stable-note"
        note.write_text("independent")
        ws = Workspace(root)
        ws.run(RECIPE + "\n".join(f"part{i}=excerpt({filename!r},{a},{b})"
                                   for i,(a,b) in enumerate(spans)))
        before = oracle(path, spans)
        for i, v in enumerate(before):
            if ws.get("part" + str(i))["value"] != v:
                raise RuntimeError("baseline disagreement")
        session = ws.fork("restored")
        path.write_bytes(after)
        expected = oracle(path, spans)
        independent = session.get("backup")
        if independent["value"] != "independent" or independent["events"][0]["action"] != "reuse":
            raise RuntimeError("unrelated state changed")
        audit = []
        for i, (label, (a, b)) in enumerate(cells):
            name = "part" + str(i)
            status = session.inspect(name)["status"]
            reply = session.get(name)
            audit.append(dict(label=label, first=a, last=b, status=status,
                              before=key(before[i]), fresh=key(expected[i]), restored=key(reply["value"]),
                              action=reply["events"][-1]["action"]))
        return audit


def run():
    swe = check("SWE-Shift")
    report = {}
    for case, writes in operators(swe):
        metadata = json.loads((swe / "cases/public" / case / "case.json").read_text())["base_task"]
        slug = metadata["repo_url"].removesuffix(".git").removeprefix("https://github.com/")
        commit = metadata["base_commit"]
        grid = json.loads((swe / "temporal/public" / case / "grid.json").read_text())
        candidates = collections.defaultdict(list)
        for cell in grid["cells"]:
            match = re.fullmatch(PATTERN, cell["semantic_anchor"])
            if match:
                name, lo, hi = match.groups()
                candidates[name].append((cell["tau_label"], (int(lo), int(hi))))
        paths = {r["path"] for op in writes for r in op.get("replacements", [])}
        eligible = sorted(set(candidates) & paths)
        result = dict(repo=slug, commit=commit, files=[],
                      status="no overlapping replacement" if not eligible else "measured")
        for file in eligible:
            original = download(slug, commit, file)
            after = project(original, file, writes)
            if after is None:
                result["status"] = "precondition mismatch"
                continue
            values = measure(file, original, after, candidates[file])
            result["files"].append(dict(path=file, original=sha(original), after=sha(after),
                                        windows=values, unrelated_reused=True))
        report[case] = result
        (CACHE.parent / "window-checkpoint.json").write_text(json.dumps(report, sort_keys=True))
        if result["files"]:
            print(case, slug, len(candidates[file]), flush=True)
    if len(report) != 120:
        raise ValueError("partial case set")
    return {"pin": PINS["SWE-Shift"][1], "cases":report}


def summary(report):
    files = [f for case in report["cases"].values() for f in case["files"]]
    segments = [w for f in files for w in f["windows"]]
    # Preserve the full denominator and also deduplicate identical interventions.
    unique = {(f["original"], f["after"], w["first"], w["last"]):w for f in files for w in f["windows"]}
    def describe(rows):
        return dict(n=len(rows), stable=sum(w["before"] == w["fresh"] for w in rows),
                    rebuilt=sum(w["action"] == "refresh" for w in rows),
                    wrong=sum(w["fresh"] != w["restored"] for w in rows))
    return dict(cases=len(report["cases"]), eligible=sum(bool(c["files"]) for c in report["cases"].values()),
                repositories=len({r["repo"] for r in report["cases"].values() if r["files"]}),
                anchors=describe(segments), unique=describe(unique.values()),
                status=dict(collections.Counter(c["status"] for c in report["cases"].values())))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--verify", action="store_true")
    p.add_argument("--summary", action="store_true")
    opt = p.parse_args()
    CACHE.mkdir(exist_ok=True, parents=True)
    report = json.loads(FILE.read_text()) if opt.summary else run()
    if opt.verify:
        if report != json.loads(FILE.read_text()):
            raise ValueError("window results diverged")
    elif not opt.summary:
        FILE.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(summary(report))
