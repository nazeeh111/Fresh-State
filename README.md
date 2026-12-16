# Fresh State

A local Python workspace for coding agents. Keep analysis helpers and
values through context compaction and restarts. Check the inputs again
before using an answer or committing a file edit.

[Install](#install) · [Connect an agent](docs/agents.md) · [API and limits](docs/api.md) · [Results](#when-did-refresh-help) · [Paper](output/pdf/saved-computations.pdf) · [MIT license](LICENSE)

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

## When did refresh help?

With a ceiling of three decisions and 600 model tokens per task, selective refresh with
an edit check passed **189/240** package-wide renames. Unmanaged persistence
passed **131/240**. The paired gain was 24.2 percentage points, with a
95% repository interval of 19.6 to 28.8. A fresh script that also rechecked
indexed edits matched every selective outcome.

| Condition | Unmanaged | Fresh script | Selective | Guarded fresh script |
| --- | ---: | ---: | ---: | ---: |
| Unchanged | 44/48 | 44/48 | 44/48 | 44/48 |
| Unrelated note | 44/48 | 44/48 | 44/48 | 44/48 |
| Caller added before lookup | 5/48 | 30/48 | 30/48 | 30/48 |
| Caller added after lookup | 0/48 | 0/48 | 33/48 | 33/48 |
| Cold start | 38/48 | 38/48 | 38/48 | 38/48 |

All 58 additional completions involved a new caller. The selective policy
paid for 43 retries and used 21.4 more tokens and 4.47 more estimated
serial seconds per assignment than unmanaged persistence. Its tool time
averaged 2.55 seconds less than the guarded fresh script on the test host.
Fresh evidence could still lead to an unsafe edit. Literal replacement caused 46 submissions with unintended
changes under selective and 26 under unmanaged.

The [frozen comparison](https://github.com/nazeeh111/Fresh-State/commit/541ea98c42234990753583b7bcef007f0477bbee)
uses 24 held-out package trees, two small local model families and eight
policies. The models choose tools from a menu. SmolLM2 always chose the
first option in the primary run. The main grader checks syntax and exact
file contents. In separate behavior checks, 46 exact renames failed to
import on one package revision. On eight additional open-generation tasks
neither family reused a result or completed a repair.

[Read the paper](output/pdf/saved-computations.pdf) · [LaTeX source archive](output/pdf/saved-computations-source.tar.gz) · [Inspect the evidence](evidence/README.md) · [Reproduce the study](study/README.md)

Open [the offline explorer](evidence/explore.html) locally to compare
paired decisions, costs and retries. From the checkout, verify the
aggregates and figures without a model or third-party dependencies.

```sh
python3 -m study.reproduce --verify --skip-paper
```

Omit `--skip-paper` to rebuild the bundled article with pdfLaTeX and
check its bytes against the published PDF using the same TeX toolchain.

[Contribute a regression test](CONTRIBUTING.md) or inspect the [release checks](docs/validation.md).
