# Working with a changing checkout

A session is a data snapshot in a private `.fresh-state` directory. The checkout
root and the session name are fixed at client startup. Set the working directory
to a trusted project. Keep the state directory out of source control, shared
drives, build artifacts and agent logs. It contains code, file contents and up
to 64 older bindings. The integrity checksum detects accidental damage. Anyone
who can write this directory can forge a snapshot. Use separate OS accounts or
containers when principals do not trust each other.

```python
from fresh_state import Conflict, Workspace
from fresh_state.edits import submit

ws = Workspace(".", "pricing")
ws.run("""
def callers(symbol):
    return {p: read(p) for p in glob("src/**/*.py")
            if call_lines(read(p), symbol)}
index = callers("legacy_price")
""")
receipt = ws.get("index")
print(receipt["value"].keys())
# After review, construct changes using the hashes in receipt["proof"].
# submit(ws, tokens={"index": receipt["token"]}, changes=changes)
# On Conflict, inspect the current files and prepare a new plan.
```

## Headless protocol

`fresh-state serve` reads newline-delimited JSON. One response arrives for
each line with either `ok` and `result`, or `ok=false`, `error` and `detail`.
The Python method `Workspace.request(op, **fields)` accepts the fields in the table. The client operations `callers` and `rename_plan` use the separate APIs below.
Python exceptions propagate through this method.

| Operation | Fields | Result |
| --- | --- | --- |
| run | code, optional refresh | Last expression and actions. Assignments persist on success. |
| inspect | name | Current, stale or unknown with input and binding reasons, without evaluation. |
| get | name, optional refresh | Checked data copy, token, proof and actions. |
| compact | | Summary to carry through context compaction. No evaluation. |
| history | name | Historical observations, never accepted as current evidence. |
| record | name, value, reason | Save opaque external data. It remains unknown and blocks dependent execution. |
| fork | session | Copy bindings and alias relationships into a new session with separate tokens. Project files are shared. |
| edit | tokens, changes | Check revisions and all inputs, apply an explicit edit once and return written hashes. |

An edit uses a map from saved names to their get tokens. Each change maps a
project-relative path to an object containing `before` (the SHA-256 from
`proof["file:" + path]`) and `text` (the whole new UTF-8 content). For a
new file use a null before value. Existing targets must have been read. An
implicit refresh never authorizes a pending edit. Old revisions expire even
when the computed value happens to be equal.

For agent requests, JSONL, MCP, `CallIndex.edit` and Python
`fresh_state.edits.submit` claim the validated session token set before
the first source write. Starting a batch retires all outstanding edit
tokens in that session, including unrelated ones. Bindings remain saved.
After a lost reply or an error, inspect disk and get new tokens before
forming a new plan. A consumed request cannot be delivered again even
when a collaborator has restored the previous file contents. Other
sessions have independent receipt identities. This does not provide a
multi-file transaction or protection against restoring a checkpoint itself.

The low-level Python methods `Workspace.edit` and
`Workspace.request("edit", ...)` are synchronous operations. They recheck
evidence on every explicit invocation and perform no automatic retry.
They do not retire tokens. A new explicit call can write again if the
inputs have returned to their old bytes. Use `submit` for transports
that may deliver a request more than once.

## File-level call index

The Python `CallIndex` API, the JSONL `callers` operation and the MCP tool
`fresh_callers` run the same query. Each file, even one without a hit, has a
separate saved parse. Each result includes `calls`, a map of relative paths
to matching line numbers, a breakdown of `work`, and one aggregate token
covering the entire query. Use the returned `tokens` and `proof` with edit.

```python
from fresh_state import Workspace
from fresh_state.index import CallIndex

index = CallIndex(Workspace(".", "review"), "old_rate", "**/*.py")
receipt = index.get()
print(receipt["calls"], receipt["work"])
# Review the actual source and prepare entire replacement texts.
# index.edit(receipt, {"module.py": replacement})
```

These operations are also available through the headless protocol.

```jsonl
{"op":"callers","symbol":"old_rate","pattern":"**/*.py"}
```

Reserved bindings named `fs_files_*`, `fs_calls_*` and `fs_callset_*`
hold the membership, per-file results and aggregate. Redefining one can make
a query fail. The query refuses unparsable input. A path deletion removes it
from the next result. Its previous binding can remain in the local store.
The index normalizes identifiers with NFKC, matching Python syntax.
Static call names alone cannot distinguish two imports with the same name.

## Preview a lexical rename

