"""Acquire only public Python source from pinned commits. Never import a candidate."""
import argparse
import ast
import collections
import hashlib
import io
import json
import keyword
import pathlib
import re
import subprocess
import tarfile
import tokenize

HERE = pathlib.Path(__file__).resolve().parent
LOCAL = HERE.parent / ".local/sources"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], timeout=240)


def acquire(slug, prefix, commit):
    path = LOCAL / slug
    path.mkdir(exist_ok=True, parents=True)
    if not (path / ".git").exists():
        git(path, "init", "--quiet")
    if not commit:
        saved = path / "source-revision"
        if saved.exists():
            commit = saved.read_text().strip()
    if not commit or subprocess.call(["git", "-C", path, "cat-file", "-e", commit or "HEAD"],
                                     stderr=subprocess.DEVNULL):
        git(path, "fetch", "--quiet", "--depth=1", "--no-tags",
            f"https://github.com/{slug}.git", commit or "HEAD")
        commit = git(path, "rev-parse", "FETCH_HEAD").decode().strip()
        (path / "source-revision").write_text(commit)
    if not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("expected Git SHA")
    archive = git(path, "archive", "--format=tar", commit, "--", prefix)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as members:
        for member in members:
            parts = pathlib.PurePosixPath(member.name).parts
            if (member.isfile() and member.name.endswith(".py") and member.size < 512000
                    and not any(s.startswith(".") or s in ("tests", "test", "__pycache__")
                                for s in parts)):
                content = members.extractfile(member).read().decode()
                ast.parse(content)
                files[member.name] = content
    if not files:
        raise ValueError("empty Python package")
    return commit, files


def select(files):
    defs, uses, calls = collections.Counter(), collections.Counter(), collections.Counter()
    for path, text in files.items():
        tree = ast.parse(text)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs[node.name] += 1
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                calls[node.func.id] += 1
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.NAME:
                uses[tok.string] += 1
    eligible = []
    for name, count in defs.items():
        if (count == 1 and calls[name] >= 1 and uses[name] <= 80 and not keyword.iskeyword(name)
                and re.fullmatch(r"_?[a-z][a-z_0-9]{4,29}", name)
                and "v2_" + name not in uses):
            eligible.append((-min(6, calls[name]), -int('_' in name.strip('_')), name))
    if not eligible:
        raise ValueError("no eligible helper")
    return min(eligible)[-1]


def prepare(split, slug, prefix, expected=None):
    commit, files = acquire(slug, prefix, expected["commit"] if expected else None)
    target = select(files)
    data = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    name = slug.replace("/", "--")
    result = dict(split=split, key=name, slug=slug, prefix=prefix, commit=commit,
                  old=target, new="v2_" + target, files=len(files),
                  size=len(data), digest=sha(data))
    if expected and result != expected:
        raise ValueError("pinned checkout diverged for " + slug)
    (LOCAL / (name + ".json")).write_bytes(data)
    return result


def load(task):
    data = (LOCAL / (task["key"] + ".json")).read_bytes()
    if sha(data) != task["digest"]:
        raise ValueError("source digest mismatch")
    return json.loads(data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--discover", action="store_true")
    args = p.parse_args()
    manifest = HERE / "sources.json"
    if args.discover:
        manifest = LOCAL / "discovery.json"
        rows = []
        for line in (HERE / "candidates.txt").read_text().splitlines():
            if line and not line.startswith("#"):
                try:
                    task = prepare(*line.split())
                except (ValueError, SyntaxError, subprocess.SubprocessError, OSError) as exc:
                    print("exclude", line, type(exc).__name__, str(exc)[:100], flush=True)
                    continue
                print("ready", task["key"], task["files"], task["size"], flush=True)
                rows.append(task)
                manifest.write_text(json.dumps(rows, indent=2) + "\n")
    else:
        for row in json.loads(manifest.read_text()):
            prepare(row["split"], row["slug"], row["prefix"], row)
            print(row["key"], row["commit"], flush=True)
