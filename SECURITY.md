# Trust and disclosure

Use Fresh State in a disposable or trusted project containing only data the
agent is authorized to read. The application is not an OS sandbox. The host
controls resource limits, filesystem permissions and approval of writes.
Isolate untrusted clients and source repositories before use.

Treat the local state directory as sensitive. It can contain source text,
historical values and names. Add `.fresh-state/` to the target project's
ignore rules. Do not accept checkpoints from untrusted writers. Its checksum
detects accidents and is not a signature. The MCP server disables source
edits by default. The separate JSONL runner accepts explicit edit requests.
Read the [execution and concurrency limits](docs/api.md) before connecting
an agent with write privileges.

For a security report, use GitHub's private vulnerability reporting channel
when available. Otherwise ask the maintainer for a private contact route
without including sensitive details in a public issue.
