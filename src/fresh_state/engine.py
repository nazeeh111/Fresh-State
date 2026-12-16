"""Per-request dependency graph. Every transaction begins from a data checkpoint."""
from __future__ import annotations

import ast
import copy
import secrets
from contextlib import contextmanager
from time import perf_counter_ns

from .files import Conflict, Unsafe, canonical, digest, matches
from .language import Language, MUTATORS, PURE, identifier, simple
from .storage import decode, encode


def empty():
    return {"values": encode({}), "nodes": {}, "history": [], "clock": 0,
            "id": secrets.token_hex(16)}


def contains(value, target):
    if value is target:
        return True
    if type(value) is dict:
        return any(contains(x, target) for x in value.values())
    if type(value) in (list, tuple):
        return any(contains(x, target) for x in value)
    return False


def merge(mapping, key, value):
    if mapping.setdefault(key, value) != value:
        raise Conflict("changed during evaluation: " + key)


class Engine:
    def __init__(self, files, state, refresh=True):
        self.files, self.state, self.refresh = files, state, refresh
        self.nodes = state["nodes"]
        self.values = decode(state["values"])
        self.lang = Language(self)
        self.frames = []
        self.computing = set()
        self.events = []

    def snapshot(self):
        self.state["values"] = encode(self.values)
        return self.state

    @contextmanager
    def capture(self):
        frame = {"inputs": {}, "edges": {}}
        self.frames.append(frame)
        try:
            yield frame
        finally:
            self.frames.pop()

    def track(self, key, fingerprint):
        merge(self.frames[-1]["inputs"], key, fingerprint)

    def bump(self):
        self.state["clock"] += 1
        return self.state["clock"]

    def status(self, name, trail=(), memo=None):
        if memo is None:
            memo = {}
        if name in memo:
            return memo[name]
        if name not in self.nodes or name in trail:
            return "unknown", ["unbound or cyclic: " + name]
        n = self.nodes[name]
        if n["kind"] == "opaque":
            return "unknown", [n["reason"]]
        stale, unknown = [], []
        for k, expected in n["inputs"].items():
            try:
                if self.files.fingerprint(k) != expected:
                    stale.append(k)
            except FileNotFoundError:
                stale.append("removed " + k)
            except (Unsafe, OSError, Conflict) as ex:
                unknown.append(k + " " + type(ex).__name__)
        for child, revision in n["edges"].items():
            status, reasons = self.status(child, trail + (name,), memo)
            if status == "unknown":
                unknown.extend(child + " > " + r for r in reasons)
            elif status == "stale":
                stale.extend(child + " > " + r for r in reasons)
            elif self.nodes[child]["rev"] != revision:
                stale.append("rebound " + child)
        memo[name] = ("unknown" if unknown else "stale" if stale else "current",
                      sorted(set(unknown + stale)))
        return memo[name]

    def verify(self, frame):
        for k, expected in frame["inputs"].items():
            if self.files.fingerprint(k) != expected:
                raise Conflict("input changed during use: " + k)
        memo = {}
        for name, revision in frame["edges"].items():
            status, _ = self.status(name, memo=memo)
            if status != "current" or self.nodes[name]["rev"] != revision:
                raise Conflict("binding changed during use: " + name)

    def archive(self, name):
        if name not in self.nodes:
            return
        n = self.nodes[name]
        row = dict(name=name, status="historical", rev=n["rev"], kind=n["kind"])
        if name in self.values:
            row["value"] = encode({name: copy.deepcopy(self.values[name])})
        self.state["history"].append(row)
        self.state["history"] = self.state["history"][-64:]

    def history(self, name):
        rows = copy.deepcopy([r for r in self.state["history"] if r["name"] == name])
        for row in rows:
            if "value" in row:
                row["value"] = decode(row["value"])[name]
        return rows

    def describe(self, name):
        status, reasons = self.status(name)
        node = self.nodes.get(name, {})
        return dict(name=name, status=status, reasons=reasons, kind=node.get("kind"),
                    rev=node.get("rev"), inputs=node.get("inputs", {}), edges=node.get("edges", {}))

    def bind(self, name, kind, source, action="compute"):
        if name in PURE or name in {"read", "glob", "call_lines", "open"}:
            raise Unsafe("reserved name: " + name)
        if name in self.computing:
            raise Conflict("cyclic computation: " + name)
        self.computing.add(name)
        start = perf_counter_ns()
        try:
            with self.capture() as frame:
                value = self.lang.binding(source, name, kind)
                if kind == "value":
                    encode({name: value})
                self.verify(frame)
        finally:
            self.computing.remove(name)
        self.archive(name)
        prior = self.values.pop(name, None)
        if kind == "value":
            self.values[name] = value
        self.nodes[name] = dict(kind=kind, source=source, rev=self.bump(), **frame)
        self.events.append(dict(action=action, name=name, ns=perf_counter_ns() - start,
                                equivalent=action == "refresh" and kind == "value"
                                and encode({"v": prior}) == encode({"v": value})))
        return value

    def resolve(self, name):
        if name in self.computing:
            raise Conflict("self-reference or dependency cycle: " + name)
        start = perf_counter_ns()
        status, reasons = self.status(name)
        if status == "unknown":
            raise Conflict("unknown evidence: " + ", ".join(reasons))
        node = self.nodes[name]
        if status == "stale":
            if not self.refresh or node["kind"] == "manual":
                raise Conflict("stale evidence: " + ", ".join(reasons))
            value = self.bind(name, node["kind"], node["source"], "refresh")
        else:
            if node["kind"] in ("helper", "import"):
                with self.capture() as frame:
                    value = self.lang.binding(node["source"], name, node["kind"])
                    if frame["inputs"] != node["inputs"] or frame["edges"] != node["edges"]:
                        raise Conflict("helper or module changed during materialization")
            else:
                value = self.values[name]
            self.events.append(dict(action="materialize" if node["kind"] in ("helper", "import")
                                    else "reuse", name=name, ns=perf_counter_ns() - start))
        merge(self.frames[-1]["edges"], name, self.nodes[name]["rev"])
        return value

    def read(self, name):
        with self.capture() as frame:
            value = self.resolve(name)
            self.verify(frame)
        if name not in self.values:
            raise Unsafe("invoke helpers and modules inside an analysis cell")
        return dict(**self.describe(name), value=copy.deepcopy(value), token=self.token(name))

    def token(self, name):
        return digest(canonical([self.state["id"], name, self.nodes[name]["rev"]]))

    def record(self, name, value, reason):
        identifier(name)
        if name in PURE or name in {"read", "glob", "call_lines", "open"}:
            raise Unsafe("reserved name")
        encode({name: value})
        self.archive(name)
        self.nodes[name] = dict(kind="opaque", reason=str(reason), rev=self.bump(),
                                inputs={}, edges={})
        self.values[name] = copy.deepcopy(value)
        return self.describe(name)

    def mutate(self, target, method, args, kwargs):
        if type(target) not in MUTATORS or (method != "setitem" and method not in MUTATORS[type(target)]):
            raise Unsafe("unsupported mutation")
        hits = [name for name, value in self.values.items() if contains(value, target)]
        if not hits:
            raise Unsafe("target must be a saved mutable value")
        combined = {"inputs": {}, "edges": {}}
        for name in hits:
            if self.status(name)[0] != "current":
                raise Conflict("stale or unknown alias: " + name)
            self.archive(name)
        # A mutation is a new, non-replayable source. Bind every overlapping root
        # to the external inputs of both the old roots and the mutation arguments.
        if method == "setitem":
            target[args[0]] = args[1]
        else:
            getattr(target, method)(*args, **kwargs)
        # Iterators and key functions can perform tracked reads inside the call.
        # Capture the finished frame before committing any changes.
        self.verify(self.frames[-1])
        for node in [self.nodes[n] for n in hits] + [self.frames[-1]]:
            for k, v in node["inputs"].items():
                merge(combined["inputs"], k, v)
            for k, v in node["edges"].items():
                if k not in hits:
                    merge(combined["edges"], k, v)
        self.verify(combined)
        encode(self.values)
        for name in hits:
            self.nodes[name] = dict(kind="manual", rev=self.bump(), **copy.deepcopy(combined))
        for name in hits:
            if self.status(name)[0] != "current":
                raise Conflict("mutation would introduce a dependency cycle")
        self.events.append(dict(action="mutate", names=hits))

    def execute(self, code):
        body = ast.parse(code).body
        result = None
        for stmt in body:
            result = None
            if isinstance(stmt, ast.Expr):
                expr = stmt.value
                with self.capture() as frame:
                    if (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
                            and any(expr.func.attr in names for names in MUTATORS.values())):
                        if any(k.arg is None for k in expr.keywords):
                            raise Unsafe("keyword expansion in mutations is unsupported")
                        target = self.lang.expression(expr.func.value)
                        args = [self.lang.expression(x) for x in expr.args]
                        kwargs = {k.arg: self.lang.expression(k.value) for k in expr.keywords}
                        self.verify(frame)
                        self.mutate(target, expr.func.attr, args, kwargs)
                    else:
                        result = self.lang.expression(expr)
                        self.verify(frame)
                        encode({"result": result})
            elif (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                  and isinstance(stmt.targets[0], ast.Subscript)):
                dest = stmt.targets[0]
                with self.capture() as frame:
                    value = self.lang.expression(stmt.value)
                    target = self.lang.expression(dest.value)
                    index = self.lang.expression(dest.slice)
                    self.verify(frame)
                    self.mutate(target, "setitem", [index, value], {})
            else:
                name, kind = simple(stmt)
                self.bind(name, kind, ast.unparse(stmt))
        return {"value": copy.deepcopy(result), "events": self.events}

    def guard(self, tokens):
        if not tokens:
            raise Conflict("an edit requires evidence tokens")
        expected = {}
        visited = set()

        def collect(name):
            if name in visited:
                return
            visited.add(name)
            node = self.nodes[name]
            for key, v in node["inputs"].items():
                merge(expected, key, v)
            for dep in node["edges"]:
                collect(dep)

        for name, token in tokens.items():
            if name not in self.nodes or self.token(name) != token:
                raise Conflict("expired or foreign receipt: " + name)
            status, reasons = self.status(name)
            if status != "current":
                raise Conflict(status + " evidence at edit: " + ", ".join(reasons))
            collect(name)
        return expected

    def edit(self, tokens, changes):
        expected = self.guard(tokens)
        done = {}
        if not changes:
            raise Unsafe("empty edit")
        for path, change in changes.items():
            if type(change.get("text")) is not str:
                raise Unsafe("missing replacement text")
            if change["before"] is not None:
                key = "file:" + path
                if expected.get(key) != change["before"]:
                    raise Conflict("target must have a tracked read: " + path)
            else:
                try:
                    self.files.read(path)
                except FileNotFoundError:
                    continue
                raise Conflict("target already exists: " + path)

        # Only advance sets by the exact planned paths. Adopting the new
        # listing on disk would bless concurrent additions too.
        listings = {}
        if any(c["before"] is None for c in changes.values()):
            for key, value in expected.items():
                if key.startswith("glob:"):
                    listing = self.files.glob(key[5:])
                    if digest(canonical(listing)) != value:
                        raise Conflict("listing changed before edit")
                    listings[key] = set(listing)

        def validate():
            for key, v in expected.items():
                if self.files.fingerprint(key) != v:
                    raise Conflict("changed at edit: " + key)

        try:
            for path, change in changes.items():
                done[path] = self.files.replace(path, change["before"], change["text"], validate)
                expected["file:" + path] = done[path]
                if change["before"] is None:
                    for key, names in listings.items():
                        if matches(path, key[5:]):
                            names.add(path)
                            expected[key] = digest(canonical(sorted(names)))
            validate()
        except (OSError, Unsafe, Conflict) as exc:
            raise Conflict(f"{exc}. Files already written: {list(done)}") from exc
        return {"written": done}
