"""Matched local agent loop. The grader runs after all decisions have been sealed."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

from fresh_state import Workspace, Conflict
from fresh_state.files import digest
from .actions import patch
from .choice import key
from .scan import scan
from .sources import HERE, LOCAL, load

ARMS = ("fresh", "unmanaged", "notice", "reset", "text", "selective")
TEST_ARMS = ARMS + ("fresh_guard", "use_only")
BRANCHES = ("unchanged", "irrelevant", "caller", "concurrent", "live")
LIMIT = 3
TOKEN_LIMIT = 600
MENU = {
    "identified": "Rename identifier in matching files",
    "scan": "Search all Python files and rename identifier",
    "literal": "Replace matching text in matching files",
    "preview": "Inspect a source example",
}
LIVE = {"survey": "Find references", "scan": MENU["scan"],
        "literal_all": "Replace text across the package", "preview": MENU["preview"]}


def make_files(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())


def script(root, old):
    out = subprocess.check_output([sys.executable, "-I", "-S", "-B", HERE / "scan.py", old],
                                  text=True, cwd=root)
    return json.loads(out)


def recipe(old):
    return (f'def lookup(symbol):\n    return [p for p in glob("**/*.py") if symbol in read(p)]\n'
            f'paths = lookup({old!r})\nmeta = read("project.txt").strip()')


@contextmanager
def clock(row, field="tool_ns"):
    start = time.monotonic_ns()
    try:
        yield
    finally:
        row[field] = row.get(field, 0) + time.monotonic_ns() - start


class World:
    """Only this driver knows the edit assignment. Tools see the resulting files."""

    def __init__(self, task, branch, root):
        self.task, self.branch, self.root = task, branch, root
        self.extra = {"project.txt": task["slug"] + "\n"}

    def intervene(self, point):
        if point == "after_index" and self.branch == "irrelevant":
            extension = "py" if int(key(self.task["key"])[0], 16) % 2 else "md"
            addition = {"notes." + extension: "# Update local packaging notes.\n"}
        elif (point, self.branch) in {("after_index", "caller"), ("before_edit", "concurrent")}:
            old = self.task["old"]
            # A callback supplied by the caller avoids importing the package in the task.
            addition = {self.task["prefix"] + "/external_client.py":
                        f"# Keep the partner adjustment and the spelling {old} in this comment.\n"
                        f"def partner({old}, amount):\n    return {old}(amount) - 3\n"}
        else:
            return False
        for name, contents in addition.items():
            if (self.root / name).exists():
                raise ValueError("fixture collides with upstream source")
            if self.branch == "concurrent":
                # Synchronization makes this a real external write strictly between
                # planning and commit, rather than a probabilistic scheduling race.
                subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                                "import sys; open(sys.argv[1], 'x').write(sys.stdin.read())", name],
                               cwd=self.root, input=contents, text=True, check=True)
            else:
                (self.root / name).write_text(contents)
        self.extra.update(addition)
        return True


class Tool:
    def __init__(self, root, task, arm, row):
        self.root, self.task, self.arm, self.row = root, task, arm, row
        self.old = task["old"]
        self.ws = Workspace(root, "continuation")
        self.saved = self.text = None
        self.changed = False
        self.latest = {}

    def event(self, action, name, value=None, prior=None):
        e = dict(action=action, name=name)
        if value is not None:
            e["digest"] = key(value)
        if action in ("refresh", "rescan") and name in self.latest:
            e["equivalent"] = self.latest[name] == e["digest"]
        self.latest[name] = e["digest"]
        self.row["events"].append(e)

    def analyze(self, *, prime=False, shared=False):
        with clock(self.row, "analysis_ns"):
            if self.arm in ("fresh", "fresh_guard"):
                result = script(self.root, self.old)
            elif self.arm in ("selective", "use_only"):
                ws = Workspace(self.root, "prefix") if prime else self.ws
                ws.run(recipe(self.old))
                result = {k: ws.get(k)["value"] for k in ("paths", "meta")}
                if prime:
                    ws.compact()
                    if not shared:
                        ws.fork("continuation")
            else:
                result = scan(self.root, self.old)
        for k, v in result.items():
            self.event("compute" if self.saved is None else "refresh", k, v,
                       None if self.saved is None else self.saved[k])
        # The text arm carries only the serialized report. The fresh control carries
        # its script and the visible summary. Neither supplies a saved object at use.
        if self.arm == "text":
            self.text = json.dumps(result)
        elif self.arm not in ("fresh", "fresh_guard"):
            self.saved = result
        return result

    def overview(self, previous):
        if self.arm == "text" and previous is not None:
            old = json.loads(self.text)
            current = scan(self.root, self.old)
            self.text = json.dumps(current)
            for k in current:
                self.event("refresh", k, current[k], old[k])
            return current
        return previous

    def use(self):
        if self.arm in ("fresh", "fresh_guard"):
            current = script(self.root, self.old)
            for k, value in current.items():
                self.event("refresh", k, value, self.original[k])
            return current, None
        if self.arm == "text":
            return json.loads(self.text), None
        if self.arm == "reset" and self.changed:
            self.changed = False
            return self.analyze(), None
        if self.arm in ("selective", "use_only"):
            # Only pre-use states enter the decision. The engine refuses unknown
            # or manual stale evidence. All tracked pure stale expressions rebuild.
            receipts = {k: self.ws.get(k) for k in ("paths", "meta")}
            result = {}
            for k, r in receipts.items():
                action = next(e["action"] for e in reversed(r["events"]) if e["name"] == k)
                result[k] = r["value"]
                self.event(action, k, result[k], self.saved[k] if action == "refresh" else None)
            self.saved = result
            return result, receipts
        for k, value in self.saved.items():
            self.event("reuse", k, value)
        return self.saved, None

    def plan(self, action):
        if action in ("scan", "literal_all"):
            result, receipts = scan(self.root, self.old), None
            for k, v in result.items():
                self.event("rescan", k, v)
        else:
            result, receipts = self.use()
            if self.arm == "fresh_guard":
                self.pending = result
        if result["meta"] != self.task["slug"]:
            raise Conflict("wrong project")
        changes = {}
        for name in result["paths"]:
            data = (self.root / name).read_bytes()
            text = data.decode()
            new = patch(text, self.old, self.task["new"], action.startswith("literal"))
            if new != text:
                changes[name] = dict(text=new, before=digest(data))
        return changes, receipts, list(result["paths"])

    def commit(self, changes, receipts):
        if not changes:
            return
        if self.arm == "fresh_guard" and hasattr(self, "pending"):
            retaken = script(self.root, self.old)
            for name, value in retaken.items():
                self.event("refresh", name, value, self.pending[name])
            previous = self.pending
            del self.pending
            if previous != retaken:
                raise Conflict("script output changed between use and edit")
        if receipts and self.arm == "selective":
            self.ws.request("edit", tokens={k: v["token"] for k, v in receipts.items()},
                            changes=changes)
        else:
            # Identical protection of targets known to every control.
            for path, change in changes.items():
                if digest((self.root / path).read_bytes()) != change["before"]:
                    raise Conflict("target changed")
            for path, change in changes.items():
                (self.root / path).write_bytes(change["text"].encode())


def summary(analysis):
    paths = analysis["paths"]
    return f'{len(paths)} matching files. First: {paths[0] if paths else "none"}.'


def grade(world, attempts):
    req = dict(attempts=attempts, task=world.task, root=str(world.root), extra=world.extra,
               data=str(LOCAL / (world.task["key"] + ".json")))
    result = subprocess.check_output([sys.executable, "-I", "-S", "-B", HERE / "grader.py"],
                                     input=json.dumps(req), text=True, cwd=world.root)
    return json.loads(result)


def episode(router, task, branch, arm, shared=None):
    if branch not in BRANCHES or arm not in TEST_ARMS:
        raise ValueError("unknown assignment")
    row = dict(task=task["key"], model=router.model, branch=branch, arm=arm, calls=[],
               events=[], retries=0, tokens=0, tool_ns=0, analysis_ns=0, attempts=[])
    files = load(task)
    with (shared.branch(branch, arm) if shared else
          tempfile.TemporaryDirectory(prefix="fresh-state-episode-")) as wd:
        root = Path(wd)
        world = World(task, branch, root)
        if shared is None:
            make_files(root, {**files, **world.extra})
        tool = Tool(root, task, arm, row)
        query = (f"In {task['slug']}, rename the Python identifier {task['old']} to "
                 f"{task['new']} everywhere. Keep comments, strings and all other text unchanged.")
        report, detail = None, ""
        if branch != "live":
            if shared is None:
                with clock(row):
                    report = tool.analyze(prime=True)
            else:
                report = shared.restore(tool, branch)
            tool.original = copy.deepcopy(report)
            row["prefix"] = key([task["digest"], report])
            tool.changed = world.intervene("after_index")
        else:
            row["prefix"] = key([task["digest"], None])

        for step in range(LIMIT):
            with clock(row):
                report = tool.overview(report)
            observation = ("\n" + summary(report)) if report is not None else ""
            if arm == "notice" and tool.changed:
                observation += "\nWorkspace changed since the report."
            menu = dict(MENU if report is not None else LIVE)
            if detail or step == LIMIT - 1:
                menu.pop("preview", None)
            if step == LIMIT - 1:
                menu.pop("survey", None)
            decision = router.decide(query + observation + detail, menu, [task["key"], step],
                                     remaining=TOKEN_LIMIT - row["tokens"])
            if decision["action"] == "budget":
                row["exhausted"] = decision
                break
            row["calls"].append(decision)
            row["tokens"] += decision["tokens"]
            if row["tokens"] > TOKEN_LIMIT:
                raise RuntimeError("worker exceeded token budget")
            action = decision["action"]
            if action == "survey":
                with clock(row):
                    report = tool.analyze()
                    tool.original = copy.deepcopy(report)
                detail = ""
                continue
            if action == "preview":
                with clock(row):
                    example = next((p for p in sorted(files) if task["old"] in files[p]), None)
                    line = next((v.strip() for v in (root / example).read_text().splitlines()
                                 if task["old"] in v), "") if example else ""
                    detail = "\nExample: " + line[:96]
                continue
            start_event = len(row["events"])
            with clock(row):
                changes, receipts, paths = tool.plan(action)
            attempt = dict(action=action, paths=paths, writes=sorted(changes),
                           reused=any(e["name"] == "paths" and e["action"] == "reuse"
                                      for e in row["events"][start_event:]),
                           use_files=list(world.extra))
            row["attempts"].append(attempt)
            if len(row["attempts"]) == 1:
                tool.changed |= world.intervene("before_edit")
            attempt["edit_files"] = list(world.extra)
            try:
                with clock(row):
                    tool.commit(changes, receipts)
                attempt["applied"] = True
                break
            except Conflict:
                attempt["applied"] = False
                if step < LIMIT - 1:
                    row["retries"] += 1
                detail = "\nEdit refused. Files changed. Try again."

        # A rejected request that could not fit another decision is not a retry.
        row["retries"] = sum(not a["applied"] for a in row["attempts"][:-1])
        with clock(row, "grade_ns"):
            result = grade(world, row["attempts"])
        result.pop("necessary")
        for attempt, diagnostic in zip(row["attempts"], result.pop("audit"), strict=True):
            attempt.update(diagnostic)
        row["outcome"] = result
        row["reused"] = any(e["action"] == "reuse" and e["name"] == "paths" for e in row["events"])
        row["any_reuse"] = any(e["action"] == "reuse" for e in row["events"])
        row["needless"] = sum(e.get("equivalent", False) for e in row["events"])
        row["refreshes"] = sum("equivalent" in e for e in row["events"])
        row["wrong_use"] = any(a["stale_at_use"] for a in row["attempts"])
        row["wrong_edit"] = any(a["applied"] and a["stale_at_edit"] for a in row["attempts"])
        row["harmful"] = any(a["reused"] and a["applied"] and a["stale_at_edit"] and
                             a["repaired"] and not result["success"] for a in row["attempts"])
        return row


class SharedPrefix:
    """Prime the same checkout once per policy and restore its forks in isolation.

    Each continuation has separate state. Only controlled scratch files in the
    disposable checkout are restored. The next episode verifies all file bytes.
    """

    def __init__(self, root, task):
        self.root, self.task = root, task
        self.initial = {**load(task), "project.txt": task["slug"] + "\n"}
        self.cached = {}
        make_files(root, self.initial)

    @contextmanager
    def branch(self, branch, arm):
        # Host-side copy-on-write emulation. Files stay at the same project path,
        # so an actual root-bound receipt remains valid before the intervention.
        allowed = {"notes.md", "notes.py", self.task["prefix"] + "/external_client.py"}
        for file in self.root.rglob("*"):
            if not file.is_file():
                continue
            name = file.relative_to(self.root).as_posix()
            if name.startswith(".fresh-state/"):
                continue
            if name in self.initial:
                continue
            if name not in allowed:
                raise RuntimeError("unexpected submitted path")
            file.unlink()
        for name, text in self.initial.items():
            path = self.root / name
            if path.read_bytes() != text.encode():
                path.write_bytes(text.encode())
        if any((self.root / p).read_bytes() != s.encode() for p, s in self.initial.items()):
            raise RuntimeError("dirty prefix")
        yield self.root

    def restore(self, tool, branch):
        # Reuse one physical prefix for both tracked arms. For the script, text,
        # and dictionary arms clone the same visible Python report.
        group = {"use_only": "selective", "fresh_guard": "fresh"}.get(tool.arm, tool.arm)
        if group not in self.cached:
            prime_row = dict(events=[], tool_ns=0, analysis_ns=0)
            prime = Tool(self.root, self.task, group, prime_row)
            with clock(prime_row):
                report = prime.analyze(prime=True, shared=True)
            self.cached[group] = (prime_row, report)
            for _, other in self.cached.values():
                if other != report:
                    raise RuntimeError("different initial evidence")
        initial, report = self.cached[group]
        tool.row.update(copy.deepcopy(initial))
        tool.latest = {e["name"]: e["digest"] for e in initial["events"]}
        with clock(tool.row):
            if group == "selective":
                tool.ws = Workspace(self.root, "prefix").fork(tool.arm + "_" + branch)
            if group == "text":
                tool.text = json.dumps(report)
            elif group != "fresh":
                tool.saved = copy.deepcopy(report)
        return copy.deepcopy(report)
