# Exploratory check of menu position

SmolLM2 chose the first letter on 161 of 161 distinct primary prompts.
This follow-up tests whether the arbitrary position of a tool on the
first menu accounts for the observed advantage. It is separate from the
frozen comparison and was specified after seeing the primary data.

For each of the 24 primary packages, use the two interventions with
a new caller, both primary model families, and the selective and
unmanaged policies. At the first turn of each pair, cyclically rotate
the original ordered menu by one, two and three places. Include the
original ordering from the released primary traces once. Each of the
four actions occupies each starting position once per package. Do not
change later-turn order, prompts, tools, model weights, greedy decoding,
reasoning format, grader, or limits of three decisions and 600 tokens.
Derive the hash seed that implements each permutation before calling
the original router. It still refuses unaffordable prompts before prefill.

Use the 192 original assignments and 576 new assignments. The inference
worker evaluates only previously unseen exact prompts. Debit the full
logical cost of every call from both sources. Preserve all retries and
failed episodes. Verify each starting permutation and its common prefix.
Keep a checkpoint of every novel prompt and every completed episode.
Report verified completion and paired differences by family and arrival
time with equal weights across rotations. Resample whole repositories
20,000 times under the primary seed. Keep all rotations of a task in the
same block. Do not pool these observations into the primary inference or
extrapolate the conditional estimates to tasks without a new caller.

This balances the first decision only. Later choices can still depend on
position, especially after a refusal. The follow-up diagnoses sensitivity
of the measured tool policy. It cannot establish reasoning quality.
