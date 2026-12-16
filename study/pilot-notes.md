# Pilot log

The five pilot packages are distinct from all test packages. Each model has
150 assigned pilot episodes across six arms. The first disposable pilot
checkout encountered a temporary-directory removal failure after two SmolLM2
prompts. Both decisions were retained, keyed by the complete request, and
charged to the resumed assignment. No episode result was lost or duplicated.
Disposable working trees now use the system temporary directory. Checkpoints
and experiment outputs remain under this project.

Earlier runtime checks used generic prompts to verify model loading and
generation. One 64-token hardware probe exceeded 140 seconds before the
single-thread runner was selected. These smoke checks and evaluator setup
failures precede the experiment and are outside the task sample. No model
calls are billed. Where the upstream evaluator is adapted to the local host,
a failing baseline and a working change must pass preflight before scoring.

After the pilot, add matched pre-write and use-only controls to distinguish
selective recomputation from edit validation. Preserve the original six
pilot policies and exclude all pilot outcomes from the test estimates.
Use the observed cost ratio to set a minimum practical absolute change,
rounded upward to 2.5 percentage points with a five-point floor. Plan for
80 percent power using a two-sided 5 percent normal approximation and a
conservative planning standard deviation. Take at least 24 clusters, up
to the size of the eligible pool. The cap may make the study underpowered.
The planning variance multiplier uses the one-sided 90 percent upper
standard deviation under an approximate normal model for pilot clusters.
It is a design heuristic. The final intervals resample repositories.

The two pilot trace files retain their original diagnostic flags for audit.
Do not use their wrong_use, harmful or needless fields as measurements. The
initial code compared against the final workspace and did not grade the same
action with corrected paths. A bounded independent review identified that
problem before testing. None of these fields enters planning. The capped
worker now checks the token allowance before inference. The pilot's highest
observed charge was below the cap. Pilot replay checks the unchanged
assignments, decisions, charges, grades, reuse and retries.
