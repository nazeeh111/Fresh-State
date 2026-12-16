# Connect a coding agent

Install Fresh State in an environment outside the target project's visible
source files. Choose one trusted root and one session per task. Start the
server from the host with absolute paths. Nothing needs a network listener.

For a Codex project that uses a local MCP server, a project configuration
can include the following entry. Substitute your installation and checkout.

```toml
[mcp_servers.fresh_state]
command = "/absolute/venv/bin/fresh-state"
args = ["mcp", "--root", "/absolute/checkout", "--session", "pricing"]
```

Other stdio clients can launch the same command and arguments. See the
[MCP lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
and [tools protocol](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).

* `fresh_run` saves analysis code. Use `read`, `glob`, pure helpers and assignments.
* `fresh_callers` locates a symbol in Python calls and returns one token map for a guarded edit.
* `fresh_compact` lists names and checked states. Reconnect with the original root
  and session to recover after compaction or process loss.
* `fresh_inspect` diagnoses a single binding. `fresh_history` returns earlier observations.
* `fresh_get` checks a result, returning its evidence token and proof.

Source editing is off by default. To enable it, append `--allow-edits` to the
MCP server arguments. Inspect the proposed replacement and follow the host's
approval policy. Call `fresh_edit` once with a token map and a change map as
described in [the API](api.md). After a conflict, re-read affected files
and form a new plan. Files changed outside this tool do not have its guards.
Use `fresh-state serve` for the complete headless JSONL interface, including
fork and record. It accepts explicit edit requests by design.

To exercise the installed server with the TypeScript SDK, run
`node study/mcp-check.mjs /path/to/node_modules/@modelcontextprotocol/sdk /path/to/bin/fresh-state`.
The check uses a disposable project, reconnects, rejects an obsolete edit and
verifies both changed files.
