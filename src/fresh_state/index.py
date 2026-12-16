"""A file-granular call index backed by the same saved Python bindings."""
from __future__ import annotations

import ast
import unicodedata

from .edits import submit
from .engine import Engine, empty
from .files import Conflict, canonical, digest, parts
from .storage import Store


def binding(kind, *fields):
    return "fs_" + kind + "_" + digest(canonical(fields))[:24]


class CallIndex:
    """Index static call lines. The query and each source have independent versions."""

    def __init__(self, workspace, symbol, pattern="**/*.py"):
        if type(symbol) is not str or not symbol.isidentifier():
            raise ValueError("expected a Python symbol")
        symbol = unicodedata.normalize("NFKC", symbol)
        parts(pattern)
        self.workspace, self.symbol, self.pattern = workspace, symbol, pattern
        self.membership = binding("files", pattern)
        self.result = binding("callset", pattern, symbol)

    def get(self, *, refresh=True):
        ws = self.workspace
        with Store(ws.files).locked() as db:
            engine = Engine(ws.files, db.load(ws.session) or empty(), refresh=refresh)
            if not refresh and self.result in engine.nodes:
                status, _ = engine.status(self.result)
                if status != "current":
                    raise Conflict(status + " aggregate. Call again with refresh enabled")
            edges = {}
            work = {"compute": [], "refresh": [], "reuse": []}

            def resolve(name, expression):
                source = ast.unparse(ast.parse(f"{name} = {expression}"))
                existing = engine.nodes.get(name)
                if existing is None:
                    value = engine.bind(name, "value", source)
                else:
                    if existing["kind"] != "value" or existing["source"] != source:
                        raise Conflict("index binding has been replaced: " + name)
                    with engine.capture():
                        value = engine.resolve(name)
                edges[name] = engine.nodes[name]["rev"]
                return value, engine.events[-1]["action"]

            paths, membership_action = resolve(self.membership, f"glob({self.pattern!r})")
            hits = {}
            for path in paths:
                name = binding("calls", path, self.symbol)
                lines, action = resolve(name, f"call_lines(read({path!r}), {self.symbol!r})")
                work[action].append(path)
                if lines:
                    hits[path] = list(lines)
            # Recheck the complete union, including sources without a previous
            # hit, after parsing and before exposing a receipt to the caller.
            # A single revision covers the whole dependency set. A client
            # cannot accidentally submit only the files that contained hits.
            old = engine.nodes.get(self.result)
            if old and old.get("index") != "calls-v1":
                raise Conflict("reserved call index name was modified")
            if not old or old["edges"] != edges:
                engine.archive(self.result)
                engine.nodes[self.result] = dict(kind="manual", index="calls-v1",
                                                 rev=engine.bump(), inputs={}, edges=edges)
                engine.values[self.result] = hits
            tokens = {self.result: engine.token(self.result)}
            proof = engine.guard(tokens)
            db.save(ws.session, engine.snapshot())
            return dict(symbol=self.symbol, pattern=self.pattern, membership=membership_action,
                        calls=hits, work=work, tokens=tokens, proof=proof)

    def edit(self, receipt, replacements):
        if (set(receipt["tokens"]) != {self.result} or receipt["symbol"] != self.symbol
                or receipt["pattern"] != self.pattern):
            raise Conflict("call index receipt mismatch")
        changes = {p: {"before": receipt["proof"].get("file:" + p), "text": data}
                   for p, data in replacements.items()}
        return submit(self.workspace, tokens=receipt["tokens"], changes=changes)


def dispatch(workspace, op, **fields):
    if op == "edit":
        return submit(workspace, **fields)
    if op == "rename_plan":
        from .rename import propose
        return propose(workspace, **fields)
    if op == "callers":
        return CallIndex(workspace, fields["symbol"], fields.get("pattern", "**/*.py")).get(
            refresh=fields.get("refresh", True))
    return workspace.request(op, **fields)
