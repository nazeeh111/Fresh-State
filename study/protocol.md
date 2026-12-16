# Decision protocol

## Task and intervention

The unit for inference is a previously unused repository, held out of pilot
inference. Pretraining contamination is unknown. We take a pinned Python package
projection, exclude test directories and files at least 512,000 bytes, require
UTF-8 and parseability, and select a unique top-level function called by name.
The selection rule in `sources.py` is independent of model outputs. The task
is a package-wide lexical identifier rename, including definitions, imports
and references. Preserve every other byte. This narrow contract deliberately
avoids claims about arbitrary cross-package semantics.

A common warm analysis locates matching source files and reads an independent
project identifier. Each controlled continuation starts with verified identical
file content and a digest of its visible state. The tracked policies fork one
root-bound snapshot per package and family. The other policies carry reports,
scripts or dictionaries. Restore the original files between continuations.
An intervention can be absent, unrelated (a Python note or a Markdown note),
a new caller after indexing, or a new caller written by a separate process
between planning and commit. The fifth condition is a cold live task with no
supplied index or intervention. The agent may inspect, edit directly or
request discovery, with no instruction to reuse. Count every assigned episode,
including ones without any reused result.

## Information and arms

The six pilot policies share one tool menu. Fresh repeats a reusable script in
a new isolated Python process on demand. Unmanaged keeps the original objects.
Notice also informs the agent of a revision. Reset discards the whole report
after that revision. Text rebuilds a plain report from disk each turn.
Selective asks the workspace to validate the requested bindings, retains valid
ones, evaluates supported stale pure expressions and refuses unknown or
effectful state. The edit checks the receipt again. Operationally, the policy
can see the requested binding, declared recipe kind, committed revisions,
tracked current fingerprints, external revision signal and remaining budget.
It cannot see future changes, branch labels, expected file sets or grades.
A full search action bypasses saved analysis in every arm.

Two held-out controls distinguish the mechanism. Use only validates saved
objects at use, then applies the same known-target checks as the controls.
Fresh guard reruns the reusable script again at commit for indexed edits.
A difference between selective and fresh alone does not identify a benefit
of retaining objects. Compare selective with fresh guard as well.

## Costs and inference

Run one greedy letter choice per model decision. Tool order is a hash of the
task and turn shared by all policies. SmolLM2 Instruct uses its ordinary chat
template. Qwen3 uses its non-thinking template. There is no chain-of-thought
sampling, judge model, temperature search, answer repair or paid service.
A deterministic prompt is evaluated once per model and phase. Identical
prompts fork the same decision. Each episode pays for every logical call
and its full input and output, including retries. The maximum is three
actions and 600 total model tokens, with one decoded token per call. An
edit conflict consumes a turn. A decision over budget cannot perform work.
The grader is outside the agent budget and never feeds back.

Report tokens and actions plus tool wall time. Attribute the observed model
duration to every logical invocation, including shared calls. This reconstructed
time estimates serial cost. The machine is shared and the timing estimates
are conditional on its load. Report distinct physical inferences separately.
No caching credit, progress checkpoint, rejection or abandoned action is a
new independent task. Infrastructure failures are separate from agent retries.

## Endpoints

Primary contrast is the absolute change in verified completion for selective
versus unmanaged at the joint budget, averaged equally over the five conditions
and both model families within each repository. Also report all arms,
condition-specific effects, an edit-guard comparison, cumulative completion
by tokens, and total costs. These are descriptive contrasts. Resample entire
repositories, retaining matched actions, retries, outcomes, conditions and both
families together. Report 95% paired intervals. For no observed discordance
report an exact upper confidence bound on discordance as well.

A clean Python process reconstructs a reference from pre-edit files, applies
the exact token transformation independently and requires syntax and byte
equality including collaborator edits. A task can fail through omission,
corruption, invalid syntax or failure to act. Compare the path evidence at use
and application with fresh discovery. Distinguish stale reuse followed by
failure from a repairable failure, where replacing just the stale path set
under the same editing action would have passed. Count needless refreshes by
equality to the previous computation, not by the intervention assignment.
Do not treat a correct intermediate object as verified completion.

The pilot is disjoint from testing. The frozen planning calculation,
calibration measurements, arm definitions, sample size and source hashes are
stored with the policy. Include all eligible clusters up to the frozen limit
in the specified order. No outcome-based stopping. Never add advisory
benchmarks or hand-authored fixtures to the primary sample.

## Pre-test amendments

Order eligible repository slugs by SHA-256 of the compact JSON pair containing
the fixed string 20261216 followed by the slug. Take the planned prefix of
that ordering. Verify the frozen code, budget, task manifest, pilot traces
and weights, and bind decision and episode checkpoints to the design hash.
The worker tokenizes before prefill and rejects an input plus output that
would exceed the remaining budget or its context of 512. A rejected decision
does not generate an answer. Charge an attempted edit even if a conflict
prevents it. Report conflict retries inside the same episode.

The final grader reconstructs fresh matching paths for both the planning and
commit instants from the original package and the recorded intervening files.
Score every attempt, including rejected edits and whole-tree searches. Hold
the requested transformation fixed and run it on the fresh edit-time paths.
Only count harmful reuse when reused paths were wrong at an applied edit,
the episode failed and that same action would have succeeded with fresh paths.
Track the two stale instants separately. A refresh, guard recomputation or full
search after an earlier observation counts as a recomputation per bound value.
Compare the digest with the immediately preceding result, including a changed
guard result. Equality is a hindsight measure and cannot establish that the
check was unnecessary before it ran.

Primary timing includes planning, tool execution, receipt checks, retries and
each logical model call. Exclude the driver creating checkouts, injecting
edits, scheduling trials, loading models and grading. For each episode report
its joint token/action budget and completion on the full grid of token caps
100, 150, 200, 250, 300, 400, 500 and 600. Show the estimates at one, two
and three model calls. Report conditional timings and the distribution of
zero-use and harmful-use episodes. Estimate intervals by uniformly resampling
the repository blocks 20,000 times with replacement and taking the 0.025 and
0.975 quantiles. A cluster with any discordance counts once for the
zero-event sensitivity calculation. No three-try inference from replay.

Public traces replace a one-line source preview, where shown, with its SHA-256.
The prompt ID still covers the exact model input. Full action replay uses the
pinned source to reconstruct both digests. The supplied package projections
are downloaded independently and never distributed in the study.
