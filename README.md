# Fresh State

A local Python workspace for coding agents. Keep analysis helpers and
values through context compaction and restarts. Check the inputs again
before using an answer or committing a file edit.

[Install](#install) · [Connect an agent](docs/agents.md) · [API and limits](docs/api.md) · [Study protocol](study/protocol.md) · [MIT license](LICENSE)

![The original client and library keep their analyses. Only the arriving client needs a new parse.](docs/migration.svg)

## Install

Use CPython 3.11 through 3.14 on macOS or Linux. Installation from a
checkout and the migration demo run offline with no third-party packages.

```sh
git clone https://github.com/nazeeh111/Fresh-State.git
cd Fresh-State
python3 -m venv .venv
.venv/bin/python -m pip install --no-index .
.venv/bin/fresh-state demo
```

The demo launches another process to add a caller after indexing. Expect
`obsolete_edit` to be `rejected`, `parsed` to list only `clients/b.py`,
and `outputs` to be `[9, 23]`. Two independent checks compare restored
results with a fresh interpreter. The project is disposable.

## Use it in a repository

Choose a trusted checkout and add `.fresh-state/` to its ignore rules.
State can contain source, private data and past results. Use a different
session for each task. Start a new process with the same session name
to reconnect.

```python
from fresh_state import Workspace
from fresh_state.index import CallIndex

ws = Workspace(".", "billing")
ws.run("""
def public_module(path):
    return not path.split("/")[-1].startswith("_")
modules = [p for p in glob("**/*.py") if public_module(p)]
""")
print(ws.get("modules")["value"])

index = CallIndex(ws, "old_rate")
receipt = index.get()
print(receipt["calls"], receipt["work"])
```

Inspect each hit and resolve the relevant imports. Once you have reviewed
the replacement text, `index.edit(receipt, {path: text})` checks the
entire search again, including files that had zero hits. Starting a batch
retires the session’s other edit tokens while retaining its saved values.
A conflict requires a new plan. Writes are atomic per file. A conflict partway
through a multi-file edit can leave earlier files changed.

For a [read-only rename proposal](docs/api.md#preview-a-lexical-rename),
use `fresh_rename_plan`. It changes Python name tokens in the proposed text,
preserves comments and flags string mentions and possible name collisions.
Review the full replacements and test the package after applying them.

## Connect an agent

Start `fresh-state mcp --root PATH --session billing` from a local MCP
client. Source edits are disabled unless you add `--allow-edits`. A
[Python REPL client](examples/repl_client.py) and [Codex configuration](docs/agents.md)
are included. For a headless process, pipe newline-delimited JSON to
`fresh-state serve --root PATH --session billing`.

```jsonl
{"op":"run","code":"paths = glob('**/*.py')"}
{"op":"compact"}
{"op":"inspect","name":"paths"}
{"op":"get","name":"paths"}
{"op":"callers","symbol":"old_rate"}
{"op":"rename_plan","old":"old_rate","new":"new_rate","pattern":"clients/**/*.py"}
```

| Evidence | How the workspace treats it |
| --- | --- |
| Current | Reuse a checked value. |
| Stale | Recompute a supported pure query on demand. Refuse an old edit. |
| Unknown | Stop when an input or an external result cannot be verified. |
| Historical | Inspect a superseded observation without treating it as current. |

The [analysis language](docs/api.md) supports pure Python expressions,
helpers, comprehensions, flat local imports, tracked reads and explicit
list or dictionary mutations. Aliases survive checkpoints. It never
automatically replays a write or a mutable operation. Use operating-system
isolation for untrusted projects. Read the [trust boundary](SECURITY.md)
before enabling edits.

## Inspect the experiments

The [frozen comparison](https://github.com/nazeeh111/Fresh-State/commit/541ea98c42234990753583b7bcef007f0477bbee)
pairs two model families across eight policies. [Pilot evidence](evidence/pilot)
is kept apart from the test sample. The [additional experiments](study/supplements.md)
cover upstream components, an adapted SWE-Shift case, actual file
interventions and free-form coding requests. Their results have different
denominators.

[Contribute a regression test](CONTRIBUTING.md) or inspect the [release checks](docs/validation.md).