Use `fresh_rename_plan` in MCP, `rename_plan` over JSONL or the Python
function below. A plan changes whole Python name tokens in the files
matching the pattern. It leaves comments and ordinary string tokens
alone. The tool reads source and updates private analysis state. It
writes no project source. Its `work` field refers to the call index.
Planning also reads and tokenizes every matching file to find imports,
definitions, assignments and other references.

```python
from fresh_state import Workspace
from fresh_state.rename import propose

ws = Workspace(".", "migration")
plan = propose(ws, "old_rate", "new_rate", "clients/**/*.py")
print(plan["counts"])
print(plan["existing_target"], plan["string_mentions"], plan["exports"])
for path, change in plan["changes"].items():
    print(path, change["text"])
```

Inspect the proposal for shadowed names, aliases and dynamic access.
`existing_target` lists matching new identifiers already present.
`string_mentions` lists opening line numbers of string tokens that
mention the old spelling. `exports` reports direct matches in top-level
`__all__` list or tuple literals. Resolve these before using a plan.
A package can fail to import after an exact rename that preserves an old
export string. Dynamic exports require project-specific analysis.
These are review hints. They cannot prove the rename works.
The planner rejects soft keywords and a detected old name left in an
expression inside a compound token. This can happen in f-strings on
older Python versions. A parser error or refusal leaves source untouched.

If the reviewed result is appropriate, pass just `tokens` and `changes`
to the explicit edit operation, or call
`submit(ws, tokens=plan["tokens"], changes=plan["changes"])` in Python.
A newly matching file or a change to any indexed file invalidates the proposal.
Check behavior in a new process after applying a migration.

## Supported Python

Each assignment saves an expression and its observed dependencies. Rebinding
a name invalidates its consumers. On demand, valid data are reused. A stale
pure expression is evaluated against current inputs, refreshing its dependencies
as needed. A missing or inaccessible dependency can prevent evaluation.
A read with `refresh=False` refuses stale evidence. `inspect` diagnoses the
reason without returning an old value as though it were current.

Use functions without annotations, defaults or decorators, conditionals,
for loops, comprehensions, ordinary arithmetic, strings and containers.
Persist scalars, lists, tuples and dictionaries. The wire representation uses
JSON. Tuples are encoded as `{"$python":"tuple","items":[...]}`. Dictionaries
with non-string keys or a literal `$python` key become
`{"$python":"dict","items":[[key,value],...]}`. Nonfinite expression results
have a `$python` tag of `float` and a string `value`. Only finite floats
persist. Native Python retains the original types. JSONL and MCP compact
responses report direct input and dependency counts and up to three reasons
per binding. Use inspect for the full list. `read(path)`
decodes UTF-8. `open(path)` returns an in-memory read stream. `glob(pattern)`
returns sorted relative files, including recursive ** matches. `call_lines`
uses Python syntax to locate calls by name or attribute. It does not resolve
dynamic dispatch or prove that an identifier belongs to a particular import.

Import one name per statement. Local imports are flat Python files at the
project root, rebuilt from checked source within the same restricted language.
Mutable module globals are rejected. Bind mutable data in the session so all
references share its snapshot. The pure module subset includes math,
statistics, re and json. Calls, helpers,
imports and nested file reads are observed as they run. Mutable lists and
dictionaries share identity across snapshots. Mutate at the top level with
methods such as append or update, or assign a subscript. A mutation marks all
overlapping roots manual. Changed upstream evidence then requires an explicit
new definition. Use equality for data. Scalar interning, function addresses
and other interpreter-specific identities are outside the freshness contract.
Self-reference, arbitrary modules, hidden attributes, effects
and cyclic values are unsupported. Use external tools separately and record
their results as unknown when their inputs cannot be established.

## Limits

This is an analysis language for trusted local use. It does not contain
adversarial Python or limit CPU and memory. Use an external sandbox for untrusted
agents. Select a minimal checkout with no secrets. Hidden paths, symlinks,
multiple hard links, private key suffixes, environment files and nonregular
files are outside the supported view. Other visible files can contain sensitive
data. Do not send their contents to a model without authorization.

Each operation takes a project lock. This coordinates cooperating clients.
Direct filesystem writers can race. Files are checked at the start of an edit
and again before each atomic replacement. A final validation checks observed
inputs. There is a narrow interval between the last check and rename. Earlier
writes in a multi-file edit can survive a later conflict. The error lists
completed targets. Inspect disk before retrying. Use repository-level
coordination when you require a transaction across multiple writers.
