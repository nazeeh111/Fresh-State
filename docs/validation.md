# What is verified

The package runs locally without a model. It targets trusted projects on
CPython 3.11 through 3.14, Linux or macOS. The automated platform checks
for this release ran on macOS. The operating-system assumptions are
POSIX file descriptors, no-follow opens, file locking and atomic rename.

## A migration that can fail

`fresh-state demo` runs in a disposable project. First it saves a helper, a
derived value and an index over two Python files. A separate process writes
`clients/b.py`. The previous edit must fail before any file changes. A new
session at the same root obtains a fresh file set. The analysis of the two
existing files must be reused. A token-aware change updates identifiers and
retains the old spelling in a contributor's comment. The two clients must
return 9 and 23. Two independent Python processes parse the actual files
and recompute the saved number before and after the edit. The final caller
map must be empty. Any mismatch exits unsuccessfully.

The call index returns line numbers of direct and attribute calls. A valid
index only establishes the currentness of that evidence. Renames in unfamiliar
projects require import resolution and project-specific regression tests.

## Repeat locally

From a checkout, compile and install into a fresh environment, then invoke
only the installed distribution.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index .
.venv/bin/fresh-state demo
.venv/bin/python -m unittest discover -s tests -v
```

The tests include real subprocess restarts, simultaneous writers, restored
aliases, dynamic helper reads, local import changes, newly matching files,
unrelated edits, failed parses and deliberately incomplete trial matrices.
The analysis checks use committed evidence and the study modules in this
checkout. They need no live inference.

## Independent clients

With Node.js and a local copy of the Model Context Protocol TypeScript SDK
(tested with 1.29.0), run the following command.

```sh
node study/mcp-check.mjs /path/to/node_modules/@modelcontextprotocol/sdk .venv/bin/fresh-state
```

To test the REPL client, run `.venv/bin/python -m study.pins` to get the
pinned upstream files, then run the following check. It starts
two separate Unharnessed kernels. After the first exits a collaborator
adds a file. The second recovers the prior helper and value, rejects
the stale plan, and verifies the two edits on disk.

```sh
.venv/bin/python -m study.repl_check .venv/bin/fresh-state
```

The [public protocol](../study/protocol.md) defines how task completion
and costs are measured. The command checks above exercise release behavior.
Repeating the same recorded model choice supplies no additional independent
evidence of model reliability.
