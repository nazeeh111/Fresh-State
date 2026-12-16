# Inspect the evidence

[Read the paper](../output/pdf/saved-computations.pdf) · [Download source](../output/pdf/saved-computations-source.tar.gz) · [Reproduce](../study/README.md) · [See the CSV](results.csv)

To inspect a pair, open [explore.html](explore.html) in a browser from a
checkout. On GitHub, use **Download raw file** first. It runs offline.
Filter by family, intervention and policy, then move the token cap to see
which complete trajectories still fit. Each trace includes the abbreviated
identifiers of the recorded decisions. A lower cap truncates what happened.
It does not ask a model to adapt to a new allowance.

## The main comparison

The [pre-test plan](../study/freeze.json) fixes 24 held-out Python packages,
two model families, five conditions and eight policies. Every assignment
counts. Both families select one tool from an ordered menu. In this
sample SmolLM2 always chose the first position. The graders require an
exact package-wide lexical rename with valid syntax. Success here is
narrower than passing a repository's test suite.

| Policy | Exact edits / 240 | No reuse | Harmful reuse | Retries | Mean tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh script | 156 | 240 | 0 | 0 | 148.9 |
| Unmanaged | 131 | 61 | 50 | 0 | 148.9 |
| Notice | 132 | 61 | 52 | 0 | 151.4 |
| Reset | 156 | 147 | 25 | 0 | 148.9 |
| Text | 156 | 240 | 0 | 0 | 148.4 |
| Selective | 189 | 61 | 0 | 43 | 170.3 |
| Fresh guard | 189 | 240 | 0 | 43 | 170.3 |
| Use only | 156 | 61 | 25 | 0 | 148.9 |

Selective gained 24.2 percentage points over unmanaged, with a paired
95% repository interval of 19.6 to 28.8. All 58 wins involved a new caller.
Selective used 21.4 more tokens and 4.47 more estimated serial seconds
per assignment. A guarded fresh script matched the model decisions and
submissions in all 240 selective assignments.
Selective saved 2.55 tool seconds per assignment against that script on
the study host, with a paired 95% interval of 1.85 to 3.23 seconds.

Across policies, 1,111 assignments used no saved Python object. Of these,
288 never built an initial report. A path list and a project identifier
are separate results. A request can reuse the identifier while refreshing
the list. Any reuse counts even on a subsequently refused submission.
Harmful reuse requires a failed submission with a reused stale
list that the same operation would have fixed with fresh paths. It does
not count every bad edit. The selective policy made 46 submissions with
unintended alterations, compared with 26 for unmanaged. All involved
literal replacement. Five selective submissions used a stale full search
that had bypassed the saved index.

### When did the cost pay off?

Reweighting the two arrival conditions equally gives an estimated gain of
six points at 10% total exposure. The point estimate crosses the frozen
15-point gain criterion at 24.8% exposure. Reweighting both time and
success instead gives equal estimated completions per second at 10.5%
exposure on the study host, with a 95% interval of 4.6% to 26.7%. Both
calculations are exploratory. The primary comparison used 40% exposure.

### Effect of menu order

In the two caller conditions alone, selective gained 60.4 points over
unmanaged under the original menu. A follow-up rotated the first menu
to put each action in each position. Pooling all four orders gave
240/384 for selective and 34/384 for unmanaged. The difference was
53.6 points with a 95% interval of 48.4 to 58.9. This is conditional on
an added caller. The 576 new assignments remain separate from the
primary estimate. See [the follow-up protocol](../study/order-protocol.md).

## Records and checks

| Files | What to look for |
| --- | --- |
| [Pilot](pilot) | Five separate packages and 300 calibration episodes. See [pilot limitations](../study/pilot-notes.md) before reading the diagnostic fields. |
| [Task roster](tasks.csv) | The 24 selected packages in their frozen order, with Git revisions, targets and verified completions out of ten per policy. |
| [Primary records](test) | One JSON object per prompt or episode. The primary sample has 1,920 trajectories and 288 distinct prompts. |
| [Results](results.csv) and [summary](summary.json) | 144 aggregate rows across selectors. Use `all/all` for the original mixture. Overlapping summaries must never be summed. Triples in the JSON are the estimate, lower and upper bounds. |
| [Independent audit](audit.json) | Reconstructed assignments, token charges, protected-text failures and an exact repository-bootstrap distribution for paired net counts. |
| [Replay receipts](replay.jsonl) | One observed digest per fully rerun primary episode. Check with `python3 -m study.audit --verify --receipts`. To rerun actions, use [the separate source setup](../study/README.md#check-the-recorded-actions-on-original-inputs). |
| [Efficiency](efficiency.json) | Completions divided by total charged tokens or estimated serial seconds. Includes failures and retries. |
| [Menu rotations](order) and [analysis](order-summary.json) | Exploratory counterbalancing of first actions in the two caller conditions. Rotations share the same 24 packages. |
| [Component fixture](components.jsonl) | 36 scripted requests to the actual pinned Unharnessed REPL and Strata read index. |
| [Component trajectories](native.jsonl) and [summary](native-summary.json) | 480 executions in the fixed client. The model histories match unmanaged. No claims about full upstream agents. |
| [Direct import](behavior.jsonl) and [summary](behavior-summary.json) | 480 trajectories on six of the same packages, with interpreter-level regression checks. 46 exact renames failed at import on one revision of more-itertools. |
| [SWE-Shift adaptation](shift) | 24 continuations of one Flask issue with one target, 59 regressions and semantic probes. No official score. |
| [SWE-Shift windows](windows.json) | 416 restored excerpts from 60 cases, 115 distinct queries. These measure values on file interventions. |
| [Open generation](live) | Eight additional maintenance requests across both families and two policies. No observed reuse or successful repairs in 32 trials. |
| [Syntax indexing](granularity.jsonl) and [summary](index-summary.json) | 72 repeated sequences on 24 packages. The summary also includes the file-window counts. |
| [Planner](planner.jsonl) and [export repair](export-check.json) | Post-study release checks. A reviewed export-string edit restored behavior outside the lexical contract. |
| [Checksums](SHA256SUMS) | Content digests for auditing the public release. These establish integrity relative to this commit. |

## Read one episode

Join each `calls[].id` to the same family's `choices.jsonl` file. The
action is the highest allowed logit in the recorded order. A public
preview of source text is replaced by a digest. The full prompt identifier
still covers the exact original input, reconstructed during replay from
the pinned checkout. `tokens` includes every logical call. `tool_ns`
includes the common analysis where applicable. `analysis_ns` is a
subset of tool time. Do not add it twice. `grade_ns` is outside the agent
budget. Model durations are charged at the measured cost of the original
invocation each time a prompt is reused.

Each `attempts` entry records candidate paths, planned writes, independent
path sets at use and at edit, whether the edit was applied and the
same-action counterfactual. `outcome.tree` and `outcome.reference` compare
the submitted and expected file maps. `events` records computation, reuse,
refresh or a full search. The legacy `needless` field counts repeated
computations with equal results. Equality can be known in hindsight even
when the check was needed. `freeze` and `seal` bind each main record to the
plan and its own contents. The replay digest excludes timing and envelope
fields. None of these hashes is a signature.
