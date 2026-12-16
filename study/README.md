# Reproduce or audit the study

All printed scores use verified file contents or an independent behavioral
check. The [protocol](protocol.md), [pilot notes](pilot-notes.md),
[frozen plan](freeze.json) and [supplementary methods](supplements.md)
describe the estimands. The [pre-test commit](https://github.com/nazeeh111/Fresh-State/commit/541ea98c42234990753583b7bcef007f0477bbee)
precedes held-out inference. Its checkpoint hashes detect changes in stored
content. They do not authenticate a writer. All commands below start at
the repository root unless a different directory is shown.

## Recompute from evidence

Use CPython 3.14 on macOS or Linux to match the measurement runtime. The
analysis uses the standard library and the checked-out package. No model,
weights, API, GitHub access or third-party source is required for this path.
Run `python3 -m study.reproduce --verify` for the entire check. Add
`--skip-paper` if you only need the evidence, figures and viewer. Omit
`--verify` to regenerate them. The equivalent individual commands follow.

```sh
export PYTHONPATH=src
python3 -m study.design --verify
python3 -m study.analyze
python3 -m study.audit --receipts
python3 -m study.efficiency
python3 -m study.native --summarize
python3 -m study.behavior --summarize
python3 -m study.order --summarize
python3 -m study.figures
python3 -m study.viewer
python3 paper/build.py
```

The last command requires pdfLaTeX with Latin Modern, the standard AMS
packages, geometry, graphicx, xcolor, booktabs and hyperref. It compiles
the source as unpacked from the generated archive. To compare rather than
regenerate the reported aggregates and figures, run the following commands.

```sh
python3 -m study.analyze --verify
python3 -m study.audit --receipts --verify
python3 -m study.efficiency --verify
python3 -m study.native --verify
python3 -m study.behavior --verify
python3 -m study.order --verify
python3 -m study.figures --verify
python3 -m study.viewer --verify
python3 paper/build.py --verify
```

Open `evidence/explore.html` locally to filter matched results by model,
intervention, comparison and token cap. It contains all displayed data and
bootstrap indices. No web access or server is needed. With Node.js available,
`node tests/viewer.test.mjs` checks calculation and event logic, including
agreement with the paper's numerical intervals. Run `python3 -m study.release`
to verify the public file list and checksums from a Git checkout.

The analysis refuses missing assignments, drift in the frozen implementation,
incorrect decision scores, changed block membership, inconsistent per-action
labels and invalid token charges. The exploratory serial-time sensitivity
uses caps of one, two and four times the pilot unmanaged mean. The exploratory mixture calculation
redistributes total probability between the two caller conditions and the
three other conditions, uniformly within each set. Neither analysis changes
the frozen primary comparison. The [CSV](../evidence/results.csv) contains
one row per policy, family and condition. The [JSON](../evidence/summary.json)
adds paired contrasts, cost curves, model accounting and intervals. The
[syntax experiment](../evidence/index-summary.json) measures the later
file-level index independently. The [throughput audit](../evidence/efficiency.json)
divides total completions by total cost, including unsuccessful episodes.
Resampling recomputes both ratios on each shared set of repository indices.
This differs from a mean of per-episode ratios, which would overweight
short episodes. The separate audit also records whether a successful retry
used the same edit operation or switched operations. To evaluate the impact
of different task mixes, the exploratory throughput calculation combines
successes and estimated serial seconds within each of the two groups.
It solves for the share of tasks with a new caller above which the selective
rate stays at least as high as the unmanaged rate. Each bootstrap draw
uses the same resampled packages for all costs and outcomes. The separate
15-point target uses the original pilot threshold regardless of the mix.

## Check the recorded actions on original inputs

Source acquisition is separate from inference. Git and access to public
GitHub repositories are needed once. Each package comes from a fixed
revision and a checked source projection in [sources.json](sources.json).
Only Python files in the declared package tree are used. The source snapshot
is parsed as data in the primary experiment. No candidate project is
installed. The upstream component, direct-import and Flask checks run
pinned code. Use a disposable, isolated environment
with no secrets. The script caches sources only under ignored `.local/` by
default. `EXT` can select another prepared directory for the external pins.

```sh
export PYTHONPATH=src
export PYTHONDONTWRITEBYTECODE=1
python3 -m study.sources
python3 -m study.pins
python3 -m study.run pilot --model SMOL --replay
python3 -m study.run pilot --model QWEN --replay
python3 -m study.replay
python3 -m study.native --replay
python3 -m study.behavior --preflight
python3 -m study.behavior --replay
python3 -m study.live --replay
```

For the response-order sensitivity and the released rename planner, use
the original source checkouts and the following additional commands.

```sh
python3 -m study.order --model SMOL --replay
python3 -m study.order --model QWEN --replay
python3 -m study.plan_check --replay
python3 -m study.export_check --verify
```

The [order experiment](order-protocol.md) uses first-turn rotations and
shares the primary decision store. The success threshold and sample size
remain the original pilot choices. The planner checks the submitted bytes
and the new caller on the 24 pinned package trees. The export diagnostic
recreates the failed wildcard import and checks a reviewed one-line repair.
Changing an export string would violate the frozen lexical task.

The test replay writes one checksum per verified action trajectory to
`.local/replay.jsonl`. Run the same command to resume. Pass a new
`--log` path to start a fully independent pass. The switch
`--complete-blocks-only` is useful for audits during collection and
reports incomplete model-repository combinations. Omit that switch to
require every episode. Full replay executes many clean graders. It uses recorded responses and checks
the actual submissions. Model runtimes need not be installed. The pilot's
original secondary labels are excluded as documented in the pilot notes.
The primary decisions are keyed by the complete prompt and ordered tool list.
Displayed source excerpts are hashed. The matching source file is used to
reconstruct the exact prompt during replay.

The [pinned-runtime extension](native-protocol.md) and
[direct-import probes](behavior-protocol.md) replay the identical recorded
decisions on separately instantiated checkouts. They are exploratory and
dependent on the original sample. The latter executes the six named public
packages in subprocesses with an isolated interpreter, temporary home and
minimal environment. This does not provide an OS sandbox. The native and
behavior commands without flags can collect fresh, resumable observations
on the pinned sources. Select new paths via `--out` and `--summary-file`
to keep the originals untouched. The `--replay` modes check existing records
including every semantic outcome, omitting observed tool and grader durations.

### Additional checks

```sh
python3 -m study.external --out .local/components-new.jsonl
python3 -m study.granularity --out .local/index-new.jsonl
python3 -m study.windows --summary
python3 -m study.windows --verify
python3 -m study.shift --preflight
python3 -m study.shift --replay
```

The window audit uses the GitHub CLI for read-only contents requests to
the exact public revisions. It fetches only the files for eligible paths.
Its cached bytes live in `.local/windows`. A local adaptation of one
SWE-Shift case uses Python 3.13 and the pinned upstream pytest 8.3.5
source. The original run also had packaging 26.2, pluggy 1.6.0,
iniconfig 2.3.0 and Pygments 2.20.0 available in Python 3.13's user site.
The isolated grader adds that directory after the pinned code, disables
test plugin autoloading and supplies the pinned pytest version metadata.
Set `SHIFT_PYTHON` to select the interpreter. The operator archive,
tests and golden answers do not enter the agent's checkout or prompt.
The local scores have no official leaderboard status.

The REPL integration can also be tested separately. See
[release checks](../docs/validation.md). Native Unharnessed and Strata
component requests are independent of the model study.

## New inference

Use the exact weights if their licenses and your available resources permit.

| Variable | Local file |
| --- | --- |
| SMOL | [SmolLM2-135M-Instruct Q4_1](https://github.com/simonw/llm-smollm2/tree/afed0963b3a8bcca17c83f451a161eb2edbc59fe/llm_smollm2) |
| QWEN | [Qwen3 0.6B GGUF](https://ollama.com/library/qwen3:0.6b/blobs/7f4030143c1c) |

Set both environment variables to absolute local file paths. The runner
verifies the complete SHA-256 values in the plan. It sends no requests
to a model service. The CPU runner uses one thread, no accelerator
offload, greedy decoding and an empty key/value cache for each prompt. Shared
prompts in a family and phase pay the full recorded cost every time.

To avoid overwriting evidence, make a separate source-only experiment
directory that retains the frozen pilot.

```sh
mkdir -p .local/replicate
git archive HEAD src study evidence/pilot | tar -xf - -C .local/replicate
cd .local/replicate
export PYTHONPATH=src
mkdir -p .local
git init -q .local/llama
git -C .local/llama fetch -q --depth=1 https://github.com/ggml-org/llama.cpp.git aa16847d7c49c1094d076dc8e1cdd2413b485a98
git -C .local/llama checkout -q --detach FETCH_HEAD
export LLAMA_SRC="$PWD/.local/llama"
export LLAMA_LIB="$PWD/.local/llama-build/bin"
cmake -S "$LLAMA_SRC" -B .local/llama-build -DBUILD_SHARED_LIBS=ON \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_METAL=OFF -DGGML_OPENMP=OFF \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_TOOLS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
  -DLLAMA_BUILD_SERVER=OFF
cmake --build .local/llama-build --target llama
sh study/build-choice.sh
sh study/build-live.sh
python3 -m study.design --verify
python3 -m study.sources
python3 -m study.run test --model SMOL
python3 -m study.run test --model QWEN
python3 -m study.order --model SMOL
python3 -m study.order --model QWEN
python3 -m study.order --summarize
python3 -m study.live
```

The measurement host ran macOS 27.2.1 on Apple Silicon with CPython
3.14.7 and Apple Clang 21. The library was a release build with Accelerate
and Apple BLAS enabled. The Qwen3 file was Q4_K_M. Exact ties or floating-point differences can alter choices
on other builds. For the separate SWE-Shift adapter, acquire the external
pins and run preflight before `python3 -m study.shift`.

Use `python3 -m study.checkpoint` to read progress and verify existing
episode seals. This command performs no inference.
Each prompt and completed episode is appended and flushed to disk. Resume
an interrupted run with the identical command after verifying the last
checkpoint. Never run two writers for the same family and output file.
A truncated final line, failed model process, wrong frozen hash or duplicate
assignment requires investigation. Keep the original run for audit.
Measured time depends on host load. Do not mix a new run's timings with the
published ones. The order extension binds each of its observations to the
current primary record, including the original timing and model transcript.
Rebuilding it on newly measured primary results requires a separate
experiment directory. The recorded publication can always be audited
offline without reusing the inference binaries.

## Provenance and scope

The package and experiment code are MIT licensed. Upstream material retains
its own licensing. The release includes derived measurements, hashes, prompts
or their digests, and short model responses. It does not include the model
files, downloaded package trees, benchmark evaluator bundle, local sessions
or credentials. [Pins](pins.py) identifies exact upstream commits.
[Candidates](candidates.txt) records the discovery pool. One candidate had
no eligible helper. [The published manifest](sources.json) is authoritative
for replay. The file-granularity measurements used revision
[`42bd0aa`](https://github.com/nazeeh111/Fresh-State/commit/42bd0aaf74232f3799dcb299c6f0c66b4a205030).
A later release normalizes symbols, checks the aggregate in no-refresh mode
and adds single-use receipt claims to agent transports. The experiment
used the original synchronous API from its frozen code. It performed
no automatic transport retries. The local agent menu is a controlled task abstraction. Neither
its completion rate nor the component benchmark estimates general autonomous
software engineering performance.
