"""Headless agent interface. Each request and response is one JSON line."""
import argparse
import json
import sys

from . import Workspace
from .demo import demo
from .index import dispatch
from .wire import response


def handle(workspace, line):
    try:
        request = json.loads(line)
        if not isinstance(request, dict):
            raise ValueError("expected a JSON object")
        result = dispatch(workspace, **request)
        return {"ok": True, "result": response(request["op"], result)}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="fresh-state 0.1.0")
    parser.add_argument("mode", choices=["demo", "serve", "request", "mcp"], default="serve", nargs="?")
    parser.add_argument("--root", default=".")
    parser.add_argument("--session", default="main")
    parser.add_argument("--allow-edits", action="store_true", help="expose the MCP edit tool")
    args = parser.parse_args()
    if args.mode == "demo":
        print(json.dumps(demo(), indent=2))
        return
    workspace = Workspace(args.root, args.session)
    if args.mode == "mcp":
        from .mcp import Server, serve
        return serve(Server(workspace, args.allow_edits), sys.stdin, sys.stdout)
    if args.mode == "request":
        reply = handle(workspace, sys.stdin.read())
        print(json.dumps(reply, allow_nan=False))
        return 0 if reply["ok"] else 1
    for line in sys.stdin:
        print(json.dumps(handle(workspace, line), allow_nan=False), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
