"""Minimal, synchronous Model Context Protocol server over stdio."""
import json

from .index import dispatch
from .wire import response

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
STRING = {"type": "string"}
BOOL = {"type": "boolean"}


def schema(fields, *required):
    return {"type": "object", "properties": fields,
            "required": list(required), "additionalProperties": False}


def tool(name, description, fields):
    return {"name": "fresh_" + name, "description": description, "inputSchema": fields}


def definitions(allow_edits):
    tools = [
        tool("run", "Save analysis in this project's Python session. Use pure assignments, def, "
             "read(relative_path), glob(pattern), call_lines(source, name) and comprehensions. "
             "The last expression is returned. No shell or writes. Set refresh=false to refuse stale values.",
             schema({"code": STRING, "refresh": BOOL}, "code")),
        tool("callers", "Index call lines by Python name, checking file membership and source bytes. "
             "Returns paths, line numbers, per-file work and the complete edit token map.",
             schema({"symbol": STRING, "pattern": STRING, "refresh": BOOL}, "symbol")),
        tool("rename_plan", "Preview a lexical Python rename without writing source. Changes every "
             "matching name token in the pattern. Review full replacement texts, possible string exports "
             "and existing target names. Only an explicit fresh_edit can apply the proposal.",
             schema({"old": STRING, "new": STRING, "pattern": STRING}, "old", "new")),
        tool("compact", "List saved computations, dependencies and evidence states after a context reset.",
             schema({})),
        tool("inspect", "Check a saved name without recomputing it.", schema({"name": STRING}, "name")),
        tool("get", "Obtain verified data, token and proof. May refresh pure stale expressions. "
             "Use a new plan if evidence changes.", schema({"name": STRING, "refresh": BOOL}, "name")),
        tool("history", "Read historical observations. Never use as current evidence.",
             schema({"name": STRING}, "name")),
    ]
    if allow_edits:
        tools.append(tool("edit", "Write reviewed UTF-8 files. Starting a write retires all session tokens. Supply tokens "
                          "by name and changes by relative path, with before from proof['file:path'] "
                          "or null for a new file. On conflict inspect disk before retrying.",
                          schema({"tokens": {"type": "object", "minProperties": 1, "additionalProperties": STRING},
                                  "changes": {"type": "object", "minProperties": 1, "additionalProperties":
                                              schema({"before": {"type": ["string", "null"]},
                                                      "text": STRING}, "before", "text")}},
                                 "tokens", "changes")))
    return {item["name"]: item for item in tools}


class Server:
    def __init__(self, workspace, allow_edits=False):
        self.workspace = workspace
        self.tools = definitions(allow_edits)
        self.state = "new"

    def respond(self, request):
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(
                request.get("method"), str):
            return error(None, -32600, "Invalid request")
        rid = request.get("id")
        method, params = request["method"], request.get("params", {})
        if "id" not in request:
            if method == "notifications/initialized" and self.state == "negotiated":
                self.state = "ready"
            return None
        if not isinstance(params, dict):
            return error(rid, -32602, "Invalid parameters")
        if method == "initialize":
            version = params.get("protocolVersion")
            self.state = "negotiated"
            result = {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "fresh-state", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif self.state != "ready":
            return error(rid, -32002, "Initialize the server first")
        elif method == "tools/list":
            result = {"tools": list(self.tools.values())}
        elif method == "tools/call":
            name = params.get("name")
            fields = params.get("arguments", {})
            if not isinstance(name, str) or name not in self.tools:
                return error(rid, -32602, "Unknown or disabled tool")
            shape = self.tools[name]["inputSchema"]
            if not isinstance(fields, dict) or set(fields) - shape["properties"].keys() or (
                    set(shape["required"]) - fields.keys()):
                return error(rid, -32602, "Invalid tool fields")
            for field, value in fields.items():
                kind = shape["properties"][field]["type"]
                if type(value) is not {"string": str, "object": dict, "boolean": bool}[kind]:
                    return error(rid, -32602, "Invalid argument type")
            try:
                value = dispatch(self.workspace, name[6:], **fields)
                text = json.dumps(response(name[6:], value), allow_nan=False)
                failed = False
            except Exception as exc:
                text = json.dumps(dict(error=type(exc).__name__, detail=str(exc)))
                failed = True
            result = {"content": [{"type": "text", "text": text}], "isError": failed}
        else:
            return error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def serve(server, source, sink):
    for line in source:
        try:
            result = server.respond(json.loads(line))
        except (ValueError, RecursionError):
            result = error(None, -32700, "Parse error")
        if result is not None:
            print(json.dumps(result), file=sink, flush=True)
