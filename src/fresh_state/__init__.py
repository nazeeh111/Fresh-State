"""Persistent, checked computations for local coding agents."""
from __future__ import annotations

import copy
import secrets

from .engine import Engine, empty
from .files import Conflict, Files, Unsafe
from .storage import Store, session_name

__all__ = ["Workspace", "Conflict", "Unsafe"]


class Workspace:
    """One local project and session. Stateless clients can reopen on each turn."""

    def __init__(self, root=".", session="main"):
        session_name(session)
        self.files = Files(root)
        self.session = session

    def request(self, op, **args):
        with Store(self.files).locked() as db:
            state = db.load(self.session)
            if state is None:
                if op not in ("run", "record", "compact"):
                    raise Conflict("no saved session")
                state = empty()
            engine = Engine(self.files, state, refresh=args.get("refresh", True))
            if op == "run":
                result = engine.execute(args["code"])
            elif op == "get":
                result = engine.read(args["name"])
                result["events"] = engine.events
                result["proof"] = engine.guard({args["name"]: result["token"]})
            elif op == "inspect":
                return engine.describe(args["name"])
            elif op == "history":
                return {"history": engine.history(args["name"])}
            elif op == "record":
                result = engine.record(args["name"], args["value"], args["reason"])
            elif op == "compact":
                return {"session": self.session,
                        "bindings": [engine.describe(name) for name in sorted(engine.nodes)]}
            elif op == "fork":
                state["id"] = secrets.token_hex(16)
                db.save(args["session"], state, exclusive=True)
                return {"session": args["session"], "bindings": sorted(engine.nodes)}
            elif op == "edit":
                return engine.edit(args["tokens"], args["changes"])
            else:
                raise Unsafe("unknown operation")
            db.save(self.session, engine.snapshot())
            return copy.deepcopy(result)

    def run(self, code, *, refresh=True):
        return self.request("run", code=code, refresh=refresh)

    def get(self, name, *, refresh=True):
        return self.request("get", name=name, refresh=refresh)

    def inspect(self, name):
        return self.request("inspect", name=name)

    def compact(self):
        return self.request("compact")

    def fork(self, session):
        self.request("fork", session=session)
        return Workspace(self.files.root, session)

    def edit(self, receipt, replacements):
        return self.request("edit", tokens={receipt["name"]: receipt["token"]},
                            changes={p: {"before": receipt["proof"].get("file:" + p), "text": text}
                                     for p, text in replacements.items()})
