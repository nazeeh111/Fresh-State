"""Scripted native component benchmarks. No simulated upstream answer or model score."""
import argparse
import ast
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from .choice import ROOT, append, records
from .pins import EXT, check, PINS

QUERY = ("import glob\n"
         "paths = sorted(p for p in glob.glob('*.py') if 'price_v1(' in open(p).read())")
CASES = ("unchanged", "irrelevant", "matching_no_call", "changed_file", "new_caller", "concurrent")


class Repl:
    def __init__(self, root, cache):
        env = dict(PYTHONPATH=str(EXT / "Unharnessed/unharnessed-runtime/src"),
                   HOME=str(cache), PATH=os.defpath, PYTHONNOUSERSITE="1")
        self.process = subprocess.Popen([sys.executable, "-B", "-S", "-m", "rlm.repl"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        env=env, cwd=root, text=True)
        ready = json.loads(self.process.stdout.readline())
        if ready["event"] != "ready" or ready["protocol"] != 3:
            raise RuntimeError("REPL protocol drift")
        self.calls = 0

    def execute(self, code):
        self.calls += 1
        req = dict(id=str(self.calls), type="execute", code=code)
        self.process.stdin.write(json.dumps(req) + "\n")
        self.process.stdin.flush()
        value = None
        while True:
            event = json.loads(self.process.stdout.readline())
            if event["event"] == "result":
                value = ast.literal_eval(event["text"])
            if event["event"] == "error":
                raise RuntimeError(event["ename"])
            if event["event"] == "done":
                if event["status"] != "ok":
                    raise RuntimeError("kernel execution failed")
                return value

    def first(self):
        return self.execute(QUERY + "\npaths")

    def second(self):
        return self.execute("paths"), True

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=90)
        self.process.stdout.close()
        if self.process.returncode:
            raise RuntimeError("kernel exit failure")


class Strata:
    def __init__(self, root, cache):
        from strata.notebook.code_keys import CodeIndex
        self.cache = cache
        self.root = root
        self.storage = {}
        self.index = CodeIndex(cache)
        # The call has a single fixed, in-memory provenance root.
        self.lookup = "a" * 64

    def first(self):
        from strata.notebook.code_keys import code_key
        from strata.notebook.code_reads import recording
        ns = {}
        with contextlib.chdir(self.root), recording([str(self.cache)]) as reads:
            exec(QUERY, ns)
            data = reads.finish()
        if data["unstable"] is None:
            self.index.record(self.lookup, data["reads"], data["stat"])
            self.storage[code_key(self.lookup, data["reads"])] = ns["paths"]
        self.tracked = len(data["reads"])
        self.unstable = bool(data["unstable"])
        return ns["paths"]

    def second(self):
        from strata.notebook.code_keys import CodeIndex
        hit = CodeIndex(self.cache).resolve(self.lookup, self.storage.__contains__)
        if hit.key in self.storage:
            return self.storage[hit.key], True
        return self.first(), False

    def close(self):
        pass


def run(system, case, trial):
    with tempfile.TemporaryDirectory(prefix="fresh-components-") as tmp:
        root = Path(tmp).resolve() / "code"
        cache = root.parent / "store"
        root.mkdir()
        cache.mkdir()
        (root / "a.py").write_text("answer = price_v1(8)\n")
        (root / "b.py").write_text("notes = 2\n")
        (root / "README").write_text("initial")
        start = time.monotonic_ns()
        adapter = (Repl if system == "Unharnessed" else Strata)(root, cache)
        try:
            prior = adapter.first()
            cold = time.monotonic_ns() - start
            if prior != ["a.py"]:
                raise ValueError("incorrect initial state")
            if case == "new_caller":
                (root / "new.py").write_text("# contributor\nanswer = price_v1(9)\n")
            if case == "irrelevant":
                (root / "README").write_text("new docs")
            if case == "matching_no_call":
                (root / "notes.py").write_text("# release information\n")
            if case == "changed_file":
                (root / "b.py").write_text("extra = price_v1(4)\n")
            tic = time.monotonic_ns()
            result, hit = adapter.second()
            use = time.monotonic_ns() - tic
            fresh = sorted(p.name for p in root.glob("*.py") if "price_v1(" in p.read_text())
            if case == "concurrent":
                subprocess.run([sys.executable, "-I", "-B", "-S", "-c",
                                "open('other.py','x').write('answer = price_v1(12)')"],
                               check=True, cwd=root)
            for p in result:
                path = root / p
                path.write_text(path.read_text().replace("price_v1", "price_v2"))
            # Independent verifier sees only the submitted tree.
            check_code = """import ast, pathlib, json
files = list(pathlib.Path().glob('*.py'))
old = sum(1 for p in files for n in ast.walk(ast.parse(p.read_text()))
          if isinstance(n, ast.Name) and n.id == 'price_v1')
print(json.dumps(old))"""
            old = int(subprocess.check_output([sys.executable, "-I", "-B", "-S", "-c", check_code],
                                              cwd=root))
            return dict(system=system, pin=PINS[system][1], case=case, trial=trial, prior=prior,
                        actual=result, oracle=fresh, hit=hit, cold_ns=cold, use_ns=use,
                        wrong_at_use=result != fresh, success=old == 0, remaining=old,
                        needless=not hit and prior == fresh, tracked=getattr(adapter, "tracked", None),
                        unstable=getattr(adapter, "unstable", None))
        finally:
            adapter.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "evidence/components.jsonl")
    p = parser.parse_args()
    for name in ("Unharnessed", "strata", "vestigo"):
        check(name)
    sys.path[:0] = [str(EXT / "strata/src"), str(EXT / "vestigo/src")]
    existing = {(r["trial"], r["system"], r["case"]) for r in records(p.out)}
    for i in range(3):
        for case in CASES:
            for system in (["strata", "Unharnessed"] if i % 2 == 0 else ["Unharnessed", "strata"]):
                if (i, system, case) in existing:
                    continue
                row = run(system, case, i)
                append(p.out, row)
                print(system, case, row["hit"], row["success"], row["unstable"], flush=True)


if __name__ == "__main__":
    main()
