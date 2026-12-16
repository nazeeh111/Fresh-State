# Fresh State

Keep Python helpers and results between coding-agent turns. Before a result
guides an edit, check the files, queries and saved values it depends on.

## Try it

Use CPython 3.11+ on macOS or Linux. Installation and replay need no network.

```sh
git clone https://github.com/nazeeh111/Fresh-State.git
cd Fresh-State
python3 -m venv .venv
.venv/bin/python -m pip install --no-index .
.venv/bin/fresh-state demo
```

The demo starts another process to add a caller after indexing. It rejects
the old edit, migrates both callers, checks the new contributor's code and runs
the programs. A separate Python interpreter recomputes the restored values
before and after migration.

## Agent interface

[Connect a coding agent over MCP](docs/agents.md) or use the headless protocol below.

Run `fresh-state serve --root PATH --session review` in a trusted checkout.
Send one JSON object per line. Use `fresh-state request` for one-shot calls.
Reopen the same session after losing context. Keep the original receipt for edits.

```jsonl
{"op":"run","code":"def has_calls(p):\n    return bool(call_lines(read(p), 'old_rate'))\npaths = [p for p in glob('**/*.py') if has_calls(p)]"}
{"op":"compact"}
{"op":"inspect","name":"paths"}
{"op":"get","name":"paths"}
```

A get returns a value, revision, token, input fingerprints and action log.
Only supported analysis expressions can refresh automatically. Set
`"refresh":false` to fail on stale evidence. A stale read or a changed target
blocks edits even if an earlier get succeeded. See [the API](docs/api.md)
for the Python interface, evidence states, concurrency and isolation limits.

Run the development tests with `PYTHONPATH=src python3 -m unittest discover -s tests -v`.
The [study criteria](study/criteria.md) separate verified tasks from value checks.
MIT licensed.
